import subprocess
import sys

from tests.helpers import ROOT, DisposableDb


class Cli(DisposableDb):
    def run_cli(self, *args, db=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "bookings.py"), "--db", str(db or self.db), *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        )

    def assert_output(self, result, lines):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), lines)

    def assert_clean_error(self, result, message):
        self.assertEqual(result.returncode, 1)
        self.assertIn("error:", result.stderr)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_list_prints_every_booking_after_migration(self):
        self.assert_output(self.run_cli("migrate"), ["migrated"])
        self.assert_output(self.run_cli("list"), [
            "id\tguest_name\troom\tstay_date\tamount_cents\tstatus",
            "101\tMina\tA1\t2027-01-10\t12500\tconfirmed",
            "102\tRavi\tB2\t2027-01-11\t9500\tcancelled",
            "103\tAya\tA1\t2027-01-12\t11000\tconfirmed",
            "104\tNoor\tC3\t2027-01-13\t14500\tcancelled",
        ])

    def test_summary_counts_void_as_cancelled_after_migration(self):
        self.assert_output(self.run_cli("migrate"), ["migrated"])
        self.assert_output(self.run_cli("summary"), [
            "status\tcount\tamount_cents",
            "cancelled\t2\t24000",
            "confirmed\t2\t23500",
        ])

    def test_migrating_twice_reports_it_and_changes_nothing(self):
        self.assert_output(self.run_cli("migrate"), ["migrated"])
        before = self.dump()
        self.assert_output(self.run_cli("migrate"), ["already migrated"])
        self.assertEqual(self.dump(), before)

    def test_reading_a_legacy_database_asks_for_migration(self):
        before = self.dump()
        for command in ("list", "summary"):
            with self.subTest(command=command):
                self.assert_clean_error(self.run_cli(command), "run the migrate command")
        self.assertEqual(self.dump(), before)

    def test_migrate_reports_unrecognised_schema(self):
        conn = self.connect()
        conn.execute("ALTER TABLE bookings ADD COLUMN notes TEXT")
        conn.commit()
        before = self.dump()
        self.assert_clean_error(self.run_cli("migrate"), "unrecognised bookings schema")
        self.assertEqual(self.dump(), before)

    def test_missing_database_is_an_error_and_is_not_created(self):
        missing = self.db.with_name("missing.db")
        for command in ("migrate", "list", "summary"):
            with self.subTest(command=command):
                self.assert_clean_error(self.run_cli(command, db=missing), "unable to open")
                self.assertFalse(missing.exists())
