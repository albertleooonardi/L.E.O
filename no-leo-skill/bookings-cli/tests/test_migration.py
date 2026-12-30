import sqlite3

from migration import MigrationError, migrate
from tests.helpers import LEGACY_ROWS, MIGRATED_ROWS, DisposableDb

# Authorizer actions that change the database (values from sqlite3.h).
WRITE_ACTIONS = {
    sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_ALTER_TABLE,
}

JOINED = """
    SELECT b.id, b.guest_name, r.name, b.stay_date, b.amount_cents, b.status
    FROM bookings b JOIN rooms r ON r.id = b.room_id ORDER BY b.id
"""


class Migration(DisposableDb):
    def legacy_rows(self):
        return self.connect().execute("SELECT * FROM bookings ORDER BY id").fetchall()

    def assert_migrated(self, expected=MIGRATED_ROWS):
        conn = self.connect()
        self.assertEqual(conn.execute(JOINED).fetchall(), expected)
        self.assertEqual(
            conn.execute("SELECT name FROM rooms ORDER BY name").fetchall(),
            sorted({(row[2],) for row in expected}),
        )
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_preserves_every_booking_and_stores_each_room_once(self):
        self.assertTrue(migrate(self.connect()))
        self.assert_migrated()

    def test_only_void_status_is_normalised(self):
        conn = self.connect()
        conn.execute("INSERT INTO bookings VALUES (105, 'Lee', 'C3', '2027-01-14', 1, 'pending')")
        conn.commit()
        migrate(conn)
        self.assertEqual(
            conn.execute("SELECT id, status FROM bookings ORDER BY id").fetchall(),
            [(101, "confirmed"), (102, "cancelled"), (103, "confirmed"),
             (104, "cancelled"), (105, "pending")])

    def test_new_schema_replaces_room_text_with_enforced_foreign_key(self):
        migrate(self.connect())
        conn = self.connect()
        columns = [row[1] for row in conn.execute("PRAGMA table_info(bookings)")]
        self.assertEqual(columns, [
            "id", "guest_name", "room_id", "stay_date", "amount_cents", "status"])
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(tables, {"bookings", "rooms"})
        conn.execute("PRAGMA foreign_keys = ON")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
            conn.execute(
                "INSERT INTO bookings VALUES (105, 'X', 999, '2027-01-14', 1, 'confirmed')")

    def test_rerun_changes_nothing(self):
        migrate(self.connect())
        before = self.dump()
        self.assertFalse(migrate(self.connect()))
        self.assertEqual(self.dump(), before)
        self.assert_migrated()

    def test_failure_at_any_write_leaves_legacy_database_and_can_be_retried(self):
        before = self.dump()
        fail_at = 0
        while True:
            fail_at += 1
            self.assertLess(fail_at, 200, "migration never succeeded")
            conn = self.connect()
            seen = 0

            def deny_nth_write(action, *_):
                nonlocal seen
                if action in WRITE_ACTIONS:
                    seen += 1
                    if seen == fail_at:
                        return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            conn.set_authorizer(deny_nth_write)
            try:
                migrate(conn)
            except sqlite3.DatabaseError:
                with self.subTest(fail_at=fail_at):
                    self.assertFalse(conn.in_transaction)
                    conn.close()
                    self.assertEqual(self.dump(), before)
                continue
            break
        # The final pass denied nothing: it is the retry after the failures.
        self.assertGreater(fail_at, 5, "injection hit too few write steps")
        self.assert_migrated()

    def test_disk_full_midway_through_copy_leaves_usable_legacy_database(self):
        # Enough rows that copying needs many pages, so the space runs out
        # part-way through the row copy rather than while creating tables.
        conn = self.connect()
        extra = [(1000 + i, "Guest %d" % i, "R%d" % (i % 7), "2027-02-01", i, "confirmed")
                 for i in range(5000)]
        conn.executemany("INSERT INTO bookings VALUES (?, ?, ?, ?, ?, ?)", extra)
        conn.commit()
        before = self.dump()

        pages = conn.execute("PRAGMA page_count").fetchone()[0]
        conn.execute("PRAGMA max_page_count = %d" % (pages + 10))
        statements = []
        conn.set_trace_callback(statements.append)
        with self.assertRaisesRegex(sqlite3.OperationalError, "full"):
            migrate(conn)
        conn.set_trace_callback(None)
        self.assertTrue(any("INSERT INTO bookings_new" in s for s in statements))
        self.assertFalse(any("DROP TABLE" in s for s in statements))
        self.assertEqual(self.dump(), before)

        # Same connection still reads and writes the legacy schema.
        conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = 101")
        conn.execute("UPDATE bookings SET status = 'confirmed' WHERE id = 101")
        conn.commit()
        self.assertEqual(self.legacy_rows(), LEGACY_ROWS + extra)

        conn.execute("PRAGMA max_page_count = 1000000")
        self.assertTrue(migrate(conn))
        self.assert_migrated(MIGRATED_ROWS + extra)

    def test_unrecognised_schema_is_refused_unchanged(self):
        conn = self.connect()
        conn.execute("ALTER TABLE bookings ADD COLUMN notes TEXT")
        conn.commit()
        before = self.dump()
        with self.assertRaises(MigrationError):
            migrate(conn)
        self.assertEqual(self.dump(), before)

    def test_refuses_to_run_inside_callers_transaction(self):
        conn = self.connect()
        conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = 101")
        with self.assertRaises(MigrationError):
            migrate(conn)
        self.assertTrue(conn.in_transaction)
