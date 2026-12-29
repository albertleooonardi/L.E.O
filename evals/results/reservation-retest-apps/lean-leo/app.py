"""SQLite-backed inventory reservation WSGI API."""

import argparse
from contextlib import closing
from http import HTTPStatus
import json
import re
import sqlite3
from wsgiref.simple_server import make_server


STOCK_PATH = re.compile(r"/stock/([^/]+)")
CANCEL_PATH = re.compile(r"/reservations/([0-9]+)/cancel")

# Decimal text keeps quantities exact beyond SQLite's signed integer range.
SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku TEXT PRIMARY KEY NOT NULL,
    available TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL REFERENCES stock(sku),
    quantity TEXT NOT NULL,
    key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('held', 'cancelled'))
);
"""


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _read_json(environ):
    length = int(environ.get("CONTENT_LENGTH") or "0")
    if length <= 0:
        raise ValueError("Expected a JSON body")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ValueError("Incomplete JSON body")
    return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)


def _nonblank(value):
    if not isinstance(value, str) or not value.strip():
        return False
    value.encode("utf-8")
    return True


def _error(status, message):
    return status, {"error": message}


def _initialize(db, sku, quantity):
    inserted = db.execute(
        "INSERT INTO stock VALUES (?, ?) ON CONFLICT(sku) DO NOTHING",
        (sku, str(quantity)),
    )
    if inserted.rowcount == 0:
        return _error(409, "SKU already initialized")
    return 201, {"available": quantity}


def _available(db, sku):
    row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
    return None if row is None else int(row[0])


def _reserve(db, sku, quantity, key):
    existing = db.execute(
        "SELECT id, sku, quantity, status FROM reservations WHERE key = ?", (key,)
    ).fetchone()
    if existing is not None:
        reservation_id, original_sku, original_quantity, status = existing
        if (sku, str(quantity)) != (original_sku, original_quantity):
            return _error(409, "Key already used with different input")
        return 200, {"id": reservation_id, "status": status}

    available = _available(db, sku)
    if available is None:
        return _error(404, "Unknown SKU")
    if available < quantity:
        return _error(409, "Insufficient stock")

    db.execute(
        "UPDATE stock SET available = ? WHERE sku = ?",
        (str(available - quantity), sku),
    )
    inserted = db.execute(
        "INSERT INTO reservations (sku, quantity, key, status) VALUES (?, ?, ?, 'held')",
        (sku, str(quantity), key),
    )
    if inserted.rowcount != 1:
        raise sqlite3.IntegrityError("Reservation was not inserted")
    return 201, {"id": inserted.lastrowid, "status": "held"}


def _cancel(db, reservation_id):
    row = db.execute(
        "SELECT sku, quantity, status FROM reservations WHERE id = ?", (reservation_id,)
    ).fetchone()
    if row is None:
        return _error(404, "Unknown reservation")
    sku, quantity, status = row
    if status == "held":
        db.execute(
            "UPDATE stock SET available = ? WHERE sku = ?",
            (str(_available(db, sku) + int(quantity)), sku),
        )
        db.execute(
            "UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,)
        )
    return 200, {"id": reservation_id, "status": "cancelled"}


def _write(db, operation, *args):
    # Acquire the writer lock before checking stock, key, or reservation status.
    with db:
        db.execute("BEGIN IMMEDIATE")
        return operation(db, *args)


def _dispatch(db, environ):
    method = environ["REQUEST_METHOD"]
    # WSGI passes PATH_INFO as a Latin-1 representation of the URL's bytes.
    path = environ["PATH_INFO"].encode("latin-1").decode("utf-8")
    stock = STOCK_PATH.fullmatch(path)
    cancel = CANCEL_PATH.fullmatch(path)

    if stock and method in ("GET", "PUT"):
        sku = stock[1]
        if not _nonblank(sku):
            return _error(400, "Expected a nonblank SKU")
        if method == "GET":
            available = _available(db, sku)
            if available is None:
                return _error(404, "Unknown SKU")
            return 200, {"available": available}

        data = _read_json(environ)
        quantity = data.get("quantity") if isinstance(data, dict) else None
        if type(quantity) is not int or quantity < 0:
            return _error(400, "Expected a nonnegative integer quantity")
        return _write(db, _initialize, sku, quantity)

    if method == "POST" and path == "/reservations":
        data = _read_json(environ)
        if not isinstance(data, dict):
            return _error(400, "Expected a JSON object")
        sku, quantity, key = (data.get(field) for field in ("sku", "quantity", "key"))
        if not _nonblank(sku) or not _nonblank(key) or type(quantity) is not int or quantity <= 0:
            return _error(400, "Expected a nonblank SKU and key and a positive integer quantity")
        return _write(db, _reserve, sku, quantity, key)

    if method == "POST" and cancel:
        if environ.get("CONTENT_LENGTH") not in (None, "", "0"):
            _read_json(environ)
        digits = cancel[1].lstrip("0")
        if len(digits) > 19 or not digits or int(digits) > 2**63 - 1:
            return _error(404, "Unknown reservation")
        return _write(db, _cancel, int(digits))

    return _error(404, "Unknown endpoint")


def create_app(db_path):
    """Create a WSGI application backed by a SQLite database file."""
    def connect():
        db = sqlite3.connect(db_path, timeout=10)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    with closing(connect()) as db:
        db.executescript(SCHEMA)

    def application(environ, start_response):
        try:
            with closing(connect()) as db:
                status, payload = _dispatch(db, environ)
        except (ValueError, RecursionError):
            status, payload = _error(400, "Invalid request")
        except sqlite3.Error:
            status, payload = _error(500, "Database operation failed")

        body = json.dumps(payload).encode("utf-8")
        start_response(
            f"{status} {HTTPStatus(status).phrase}",
            [("Content-Type", "application/json"), ("Content-Length", str(len(body)))],
        )
        return [body]

    return application


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db_path", help="SQLite database file to create or reopen")
    args = parser.parse_args()
    with make_server("127.0.0.1", 8000, create_app(args.db_path)) as server:
        print("Listening on http://127.0.0.1:8000", flush=True)
        server.serve_forever()
