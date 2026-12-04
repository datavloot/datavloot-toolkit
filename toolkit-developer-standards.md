# Toolkit Developer Standards

Decisions about how the toolkit is structured and how it relates to the project templates and example projects.
When working on any of these components, verify against the standards below.

---

## 1. Component roles

| Component | Role |
|---|---|
| [dbt-datavloot-optimist](https://github.com/datavloot/dbt-datavloot-optimist) (own repository) | The `optimist` dbt package: macros and the modelling conventions. New projects pin it through `DBT_PACKAGE_VERSION` in `datavloot_platform/cli.py`. |
| `datavloot_platform/templates/scaffold/` | New-project template, served by `datavloot new`. Mirrors the structure a real project should have. |
| `datavloot_platform/templates/demos/noaa/` | The bundled worked example, served by `datavloot demo`. An overlay on the scaffold: its own files, plus a `demo.yml` with its title and the scaffold files it removes. The other demos are repositories of their own, listed in `DEMO_REPOSITORIES` in `cli.py`. |
| `datavloot_platform/` | Dagster platform for the toolkit itself. Contains toolkit assets + commented dlt pattern. |

---

## 2. Architectural separation

`datavloot_platform/` is a **template**. Example project assets (like NOAA ingestion) must not be
added to it — that would imply they are building blocks rather than examples.

Each example project (e.g. `datavloot_platform/templates/demos/noaa/`) has its own Dagster layer inside its own
directory, in `project_platform/`, which `datavloot demo` renames to `<name>_platform/`. The root `datavloot_platform/` stays clean.

---

## 3. data-instructions.md as single source of truth

Everything a crew agent needs to work in a consuming project lives in the dbt package's `data-instructions.md`:
captain/crew model, pre-departure questions, workflow steps 1–7, modelling conventions, naming
conventions, file map, and when to pause. It ships with the package and becomes available at
`dbt_packages/optimist/data-instructions.md` after `dbt deps`.

**Consuming project data-instructions.md files** (inside `datavloot_platform/templates/scaffold/` and `datavloot_platform/templates/demos/<name>/`) contain only:
- Project name and one-line description
- A reference to `dbt_packages/optimist/data-instructions.md`
- A "Project context" section with project-specific details (sources, warehouse, orchestration)

They do **not** duplicate workflow or conventions. Convention updates are made once in the package
and inherited automatically on the next `dbt deps`.

**Root `data-instructions.md`** covers toolkit developer workflow only (macro authoring, template editing).
It is not the right place for project-level or modelling guidance.

---

## 4. Checklist for adding or changing a convention

- [ ] Update `data-instructions.md` in the dbt package's repository, release it, and bump `DBT_PACKAGE_VERSION` here
- [ ] Verify `datavloot_platform/templates/scaffold/data-instructions.md` and each `datavloot_platform/templates/demos/<name>/data-instructions.md` still correctly reference the package doc (no duplication crept in)
- [ ] If the convention affects macro behaviour, update the package's `docs/` as well

---

## 5. Checklist for adding a new example project

- [ ] Create it as a project of its own (`datavloot new <name>`) in a repository `datavloot/<name>-demo`, with a committed `uv.lock`, a CI workflow that runs it on its sample data, and a version tag (`v0.1.0`)
- [ ] Let it run without an account or key: sample data until the user connects their own, and no required `.env` values (`datavloot demo` does not ask for them)
- [ ] Copy `datavloot_platform/templates/scaffold/data-instructions.md` as the starting `data-instructions.md` and fill in project-specific details
- [ ] Add it to `DEMO_REPOSITORIES` in `datavloot_platform/cli.py`; the key is the `--<name>` flag and the folder
- [ ] List it in the root `README.md` (Other demos) and in the installers' `DATAVLOOT_DEMO` names (`tests/test_scaffold.py` checks both)

## 6. Core design principle: DRY
- DRY = Don't Repeat Yourself. Never suggest copying code from one place to another and try to keep those in sync. Always let developer decide where the code should live.
