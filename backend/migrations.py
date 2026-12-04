"""Versioned schema migrations: a `schema_version` table and numbered steps, applied in order at start.

How a database is brought up to date (`upgrade`), under a lock so the API and worker starting together never both
apply a step:

- Missing tables are created from the current `metadata` (`create_all` never changes a table that exists).
- A brand-new database runs step 1 (the baseline) and is then stamped at LATEST: `metadata` already has every later
  change, so the later steps must not run on it.
- A database from before versioning (no `schema_version` table) is at "0": it runs every step, from 1.
- Any other database runs the steps above its version, each in its own transaction with its version row.
- A database stamped above LATEST was written by a newer L.E.O.: refuse to start rather than run old code on it.

Adding a change to the schema:
1. Change the table in `backend/store.py` (that is what new databases get).
2. Append `(N, "what it does", function)` to STEPS, where the function makes an existing database match: use
   `add_column` and `create_index`, which skip work already done (a table created by `create_all` after the column
   was added to `metadata` already has it). Never edit or reorder a step that has shipped.
3. `tests/test_migrations.py::test_upgraded_schema_matches_a_fresh_one` then proves an old database ends up the same.
"""
import contextlib
import threading
import time
from pathlib import Path

from sqlalchemy import Column, Float, Integer, MetaData, String, Table, inspect, insert, select, text

version_metadata = MetaData()
schema_version = Table("schema_version", version_metadata,
    Column("version", Integer, primary_key=True), Column("name", String(200), nullable=False),
    Column("applied_at", Float, nullable=False))

_threads = threading.Lock()  # The file lock below is per open file; this covers threads of one process too.
POSTGRES_LOCK = 7415_2026  # Any constant shared by every L.E.O. process using the database.


class TooNew(RuntimeError):
    pass


def add_column(db, table, column, ddl):
    """ALTER TABLE `table` ADD COLUMN `column` `ddl`, unless the column is already there."""
    if column not in {c["name"] for c in inspect(db).get_columns(table)}:
        db.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def create_index(db, statement):
    """Run a CREATE [UNIQUE] INDEX IF NOT EXISTS statement (IF NOT EXISTS keeps it idempotent)."""
    db.execute(text(statement))


def baseline(db):
    """Version 1: the schema as it was before versioning. Databases from before accounts existed get their user_id
    columns, session and email indexes, and user profile columns; sessions whose token was stored before tokens were
    kept as SHA-256 digests are dropped (they can never match again)."""
    for table in ("connections", "conversations", "runs"):
        add_column(db, table, "user_id", "VARCHAR(36)")
        create_index(db, f"CREATE INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)")
    db.execute(text("DELETE FROM user_sessions WHERE length(token_hash) != 64"))
    create_index(db, "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_token_hash ON user_sessions (token_hash)")
    create_index(db, "CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id ON user_sessions (user_id)")
    for column, kind in (("email", "VARCHAR(255)"), ("display_name", "VARCHAR(120)"), ("avatar_url", "TEXT")):
        add_column(db, "users", column, kind)
    create_index(db, "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)")


STEPS = [(1, "baseline: the schema before versioned migrations", baseline)]
LATEST = 1


def current(engine):
    """The database's schema version: None before versioning (no table), else the highest step applied."""
    if not inspect(engine).has_table("schema_version"):
        return None
    with engine.connect() as db:
        found = db.execute(select(schema_version.c.version).order_by(schema_version.c.version.desc())).first()
    return found[0] if found else None


@contextlib.contextmanager
def _locked(engine, lock_dir):
    with _threads:
        if engine.dialect.name == "postgresql":
            with engine.connect() as db:
                db.execute(text("SELECT pg_advisory_lock(:key)"), {"key": POSTGRES_LOCK})
                db.commit()
                try:
                    yield
                finally:
                    db.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": POSTGRES_LOCK})
                    db.commit()
            return
        try:
            import fcntl
        except ImportError:  # Native Windows; L.E.O. runs in WSL2 there, so this is only a fallback.
            yield
            return
        Path(lock_dir).mkdir(parents=True, exist_ok=True)
        with open(Path(lock_dir) / "migrate.lock", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _stamp(db, version, name):
    db.execute(insert(schema_version).values(version=version, name=name, applied_at=time.time()))


def upgrade(engine, metadata, lock_dir):
    """Bring the database to LATEST (see the module docstring) and return the version it is now at."""
    with _locked(engine, lock_dir):
        fresh = not any(inspect(engine).has_table(name) for name in metadata.tables)
        have = current(engine) or 0
        if have > LATEST:
            raise TooNew(f"This database is at schema version {have}, but this L.E.O. knows versions up to {LATEST}. "
                         "Update L.E.O. (git pull) or use a backup made before the newer version ran.")
        metadata.create_all(engine)
        schema_version.create(engine, checkfirst=True)
        if fresh:
            with engine.begin() as db:
                baseline(db)
                for version, name, _ in STEPS:
                    _stamp(db, version, name)
            return LATEST
        for version, name, step in STEPS:
            if version > have:
                with engine.begin() as db:
                    step(db)
                    _stamp(db, version, name)
        return LATEST
