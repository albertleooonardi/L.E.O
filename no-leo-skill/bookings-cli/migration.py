"""Move room names out of bookings into a rooms table, atomically.

The legacy status "void" becomes "cancelled"; other statuses are kept.
"""

LEGACY_COLUMNS = ["id", "guest_name", "room", "stay_date", "amount_cents", "status"]
MIGRATED_COLUMNS = ["id", "guest_name", "room_id", "stay_date", "amount_cents", "status"]

NEW_STATUS = "CASE status WHEN 'void' THEN 'cancelled' ELSE status END"

CREATE_AND_COPY = [
    """CREATE TABLE rooms (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
)""",
    """CREATE TABLE bookings_new (
  id INTEGER PRIMARY KEY,
  guest_name TEXT NOT NULL,
  room_id INTEGER NOT NULL REFERENCES rooms(id),
  stay_date TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL
)""",
    "INSERT INTO rooms (name) SELECT DISTINCT room FROM bookings ORDER BY room",
    """INSERT INTO bookings_new (id, guest_name, room_id, stay_date, amount_cents, status)
  SELECT b.id, b.guest_name, r.id, b.stay_date, b.amount_cents, """ + NEW_STATUS + """
  FROM bookings b JOIN rooms r ON r.name = b.room""",
]

ROWS_NOT_COPIED = """
SELECT COUNT(*) FROM (
  SELECT id, guest_name, room, stay_date, amount_cents, """ + NEW_STATUS + """ FROM bookings
  EXCEPT
  SELECT b.id, b.guest_name, r.name, b.stay_date, b.amount_cents, b.status
  FROM bookings_new b JOIN rooms r ON r.id = b.room_id
)"""

SWAP = [
    "DROP TABLE bookings",
    "ALTER TABLE bookings_new RENAME TO bookings",
]


class MigrationError(Exception):
    """The migration refused to run, or its own checks failed."""


def bookings_columns(conn):
    return [row[1] for row in conn.execute("PRAGMA table_info(bookings)")]


def migrate(conn):
    """Migrate the database; return False if it was already migrated.

    Everything happens in one transaction, so any failure leaves the legacy
    schema and data exactly as they were and the migration can be run again.
    """
    if conn.in_transaction:
        raise MigrationError("commit or roll back the open transaction first")

    # Python would otherwise manage transactions implicitly around our own.
    previous_isolation = conn.isolation_level
    conn.isolation_level = None
    try:
        # Take the write lock before inspecting the schema, so two concurrent
        # runs cannot both decide that they need to migrate.
        conn.execute("BEGIN IMMEDIATE")
        try:
            migrated = _migrate_in_transaction(conn)
            conn.execute("COMMIT")
            return migrated
        except BaseException:
            # SQLite rolls back by itself on some errors, such as a full disk.
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.isolation_level = previous_isolation


def _migrate_in_transaction(conn):
    columns = bookings_columns(conn)
    if columns == MIGRATED_COLUMNS:
        return False
    if columns != LEGACY_COLUMNS:
        raise MigrationError("unrecognised bookings schema: %s" % (columns or "no table"))

    for statement in CREATE_AND_COPY:
        conn.execute(statement)
    missing = conn.execute(ROWS_NOT_COPIED).fetchone()[0]
    if missing:
        raise MigrationError("%d bookings were not copied correctly" % missing)
    for statement in SWAP:
        conn.execute(statement)
    return True
