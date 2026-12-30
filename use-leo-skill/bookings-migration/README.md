# Bookings CLI

Needs Python 3 (standard library only) and, for the first step, the `sqlite3`
command-line tool. Run the commands from this folder.

## Initialize

Build a legacy database from the fixture. Use a path that does not exist yet:

```sh
sqlite3 -bail bookings.db < fixtures/legacy.sql
```

## Migrate

```sh
python3 bookings.py bookings.db migrate
```

This moves room names into a `rooms` table, points each booking at its room, and
changes the legacy status `void` to `cancelled`. Booking IDs and all other values
stay the same. It prints `migrated`, or `already migrated` if there was nothing to do.

If a write fails, the whole migration rolls back and you can run it again. There is
no command to undo a completed migration, and `void` cannot be told apart from
`cancelled` afterwards, so copy a database you care about first. Indexes and
triggers that you added to the legacy `bookings` table are not carried over.

## List and summarize

Both commands need a migrated database. Amounts are in cents.

```sh
python3 bookings.py bookings.db list
python3 bookings.py bookings.db summary
```

For the fixture, `summary` prints this tab-separated table:

```
status	count	amount_cents
cancelled	2	24000
confirmed	2	23500
```

## Test

```sh
python3 -m unittest -v
```
