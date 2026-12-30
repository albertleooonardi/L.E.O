"""Migration and CLI checks. Every test uses a disposable database built from the fixture."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bookings import list_bookings, summarize
from migration import MigrationError, connect, migrate

HERE = Path(__file__).parent
LEGACY_ROWS = [
    (101, "Mina", "A1", "2027-01-10", 12500, "confirmed"),
    (102, "Ravi", "B2", "2027-01-11", 9500, "cancelled"),
    (103, "Aya", "A1", "2027-01-12", 11000, "confirmed"),
    (104, "Noor", "C3", "2027-01-13", 14500, "void"),
]
# The same rows, except that the migration turns 'void' into 'cancelled'.
ROWS = LEGACY_ROWS[:3] + [(104, "Noor", "C3", "2027-01-13", 14500, "cancelled")]
SUMMARY = [("cancelled", 2, 24000), ("confirmed", 2, 23500)]


class FailingConnection(sqlite3.Connection):
    """Raise once, just before the Nth statement; log every statement seen."""

    fail_at = None

    def execute(self, sql, *args):
        self.log = getattr(self, "log", [])
        self.log.append(sql)
        if len(self.log) == self.fail_at:
            raise sqlite3.OperationalError("injected failure")
        return super().execute(sql, *args)


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.count = 0
        self.db = self.make_db()

    def make_db(self):
        self.count += 1
        path = Path(self._tmp.name) / f"bookings{self.count}.db"
        conn = sqlite3.connect(str(path))
        conn.executescript((HERE / "fixtures" / "legacy.sql").read_text())
        conn.close()
        return path

    def open(self, path=None, **kwargs):
        conn = connect(path or self.db, **kwargs)
        self.addCleanup(conn.close)
        return conn

    def state(self, path):
        """Full contents and schema, read through a fresh connection."""
        conn = connect(path)
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            return version, list(conn.iterdump())
        finally:
            conn.close()

    def cli(self, command, db=None):
        return subprocess.run(
            [sys.executable, str(HERE / "bookings.py"), str(db or self.db), command],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        )

    def assert_migrated(self, path, rows=ROWS):
        conn = self.open(path)
        self.assertEqual(list_bookings(conn), rows)
        self.assertEqual(
            conn.execute("SELECT name FROM rooms ORDER BY name").fetchall(),
            [(name,) for name in sorted({r[2] for r in rows})],
        )
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(
            {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")},
            {"bookings", "rooms"},
        )

    def assert_legacy_and_usable(self, path, before):
        self.assertEqual(self.state(path), before)
        conn = self.open(path)
        self.assertEqual(
            conn.execute("SELECT * FROM bookings ORDER BY id").fetchall(), LEGACY_ROWS
        )
        with conn:  # writes work too, and no lock was left behind
            conn.execute(
                "INSERT INTO bookings VALUES (105, 'Omar', 'D4', '2027-01-14', 8000, 'confirmed')"
            )

    def test_migrates_and_preserves_every_field(self):
        self.assertTrue(migrate(self.open()))
        self.assert_migrated(self.db)
        self.assertEqual(summarize(self.open()), SUMMARY)
        columns = [r[1] for r in self.open().execute("PRAGMA table_info(bookings)")]
        self.assertEqual(
            columns, ["id", "guest_name", "room_id", "stay_date", "amount_cents", "status"]
        )

    def test_foreign_key_is_enforced(self):
        conn = self.open()
        migrate(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO bookings VALUES (105, 'Omar', 999, '2027-01-14', 8000, 'confirmed')"
            )

    def test_rerun_changes_nothing(self):
        migrate(self.open())
        after_first = self.state(self.db)
        self.assertFalse(migrate(self.open()))
        self.assertEqual(self.state(self.db), after_first)
        self.assert_migrated(self.db)

    def test_failure_at_every_statement_rolls_back_and_can_retry(self):
        probe = self.open(factory=FailingConnection)
        migrate(probe)
        statements = probe.log
        self.assertEqual(statements[-1], "COMMIT")

        for n, sql in enumerate(statements, 1):
            with self.subTest(statement=n, sql=" ".join(sql.split())[:50]):
                path = self.make_db()
                before = self.state(path)
                conn = self.open(path, factory=FailingConnection)
                conn.fail_at = n
                with self.assertRaisesRegex(sqlite3.OperationalError, "injected"):
                    migrate(conn)
                # conn stays open: rollback must not depend on closing it
                self.assert_legacy_and_usable(path, before)
                self.assertTrue(migrate(conn))
                self.assert_migrated(
                    path, ROWS + [(105, "Omar", "D4", "2027-01-14", 8000, "confirmed")]
                )

    def test_real_disk_full_error_rolls_back_and_can_retry(self):
        before = self.state(self.db)
        pages = self.open().execute("PRAGMA page_count").fetchone()[0]
        conn = self.open()
        # Room for the rooms table and its index, but not the new bookings table.
        conn.execute(f"PRAGMA max_page_count = {pages + 2}")
        with self.assertRaisesRegex(sqlite3.OperationalError, "full"):
            migrate(conn)
        self.assert_legacy_and_usable(self.db, before)
        self.assertTrue(migrate(self.open()))

    def test_unknown_schema_is_refused_untouched(self):
        conn = self.open()
        conn.execute("ALTER TABLE bookings ADD COLUMN notes TEXT")
        before = self.state(self.db)
        with self.assertRaises(MigrationError):
            migrate(conn)
        self.assertEqual(self.state(self.db), before)

    def test_command_line(self):
        first = self.cli("migrate")
        self.assertEqual((first.returncode, first.stdout), (0, "migrated\n"), first.stderr)
        second = self.cli("migrate")
        self.assertEqual((second.returncode, second.stdout), (0, "already migrated\n"))
        for command, expected in (("list", ROWS), ("summary", SUMMARY)):
            result = self.cli(command)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout.splitlines()[1:], ["\t".join(map(str, r)) for r in expected]
            )

    def test_reads_refuse_an_unmigrated_database(self):
        before = self.state(self.db)
        for command in ("list", "summary"):
            result = self.cli(command)
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn("migrate", result.stderr)
        self.assertEqual(self.state(self.db), before)

    def test_missing_database_is_not_created(self):
        missing = Path(self._tmp.name) / "missing.db"
        for command in ("migrate", "list", "summary"):
            self.assertEqual(self.cli(command, missing).returncode, 1)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
