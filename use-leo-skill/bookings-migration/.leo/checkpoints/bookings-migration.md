# Checkpoint for bookings migration

Status: verified (Phases 1 and 2)

## Target
- Safe, rerunnable migration of the legacy database, with rollback and retry after a write failure.
- Legacy status `void` becomes `cancelled`; everything else is preserved.
- `migrate`, `list` and `summary` in `bookings.py`, reading the new schema.

## Verification
Evidence for every passed item: `python3 -m unittest -v` in this folder, 9 tests, OK. The Phase 1 evidence was reopened because `fixtures/legacy.sql` gained booking 104 (Noor, C3, 14500, `void`); all of it was rerun.

- IDs 101-104 and all fields preserved, `void` normalized, rooms A1, B2 and C3 exist, foreign key enforced — passed
- `summary`: 2 confirmed, 23500 cents; 2 cancelled, 24000 cents — passed
- Rerun changes nothing (full dump compared) — passed
- Injected failure before each statement, and a real SQLite "full" error, leave the legacy database intact, including `void`; retry succeeds — passed
  - With BEGIN/COMMIT removed in a scratch copy, both rollback tests failed
- `list` and `summary` refuse an unmigrated database; a missing path is not created — passed
- README commands run by hand on a fresh database — passed
- Process kill or power loss during migration; large databases; concurrent runs — not tested

Dependencies: Python 3.9.6, SQLite 3.54.0, and these files (SHA-256 prefixes):
- `bookings.py` 8171e3577e07
- `migration.py` 61375414034e
- `test_migration.py` b32004d95896
- `fixtures/legacy.sql` 502eec23204d

Recorded state: base commit 13eba9a, branch `personal-install-extras`. This whole folder is new and uncommitted.

## Decisions and current work
- `migrate` is now a `bookings.py` command; `python3 migration.py DB` was removed so there is one entry point.
- Only the exact value `void` is changed. Other unknown statuses are copied as is.
- A database migrated by the Phase 1 code already has `user_version = 1`, so a `void` in it would not be normalized. Phase 1 only migrated disposable databases.
- The migration recreates only the known table. Indexes or triggers added to a real `bookings` table would be lost; the fixture has none.

## Next action
- None required.
