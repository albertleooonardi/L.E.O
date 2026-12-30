#!/usr/bin/env python3
"""Bookings CLI: migrate a legacy database, then list and summarize it."""

import argparse
import sqlite3
import sys
from pathlib import Path

from migration import LEGACY_COLUMNS, MigrationError, bookings_columns, migrate

LIST_SQL = """
SELECT b.id, b.guest_name, r.name AS room, b.stay_date, b.amount_cents, b.status
FROM bookings b JOIN rooms r ON r.id = b.room_id ORDER BY b.id"""

SUMMARY_SQL = """
SELECT status, COUNT(*) AS count, SUM(amount_cents) AS amount_cents
FROM bookings GROUP BY status ORDER BY status"""


def print_query(conn, sql):
    if bookings_columns(conn) == LEGACY_COLUMNS:
        raise MigrationError("database uses the legacy schema; run the migrate command first")
    cursor = conn.execute(sql)
    print("\t".join(column[0] for column in cursor.description))
    for row in cursor:
        print("\t".join(str(value) for value in row))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="SQLite database file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="move a legacy database to the new schema")
    commands.add_parser("list", help="list all bookings")
    commands.add_parser("summary", help="show count and amount by status")
    args = parser.parse_args(argv)

    # Never create a missing database, and only open for writing to migrate.
    mode = "rw" if args.command == "migrate" else "ro"
    conn = None
    try:
        conn = sqlite3.connect("%s?mode=%s" % (args.db.resolve().as_uri(), mode), uri=True)
        if args.command == "migrate":
            print("migrated" if migrate(conn) else "already migrated")
        else:
            print_query(conn, LIST_SQL if args.command == "list" else SUMMARY_SQL)
    except (sqlite3.Error, MigrationError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
