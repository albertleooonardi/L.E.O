# Bookings CLI

A small bookings app on SQLite. It needs Python 3 and nothing else.
Run every command from this folder.

## Initialize

Create a legacy database, `bookings.db`, from the fixture:

```sh
python3 -c "import sqlite3; sqlite3.connect('bookings.db').executescript(open('fixtures/legacy.sql').read())"
```

This fails with `table bookings already exists` if the database is already
there. Skip this step if you have an existing legacy database.

## Migrate

Back up any database you care about first; there is no command to undo a
migration.

```sh
cp bookings.db bookings-backup.db
python3 bookings.py --db bookings.db migrate
```

It prints `migrated`, or `already migrated` if there was nothing to do.

- Room names move to a `rooms` table, and `bookings.room_id` refers to it.
- The status `void` becomes `cancelled`. Everything else is kept as it was.
- It runs in one transaction. If it fails, the database stays on the legacy
  schema with its data intact, and you can run the command again.
- A `bookings` table whose columns differ from the fixture's is refused.

## List and summarize

Both need a migrated database. Output is tab-separated, amounts are in cents.

```sh
python3 bookings.py --db bookings.db list
python3 bookings.py --db bookings.db summary
```

For the fixture, the summary is:

```
status	count	amount_cents
cancelled	2	24000
confirmed	2	23500
```

Errors go to stderr with exit code 1.

## Writing to the database from other code

SQLite checks foreign keys only when a connection asks for it. Run
`PRAGMA foreign_keys = ON` on each connection that writes bookings.

## Test

```sh
python3 -m unittest
```
