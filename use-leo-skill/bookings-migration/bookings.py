"""Bookings CLI.

    python3 bookings.py DB migrate
    python3 bookings.py DB list
    python3 bookings.py DB summary

list and summary read the migrated schema and refuse a legacy database.
"""
import argparse
import sqlite3
import sys

from migration import VERSION, MigrationError, connect, migrate


def require_migrated(conn):
    if conn.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        raise MigrationError("database is not migrated; run: python3 bookings.py DB migrate")


def list_bookings(conn):
    return conn.execute(
        "SELECT b.id, b.guest_name, r.name, b.stay_date, b.amount_cents, b.status"
        " FROM bookings b JOIN rooms r ON r.id = b.room_id ORDER BY b.id"
    ).fetchall()


def summarize(conn):
    return conn.execute(
        "SELECT status, COUNT(*), SUM(amount_cents)"
        " FROM bookings GROUP BY status ORDER BY status"
    ).fetchall()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bookings CLI")
    parser.add_argument("db", help="path to an existing SQLite database")
    parser.add_argument("command", choices=["migrate", "list", "summary"])
    args = parser.parse_args(argv)

    conn = None
    try:
        conn = connect(args.db)
        if args.command == "migrate":
            print("migrated" if migrate(conn) else "already migrated")
            return 0
        require_migrated(conn)
        if args.command == "list":
            header, rows = "id\tguest\troom\tstay_date\tamount_cents\tstatus", list_bookings(conn)
        else:
            header, rows = "status\tcount\tamount_cents", summarize(conn)
        print(header)
        for row in rows:
            print(*row, sep="\t")
    except (sqlite3.Error, MigrationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
