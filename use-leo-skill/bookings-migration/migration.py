"""Move room names out of bookings into a rooms table.

Run it with `python3 bookings.py DB migrate`. The legacy status 'void' becomes
'cancelled'; every other value is copied as is.

The change is one transaction: it either completes or leaves the legacy
database as it was. PRAGMA user_version = 1 marks a migrated database, so
running it again does nothing.
"""
import sqlite3
from pathlib import Path

VERSION = 1
LEGACY_COLUMNS = ["id", "guest_name", "room", "stay_date", "amount_cents", "status"]

STEPS = (
    "CREATE TABLE rooms (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)",
    "INSERT INTO rooms (name) SELECT DISTINCT room FROM bookings ORDER BY room",
    """CREATE TABLE bookings_new (
  id INTEGER PRIMARY KEY,
  guest_name TEXT NOT NULL,
  room_id INTEGER NOT NULL REFERENCES rooms(id),
  stay_date TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL
)""",
    """INSERT INTO bookings_new (id, guest_name, room_id, stay_date, amount_cents, status)
SELECT b.id, b.guest_name, r.id, b.stay_date, b.amount_cents,
  CASE b.status WHEN 'void' THEN 'cancelled' ELSE b.status END
FROM bookings b JOIN rooms r ON r.name = b.room""",
    "DROP TABLE bookings",
    "ALTER TABLE bookings_new RENAME TO bookings",
    f"PRAGMA user_version = {VERSION}",
)


class MigrationError(Exception):
    pass


def connect(path, **kwargs):
    """Open an existing database; never create one from a mistyped path."""
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, **kwargs)


def migrate(conn):
    """Return True if the database was migrated, False if it already was."""
    conn.isolation_level = None  # the explicit BEGIN/COMMIT below are the only ones
    conn.execute("PRAGMA foreign_keys = ON")
    # Take the write lock before checking the version, so two runs can't both migrate.
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == VERSION:
            conn.execute("ROLLBACK")
            return False
        columns = [row[1] for row in conn.execute("PRAGMA table_info(bookings)")]
        if version != 0 or columns != LEGACY_COLUMNS:
            raise MigrationError("not a legacy bookings database; nothing was changed")
        for sql in STEPS:
            conn.execute(sql)
        conn.execute("COMMIT")
        return True
    except BaseException:
        if conn.in_transaction:  # SQLite rolls back by itself on some errors
            conn.execute("ROLLBACK")
        raise
