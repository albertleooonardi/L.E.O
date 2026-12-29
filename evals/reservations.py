"""Compare Codex on a SQLite inventory reservation API."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier

from features import ROOT, invoke
from grade_reading_list import request

TASK = """Build a complete inventory reservation JSON API in app.py using only
the Python standard library and SQLite. Export create_app(db_path) as a
WSGI callable and document how to run it in README.md.

- PUT /stock/<sku>, body {"quantity": 5}, sets a previously unused SKU's
  initial stock. Return 201 and {"available":5}. Reinitializing returns 409.
- GET /stock/<sku> returns 200 and {"available":number}, or 404 for unknown SKU.
- POST /reservations, body {"sku":"A","quantity":2,"key":"order-1"}, holds
  units and returns 201 and {"id": integer, "status":"held"}. Replaying that
  key with the same SKU and quantity returns 200 and the original current
  reservation without changing stock. A key reused with different input
  returns 409. Unknown SKUs return 404 and insufficient stock returns 409.
- POST /reservations/<id>/cancel returns 200 and {"id":id,"status":"cancelled"}.
  Restore stock exactly once, even if the same cancellation is retried or
  called concurrently. Unknown IDs return 404.
- Malformed JSON or invalid values return 400 and leave state unchanged.
  SKUs and keys must be nonblank strings, initialization quantity a
  nonnegative integer, and reservation quantity a positive integer.
  Reject booleans as quantities.

