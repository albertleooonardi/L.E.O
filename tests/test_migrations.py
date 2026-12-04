"""Versioned schema migrations: fresh databases, today's databases, older ones, and concurrent starts."""
import sqlite3
import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from backend import migrations
from backend.config import Config
from backend.store import Store, metadata

FIXTURE = Path(__file__).parent / "fixtures" / "leo-v1-schema.sql"


def shape(db_path):
    """Tables → sorted columns, and the set of index names (SQLite's own autoindexes left out)."""
    engine = create_engine(f"sqlite:///{db_path}")
    found = inspect(engine)
    tables = {t: sorted((c["name"], str(c["type"]), c["nullable"]) for c in found.get_columns(t)) for t in found.get_table_names()}
    indexes = {(t, i["name"], bool(i["unique"])) for t in found.get_table_names() for i in found.get_indexes(t)}
    engine.dispose()
    return tables, indexes


def from_fixture(path):
    with sqlite3.connect(path) as db:
        db.executescript(FIXTURE.read_text())
    return path


def open_store(path):
    store = Store(Config(data_dir=path))
    store.engine.dispose()
    return store


def test_fresh_database_is_stamped_latest_and_matches_todays_schema(tmp_path):
    store = open_store(tmp_path)
    assert migrations.current(store.engine) == migrations.LATEST
    from_fixture(tmp_path / "today.db")
    tables, indexes = shape(tmp_path / "leo.db")
    want_tables, want_indexes = shape(tmp_path / "today.db")
    assert set(tables) - {"schema_version"} == set(want_tables)
    assert {t: c for t, c in tables.items() if t != "schema_version"} == want_tables
    assert {i for i in indexes if i[0] != "schema_version"} == want_indexes


def test_todays_database_upgrades_in_place(tmp_path):
    db = from_fixture(tmp_path / "leo.db")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO users (id, username, password_hash, created_at, email) VALUES ('u1', 'ana', 'x', 1, 'a@b.c')")
        conn.execute("INSERT INTO connections (id, user_id, config, secret, cooldown_until) VALUES ('c1', 'u1', '{\"name\": \"m\"}', 's', 0)")
        conn.execute("INSERT INTO conversations (id, user_id, title, updated_at) VALUES ('v1', 'u1', 'Hello', 2)")
        conn.execute("INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES ('m1', 'v1', 'user', 'hi', 3)")
        conn.execute("INSERT INTO user_sessions (id, user_id, token_hash, expires_at, created_at) VALUES ('s1', 'u1', ?, 9e9, 1)", ("a" * 64,))
        conn.execute("INSERT INTO settings (id, config) VALUES (1, '{\"mode\": \"quick\"}')")
    before = {t: sqlite3.connect(db).execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
              for t in ("users", "connections", "conversations", "messages", "user_sessions", "settings", "skills")}
    store = open_store(tmp_path)
    assert migrations.current(store.engine) == migrations.LATEST
    after = {t: sqlite3.connect(db).execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in before}
    assert after == before  # Nothing lost, nothing reseeded (no starter skills added to an existing database).
    assert store.get_user("u1")["email"] == "a@b.c"


def test_pre_accounts_database_gets_its_user_columns(tmp_path):
    db = tmp_path / "leo.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE connections (id VARCHAR(36) PRIMARY KEY, config JSON NOT NULL, secret TEXT, cooldown_until FLOAT NOT NULL);
            CREATE TABLE conversations (id VARCHAR(36) PRIMARY KEY, title TEXT NOT NULL, updated_at FLOAT NOT NULL, active_run VARCHAR(36));
            CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(80) UNIQUE NOT NULL, password_hash VARCHAR(255) NOT NULL, created_at FLOAT NOT NULL);
            CREATE TABLE user_sessions (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(36) NOT NULL, token_hash VARCHAR(255) NOT NULL, expires_at FLOAT NOT NULL, created_at FLOAT NOT NULL);
            CREATE TABLE skills (id VARCHAR(40) PRIMARY KEY, config JSON NOT NULL, position INTEGER NOT NULL);
            INSERT INTO connections VALUES ('c1', '{}', NULL, 0);
            INSERT INTO conversations VALUES ('v1', 'Old chat', 1, NULL);
            INSERT INTO users VALUES ('u1', 'ana', 'x', 1);
            INSERT INTO user_sessions VALUES ('old', 'u1', 'short-plain-token', 9e9, 1);
        """)
    store = open_store(tmp_path)
    columns = {c["name"] for c in inspect(store.engine).get_columns("connections")}
    assert "user_id" in columns
    assert {"email", "display_name", "avatar_url"} <= {c["name"] for c in inspect(store.engine).get_columns("users")}
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT title FROM conversations").fetchall() == [("Old chat",)]
        assert conn.execute("SELECT count(*) FROM user_sessions").fetchone() == (0,)  # Pre-digest sessions can never match.
    assert migrations.current(store.engine) == migrations.LATEST


def test_upgraded_schema_matches_a_fresh_one(tmp_path):
    (tmp_path / "old").mkdir()
    (tmp_path / "new").mkdir()
    from_fixture(tmp_path / "old" / "leo.db")
    open_store(tmp_path / "old")
    open_store(tmp_path / "new")
    assert shape(tmp_path / "old" / "leo.db") == shape(tmp_path / "new" / "leo.db")


def test_reopening_changes_nothing(tmp_path):
    open_store(tmp_path)
    first = shape(tmp_path / "leo.db")
    store = open_store(tmp_path)
    assert shape(tmp_path / "leo.db") == first
    with store.engine.connect() as db:
        assert [row[0] for row in db.execute(text("SELECT version FROM schema_version ORDER BY version"))] == list(range(1, migrations.LATEST + 1))


def test_a_database_from_a_newer_version_is_refused(tmp_path):
    store = open_store(tmp_path)
    with store.engine.begin() as db:
        db.execute(text("INSERT INTO schema_version (version, name, applied_at) VALUES (:v, 'future', 0)"), {"v": migrations.LATEST + 1})
    with pytest.raises(migrations.TooNew, match=str(migrations.LATEST + 1)):
        Store(Config(data_dir=tmp_path))


def test_concurrent_upgrades_apply_each_step_once(tmp_path, monkeypatch):
    from_fixture(tmp_path / "leo.db")
    applied = []

    def step(db):
        applied.append(1)
        migrations.add_column(db, "quotas", "note", "TEXT")

    monkeypatch.setattr(migrations, "STEPS", migrations.STEPS + [(migrations.LATEST + 1, "test step", step)])
    monkeypatch.setattr(migrations, "LATEST", migrations.LATEST + 1)
    errors = []

    def start():
        try:
            engine = create_engine(f"sqlite:///{tmp_path / 'leo.db'}", connect_args={"timeout": 30})
            migrations.upgrade(engine, metadata, tmp_path)
            engine.dispose()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=start) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert applied == [1]


def test_add_column_and_create_index_are_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'x.db'}")
    with engine.begin() as db:
        db.execute(text("CREATE TABLE t (id INTEGER PRIMARY KEY)"))
        for _ in range(2):
            migrations.add_column(db, "t", "label", "TEXT")
            migrations.create_index(db, "CREATE INDEX IF NOT EXISTS ix_t_label ON t (label)")
    assert "label" in {c["name"] for c in inspect(engine).get_columns("t")}
