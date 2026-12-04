# Migrations and a Lighter Install Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrades never break a database (versioned migrations), and a personal install no longer downloads web search
(SearXNG) or the agent browser (Playwright + headless Chromium) up front: they download the first time they are used.

**Architecture:** A `schema_version` table plus numbered Python steps in `backend/migrations.py`. A brand-new database
is built from the current `metadata` and stamped at the latest version; a database from before versioning runs step 1
(today's ad-hoc fixes, idempotent) and every later step. On-demand extras live in `backend/extras.py`: `start.sh` still
starts extras that are installed (unchanged), and when one is not installed it tells the app (environment variables)
instead of downloading it. The app's `Extras` manager then installs and starts it on first use, once, behind a lock.

**Tech Stack:** Python 3.11+, SQLAlchemy 2, FastAPI, bash, Astro/TypeScript settings page.

**Spec:** `docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md`, Part 7 (outside this branch: untracked in the
main checkout).

## Global Constraints

- The first migration must match today's schema: an existing database upgrades in place, with no data lost.
- No other part may change the schema until this lands; this branch adds only the `schema_version` table.
- Never touch the user's real `leo.db`; test on copies (`sqlite3 .backup` into the scratchpad).
- Tests: `uv run pytest -v` from the repo root and `cd leo-cli && uv run pytest -v`.
- No new runtime dependency (no Alembic): one table and a list of steps is enough for one SQLite/Postgres store.
- `LEO_SEARCH=0` / `LEO_BROWSER=0` still turn an extra off completely (no download, nothing shown).
- Docker and hosted installs are unchanged: on-demand is only on when `start.sh` sets `LEO_EXTRAS_DIR`.

## Review Focus

- API and worker start together on the same file: two `Store()`s migrate at once → one applies each step, the other
  waits and sees it done (file lock on SQLite, advisory lock on Postgres). Test: two threads, steps applied once.
- A database older than accounts (no `user_id`, no users columns) upgrades with its rows intact. Test from a fixture.
- A database newer than this code (version above the latest) → refuse to start with a clear message, never downgrade.
- Two searches at once on first use → one download, both wait for it. Test: concurrent `ensure("search")` runs the
  installer once.
- The download fails (offline) → the tool says why ("Web search could not be downloaded: …"), Settings shows it, and
  the next use tries again. Test: failing installer, then succeeding one.

---

### Task 1: Versioned migrations

**Files:**
- Create: `backend/migrations.py`
- Modify: `backend/store.py` (`__init__`: replace `_add_user_id_columns` / `_migrate`)
- Create: `tests/fixtures/leo-v1-schema.sql` (schema of a fresh database made by `main` today, from `sqlite3 .schema`)
- Test: `tests/test_migrations.py`

**Interfaces:**
- Produces: `migrations.LATEST: int`; `migrations.STEPS: list[tuple[int, str, Callable[[Connection], None]]]`;
  `migrations.upgrade(engine, metadata, lock_dir: Path) -> int` (returns the version now in the database);
  `migrations.current(engine) -> int | None`; `migrations.add_column(db, table, column, ddl)` and
  `migrations.create_index(db, sql)` helpers (idempotent) for later steps; `TooNew(RuntimeError)`.

- [ ] Tests (`tests/test_migrations.py`):
  - `test_fresh_database_is_stamped_latest`: new Store → `current(engine) == LATEST`; schema equals the fixture
    (tables, columns, indexes) plus `schema_version`.
  - `test_today_database_upgrades_in_place`: build a DB from `leo-v1-schema.sql`, insert a user, connection,
    conversation, message, run, event; open `Store` → all rows read back the same, version stamped.
  - `test_pre_accounts_database_gets_user_columns`: tables without `user_id` / user profile columns → added, rows kept,
    short-digest sessions deleted (today's behaviour).
  - `test_upgrade_is_idempotent` and `test_concurrent_upgrades_apply_each_step_once` (two threads, a counting step).
  - `test_newer_database_refuses`: stamp `LATEST + 1` → `TooNew` naming both versions.
  - `test_upgraded_schema_matches_fresh`: fixture DB upgraded == fresh DB (columns per table, index names).
- [ ] Run: `uv run pytest tests/test_migrations.py -v` → FAIL (no module).
- [ ] Implement. Step 1 `"baseline"` = today's `_add_user_id_columns` body. `upgrade`: lock, `create_all`, if fresh
  stamp `LATEST`, else run steps above `current()` in order, each in its own transaction with its version row.
- [ ] Run tests, then the whole suite.
- [ ] Check a copy of the real `leo.db` (`sqlite3 <path> ".backup <scratch>"`): row counts per table before == after.
- [ ] Commit.

### Task 2: On-demand extras manager

**Files:**
- Create: `backend/extras.py`
- Modify: `backend/dev.py` (configure and stop), `backend/tools.py` (`web_search`), `backend/connectors.py`
  (`address`/`check`, `visible`, `ensure_builtin_browser`), `backend/orchestrator.py` (`research` event)
- Test: `tests/test_extras.py`

**Interfaces:**
- Produces: `Extras(root: Path, data_dir: Path, search_port: int | None, browser_port: int | None,
  proxy_port: int | None, runner=None)`; `await extras.ensure(name) -> str` (the service URL; raises `ExtraError`);
  `extras.status() -> dict[str, {"state": "missing"|"installing"|"ready"|"failed", "message": str}]`;
  `extras.planned_search_url`, `extras.offers(name) -> bool`; module-level `extras.manager: Extras | None` and
  `configure(config) -> Extras | None` reading `LEO_EXTRAS_DIR`, `LEO_SEARCH_ON_DEMAND`, `LEO_BROWSER_ON_DEMAND`,
  `LEO_SEARCH_PORT`, `LEO_BROWSER_PORT`, `LEO_BROWSER_PROXY_PORT`; `stop()`.
- `ensure("search")` runs `deploy/searxng/install.sh`, starts `searx.webapp` like `start.sh`, waits for `/config`.
  `ensure("browser")` runs `deploy/browser/install.sh`, starts `backend.egress` and `deploy/browser/run.sh` like
  `start.sh` (secret from `secrets.token_hex(32)` in the environment only), waits for MCP `initialize`, then sets
  `config.browser_url`. The installers print a failure and exit 0, so "installed" is checked afterwards
  (`.leo-installed` marker; `server.js --check`).

- [ ] Tests with a fake `runner` (no download): one install for concurrent `ensure`; failure → `failed` + message,
  next call retries; `offers()` false when the variable is unset; `web_search` on the planned URL calls `ensure`
  first; built-in browser connector visible while the browser is on demand and `check()` starts it.
- [ ] Implement; run tests; commit.

### Task 3: Installers, Settings, docs

**Files:** `setup.sh`, `start.sh`, `install.sh`, `install.ps1`, `pyproject.toml` (comment only: the extras are not
Python dependencies), `backend/api.py` (`/api/settings` adds `extras`; `POST /api/extras/{name}` admin "Download now"),
`frontend/src/pages/index.astro`, `frontend/src/scripts/chat.ts`, `docs/configuration.md`, `README.md`, tests in
`tests/test_launcher.py`, `tests/test_api.py`.

- [ ] `setup.sh`: install the extras only with `LEO_EXTRAS=now` (or `install.sh --with-extras`).
- [ ] `start.sh`: when an extra is not installed, do not install it; export `LEO_EXTRAS_DIR`, `LEO_*_ON_DEMAND=1` and
  say "Web search: downloads the first time it is used".
- [ ] `install.ps1`: pass `--with-extras` through.
- [ ] Settings: the web search hint and the Browser connector card show "Downloads the first time it is used (about
  N MB)", "Downloading…", or the failure, with a "Download now" button.
- [ ] Docs: `docs/configuration.md` section "Web search and the browser download on first use"; README drops
  "Database migrations are not available yet" and mentions upgrades migrate the database.
- [ ] Tests: launcher scripts parse; settings response carries `extras`; install endpoint is admin-only.
- [ ] Full suite, both test commands; commit; push; open the PR listing what is not verified (Windows/WSL2 install,
  the nine sign-in connectors).