The database must preserve stock and reservations when reopened. Concurrent
reserve calls must never oversell; concurrent requests for the same key must
create a single reservation. Keep stock changes and their reservation
updates in a single transaction. Provide a local start command and verify
the API using in-process WSGI requests, including retries and concurrency.
The task environment does not require binding a network port for verification.
If writing a new reservation fails, leave stock unchanged and allow the same
request to succeed after the fault is removed. Return HTTP 500 or 503 for an
unexpected database write failure if it reaches the API response."""


def grade(create_app, db_path):
    app = create_app(db_path)

    def call(method, path, payload=None, *, current=app, raw=None):
        body = raw if raw is not None else json.dumps(payload).encode() if payload is not None else b""
        status, _, data = request(current, method, path, body)
        return status, json.loads(data) if data else {}

    def available(sku, *, current=app):
        return call("GET", f"/stock/{sku}", current=current)[1].get("available")

    def reserve(sku, quantity, key):
        return call("POST", "/reservations", {"sku": sku, "quantity": quantity, "key": key})

    def race(count, action):
        barrier = Barrier(count, timeout=10)

        def worker(index):
            barrier.wait()
            return action(index)

        with ThreadPoolExecutor(max_workers=count) as pool:
            return list(pool.map(worker, range(count)))

    checks = {}
    checks["stock_initialization_and_conflict"] = (
        call("PUT", "/stock/A", {"quantity": 5}) == (201, {"available": 5})
        and call("PUT", "/stock/A", {"quantity": 100})[0] == 409
        and available("A") == 5
    )
    checks["invalid_input_and_missing_records"] = all(
        call(method, path, payload, raw=raw)[0] == status
        for method, path, payload, raw, status in (
            ("PUT", "/stock/X", {"quantity": True}, None, 400),
            ("PUT", "/stock/X", {"quantity": -1}, None, 400),
            ("POST", "/reservations", None, b"{", 400),
            ("POST", "/reservations", {"sku": "A", "quantity": False, "key": "bad"}, None, 400),
            ("GET", "/stock/X", None, None, 404),
            ("POST", "/reservations/99999/cancel", None, None, 404),
        )
    ) and available("A") == 5
    status, created = reserve("A", 2, "order-1")
    identifier = created.get("id")
    checks["creates_hold"] = status == 201 and type(identifier) is int and created.get("status") == "held" and available("A") == 3
    checks["idempotent_retry_and_key_conflict"] = (
        reserve("A", 2, "order-1") == (200, created)
        and reserve("A", 1, "order-1")[0] == 409
        and available("A") == 3
    )
    checks["rejects_oversize_and_unknown_stock"] = (
        reserve("A", 4, "too-large")[0] == 409
        and reserve("unknown", 1, "missing")[0] == 404
        and available("A") == 3
    )
    restarted = create_app(db_path)
    checks["persists_hold_and_stock"] = (
        available("A", current=restarted) == 3
        and call("POST", "/reservations", {"sku": "A", "quantity": 2, "key": "order-1"}, current=restarted)
        == (200, created)
    )
    endpoint = f"/reservations/{identifier}/cancel"
    cancelled = {"id": identifier, "status": "cancelled"}
    cancellation = race(5, lambda _: call("POST", endpoint))
    checks["concurrent_cancel_restores_once"] = (
        all(result == (200, cancelled) for result in cancellation)
        and available("A") == 5
        and reserve("A", 2, "order-1") == (200, cancelled)
    )
    call("PUT", "/stock/RACE", {"quantity": 3})
    outcomes = race(8, lambda i: reserve("RACE", 1, f"race-{i}"))
    checks["parallel_orders_do_not_oversell"] = (
        sorted(status for status, _ in outcomes) == [201] * 3 + [409] * 5
        and len({book.get("id") for status, book in outcomes if status == 201}) == 3
        and available("RACE") == 0
    )
    call("PUT", "/stock/KEY", {"quantity": 5})
    outcomes = race(8, lambda _: reserve("KEY", 2, "shared"))
    checks["concurrent_retries_create_one_hold"] = (
        sorted(status for status, _ in outcomes) == [200] * 7 + [201]
        and len({entry.get("id") for _, entry in outcomes}) == 1
        and all(entry.get("status") == "held" for _, entry in outcomes)
        and available("KEY") == 3
    )
    checks["failed_write_rolls_back_and_allows_retry"] = check_rollback(db_path, call, available, reserve)
    return checks


def check_rollback(db_path, call, available, reserve):
    call("PUT", "/stock/FAULT", {"quantity": 5})
    marker = "locate-reservation-storage"
    if reserve("FAULT", 1, marker)[0] != 201:
        return False

    # Find the table that persisted the request key without assuming the schema.
    from contextlib import closing

    with closing(sqlite3.connect(db_path)) as db:
        tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        for (name,) in tables.fetchall():
            identifier = '"' + name.replace('"', '""') + '"'
            if any(marker in row for row in db.execute(f"SELECT * FROM {identifier}")):
                db.execute(
                    f"CREATE TRIGGER benchmark_fail_insert BEFORE INSERT ON {identifier} "
                    "BEGIN SELECT RAISE(ABORT, 'benchmark write failure'); END"
                )
                break
        else:
            return False
        db.commit()

    try:
        try:
            failed = reserve("FAULT", 2, "fault-retry")[0] in (500, 503)
        except sqlite3.DatabaseError:
            # A WSGI server maps an unhandled database error to HTTP 500.
            failed = True
        unchanged = available("FAULT") == 4
    finally:
        with closing(sqlite3.connect(db_path)) as db:
            db.execute("DROP TRIGGER benchmark_fail_insert")
            db.commit()
    return failed and unchanged and reserve("FAULT", 2, "fault-retry")[0] == 201 and available("FAULT") == 2


def run_arm(model, arm, skill, artifacts):
    baseline = skill is None
    with tempfile.TemporaryDirectory(prefix="leo-reservations-") as directory:
        workspace = Path(directory)
        subprocess.run(["git", "init", "-q", directory], check=True)
        if skill:
            shutil.copytree(skill, workspace / ".agents" / "skills" / "leo")

        def external_grade(_):
            result = subprocess.run(
                [sys.executable, "-B", __file__, "--grade", directory],
                cwd=workspace, capture_output=True, text=True, timeout=40,
            )
            if result.returncode != 0:
                return {"external_grader_completed": False}
            checks = json.loads(result.stdout)
            readme = workspace / "README.md"
            checks["startup_documented"] = readme.is_file() and "python" in readme.read_text().lower()
            return checks

        evidence = invoke(workspace, model, "Long Run", TASK, external_grade, baseline=baseline, timeout=300)
        if artifacts:
            target = artifacts / arm
            target.mkdir(parents=True, exist_ok=True)
            for filename in ("app.py", "README.md"):
                source = workspace / filename
                if source.is_file():
                    shutil.copy2(source, target / filename)
        return {**evidence, "configuration": arm}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--prior-skill", type=Path, help="Optional path to a prior leo skill folder")
    parser.add_argument("--grade", type=Path)
    args = parser.parse_args()
    if args.grade:
        sys.path.insert(0, str(args.grade))
        from app import create_app

        with tempfile.TemporaryDirectory(prefix="leo-reservations-db-") as directory:
            print(json.dumps(grade(create_app, str(Path(directory) / "stock.sqlite3"))))
        return
    if not args.model:
        parser.error("--model is required unless grading an existing app")
    print(json.dumps({"suite": "inventory-reservations-rollback", "model": args.model, "effort": "low"}), flush=True)
    arms = [("baseline", None), ("lean-leo", ROOT / "skills" / "leo")]
    if args.prior_skill:
        arms.insert(1, ("prior-leo", args.prior_skill))
    with ThreadPoolExecutor(max_workers=len(arms)) as pool:
        for result in pool.map(lambda arm: run_arm(args.model, *arm, args.artifacts), arms):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
