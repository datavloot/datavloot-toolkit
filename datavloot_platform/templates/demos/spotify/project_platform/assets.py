from datetime import date
from functools import lru_cache
from pathlib import Path

import dlt
import requests
from dagster import (
    AssetExecutionContext,
    AssetKey,
    AssetSelection,
    DefaultScheduleStatus,
    ScheduleDefinition,
    define_asset_job,
)
from dagster_dbt import DbtProject, DbtCliResource, DagsterDbtTranslator, dbt_assets
from dagster_dlt import DagsterDltResource, DagsterDltTranslator, dlt_assets

from datavloot_platform import storage

from . import spotify

PROJECT_DIR = Path(__file__).parent.parent  # spotify/

# Every asset that writes to the lake runs in this pool. dagster.yaml limits each
# pool to one at a time, because the lake takes one commit at a time.
LAKE_POOL = "lake"

# Dagster is the only production writer: it builds the prod target, while a
# plain `dbt run` builds dev (see profiles.yml). The dbt resource inherits it.
# install_deps=False: under `datavloot start`, prepare_if_dev would otherwise run
# `dbt deps` on every code load, which first deletes dbt_packages/. When the code
# server and a run load at once, that fails on Windows (WinError 32) and every
# run fails with it. After changing packages.yml, run `uv run dbt deps`.
spotify_dbt_project = DbtProject(project_dir=PROJECT_DIR, target="prod", install_deps=False)
spotify_dbt_project.prepare_if_dev()


class LayerGroupTranslator(DagsterDbtTranslator):
    """Groups dbt assets by their folder layer (source / business); a package's assets by package."""

    def get_group_name(self, dbt_resource_props: dict) -> str:
        # By folder, Elementary's models would land in one group per subfolder.
        package = dbt_resource_props.get("package_name")
        if package and package != spotify_dbt_project.name:
            return package
        fqn = dbt_resource_props.get("fqn", [])
        if len(fqn) >= 2:
            return fqn[-2]
        return "default"


class SpotifyDltTranslator(DagsterDltTranslator):
    # Prefix keys with "spotify" to match the dbt source translation and wire the dependency edge.
    def get_asset_key(self, resource) -> AssetKey:
        return AssetKey(["spotify", resource.name])


# ---------------------------------------------------------------------------
# Spotify ingestion: the user's own account once connected, the sample before
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _client():
    # Made when a run first reads from it, not when Dagster loads this module:
    # loading the code must not call Spotify (or refresh a token) every time.
    return spotify.client(requests)


@lru_cache(maxsize=1)
def _user_id() -> str:
    return spotify.account(_client())[0]["user_id"]


def _resource(table: str, rows, write_disposition: str, primary_key):
    """A dlt resource for one table, with all its columns declared, that only calls `rows()` once read."""
    keys = [primary_key] if isinstance(primary_key, str) else primary_key

    def generate():
        # Creates the table from the declared columns, also when `rows()` yields nothing.
        yield dlt.mark.materialize_table_schema()
        yield from rows()

    columns = {name: {"data_type": data_type, "nullable": name not in keys}
               for name, data_type in spotify.TABLES[table].items()}
    return dlt.resource(generate(), name=table, write_disposition=write_disposition,
                        primary_key=primary_key, columns=columns)


@dlt.source(name="spotify")
def spotify_source():
    # Decided from .env alone, so without a network call. The sample is made
    # afresh on every run, so its tables are replaced; a real account's plays
    # and rankings are kept and added to, because Spotify only gives the
    # latest. When an account is connected later, the sample rows left in
    # those two tables are filtered out by the staging models (macros/).
    sample = not spotify.connected()
    keep = "replace" if sample else "merge"
    today = date.today()
    return [
        _resource("account", lambda: spotify.account(_client()),
                  "replace", "user_id"),
        _resource("recently_played", lambda: spotify.recently_played(_client()),
                  keep, "played_at"),
        _resource("top_tracks", lambda: spotify.top_tracks(_client(), today),
                  keep, ["snapshot_date", "time_range", "rank"]),
        _resource("top_artists", lambda: spotify.top_artists(_client(), today),
                  keep, ["snapshot_date", "time_range", "rank"]),
        # The library and playlists as they are now: replaced on every run.
        _resource("saved_tracks", lambda: spotify.saved_tracks(_client()),
                  "replace", "track_id"),
        _resource("playlists", lambda: spotify.playlists(_client(), _user_id()),
                  "replace", "playlist_id"),
        _resource("playlist_items", lambda: spotify.playlist_items(_client(), _user_id()),
                  "replace", ["playlist_id", "position"]),
        _resource("followed_artists", lambda: spotify.followed_artists(_client()),
                  "replace", "artist_id"),
    ]


@dlt_assets(
    dlt_source=spotify_source(),
    dlt_pipeline=dlt.pipeline(
        pipeline_name="spotify",
        dataset_name="source",
        destination=storage.dlt_destination(PROJECT_DIR),
    ),
    group_name="spotify_ingest",
    name="spotify",
    dagster_dlt_translator=SpotifyDltTranslator(),
    pool=LAKE_POOL,
)
def spotify_assets(context: AssetExecutionContext, dlt: DagsterDltResource):
    if not spotify.connected():
        context.log.info(
            "No Spotify account connected: loading the sample listening history. To load your own, "
            "run `uv run python -m spotify_platform.connect` (README: 'Use your own Spotify data')."
        )
    yield from dlt.run(context=context)


# ---------------------------------------------------------------------------
# dbt: transforms the Spotify tables into dims and facts
# ---------------------------------------------------------------------------


@dbt_assets(
    manifest=spotify_dbt_project.manifest_path,
    dagster_dbt_translator=LayerGroupTranslator(),
    pool=LAKE_POOL,
)
def spotify_dbt_assets(context: AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


# ---------------------------------------------------------------------------
# Schedules: the plays often, because Spotify keeps only the last 50; the rest
# once a day, because each call counts towards Spotify's limit for the app
# ---------------------------------------------------------------------------

spotify_plays = define_asset_job(
    "spotify_plays",
    selection=AssetSelection.assets(AssetKey(["spotify", "recently_played"])).downstream(),
    description="Load your latest plays from Spotify and rebuild the models that use them.",
)

spotify_sync = define_asset_job(
    "spotify_sync",
    selection=AssetSelection.groups("spotify_ingest").downstream(),
    description="Load everything from Spotify (plays, rankings, library, playlists) and rebuild the models.",
)

# On from the start once an account is connected: the sample needs no schedule.
# Switch them on or off in the Crows Nest's Pipelines panel or in Dagster.
_connected = DefaultScheduleStatus.RUNNING if spotify.connected() else DefaultScheduleStatus.STOPPED

# 50 tracks take over 2 hours to play; Spotify counts a play after about 30
# seconds, though, so hourly leaves room for skipping. Two calls a run.
spotify_plays_schedule = ScheduleDefinition(
    name="spotify_plays_hourly",
    job=spotify_plays,
    cron_schedule="0 * * * *",
    default_status=_connected,
)

# The rankings, Liked Songs and playlists change slowly and take most of the
# calls: a hundred or so for a large library.
spotify_sync_schedule = ScheduleDefinition(
    name="spotify_sync_daily",
    job=spotify_sync,
    cron_schedule="15 7 * * *",
    execution_timezone="Europe/Amsterdam",
    default_status=_connected,
)
