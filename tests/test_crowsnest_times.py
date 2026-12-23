"""
"5m ago" in the Crows Nest, whatever time zone the browser is in.

Dagster's times reach the frontend as seconds since 1970. Elementary's are UTC,
as text that does not say so, and a browser read those as its own local time:
"1h ago" in Amsterdam for a run of a minute ago.
"""

import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess

import pytest

HOOKS = (pathlib.Path(__file__).parents[1] / "datavloot_platform" / "crowsnest"
         / "frontend" / "lib" / "hooks.js")


def _format_timestamps(shapes: dict, zone: str) -> dict:
    """The frontend's own formatTimestamp, run by Node in `zone`."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    # React is not installed here, and only the hooks in this file need it.
    source = re.sub(r"^import .*$", "", HOOKS.read_text(encoding="utf-8"), flags=re.MULTILINE)
    script = source + f"""
const shapes = Object.entries({json.dumps(shapes)});
console.log(JSON.stringify(Object.fromEntries(shapes.map(([k, ts]) => [k, formatTimestamp(ts)]))));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-"], input=script,
        capture_output=True, text=True, encoding="utf-8", check=True, env={**os.environ, "TZ": zone},
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("zone", ["Europe/Amsterdam", "Asia/Kolkata", "America/New_York"])
def test_a_time_reads_the_same_in_every_time_zone(zone):
    # Half a minute past five, so the seconds the test takes do not matter.
    then = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5, seconds=30)
    shapes = {
        "a run (Dagster)": then.timestamp(),
        "a model's last run (Elementary)": then.strftime("%Y-%m-%d %H:%M:%S"),
        "a test's last result (Elementary)": then.strftime("%Y-%m-%dT%H:%M:%S.000"),
        "with its zone": then.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "with an offset": then.astimezone(dt.timezone(dt.timedelta(hours=1))).isoformat(),
    }
    assert _format_timestamps(shapes, zone) == dict.fromkeys(shapes, "5m ago")
