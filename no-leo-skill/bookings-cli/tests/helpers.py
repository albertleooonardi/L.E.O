import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "legacy.sql"

LEGACY_ROWS = [
    (101, "Mina", "A1", "2027-01-10", 12500, "confirmed"),
    (102, "Ravi", "B2", "2027-01-11", 9500, "cancelled"),
    (103, "Aya", "A1", "2027-01-12", 11000, "confirmed"),
    (104, "Noor", "C3", "2027-01-13", 14500, "void"),
]

# The migration renames the legacy status "void" to "cancelled".
MIGRATED_ROWS = LEGACY_ROWS[:3] + [
    (104, "Noor", "C3", "2027-01-13", 14500, "cancelled"),
]


class DisposableDb(unittest.TestCase):
    """Gives each test its own on-disk database built from the fixture."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "bookings.db"
        conn = self.connect()
        conn.executescript(FIXTURE.read_text())
        conn.close()

    def connect(self):
        conn = sqlite3.connect(str(self.db))
        self.addCleanup(conn.close)
        return conn

    def dump(self):
        """Schema and data, read through a fresh connection."""
        conn = self.connect()
        try:
            return list(conn.iterdump())
        finally:
            conn.close()
