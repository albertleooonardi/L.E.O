"""SQLite-backed inventory reservation WSGI application."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from http import HTTPStatus
from wsgiref.simple_server import make_server


_SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku TEXT PRIMARY KEY NOT NULL,
    available TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,
    sku TEXT NOT NULL REFERENCES stock(sku),
    quantity TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('held', 'cancelled'))
);
"""


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _read_json(environ, *, required):
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if length < 0:
            raise ValueError
        if not length and not required:
            return None
        body = environ["wsgi.input"].read(length)
        if len(body) != length:
            raise ValueError
        return json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise RequestError(400, "Malformed JSON") from None


def _nonblank(value):
    if not isinstance(value, str) or not value.strip():
        raise RequestError(400, "SKU and key must be nonblank strings")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise RequestError(400, "SKU and key must be valid Unicode") from None
    return value


def _quantity(body, minimum):
    quantity = body.get("quantity") if isinstance(body, dict) else None
    if type(quantity) is not int or quantity < minimum:
        raise RequestError(400, f"Quantity must be an integer of at least {minimum}")
    return quantity


# Hexadecimal text preserves Python integer quantities beyond SQLite's signed
# 64-bit range. All arithmetic happens while holding the SQLite write lock.
def _available(db, sku):
    row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
    if row is None:
        raise RequestError(404, "Unknown SKU")
    return int(row[0], 16)


def _set_available(db, sku, available):
    db.execute("UPDATE stock SET available = ? WHERE sku = ?", (format(available, "x"), sku))


def _initialize(db, sku, quantity):
    inserted = db.execute(
        "INSERT INTO stock (sku, available) VALUES (?, ?) ON CONFLICT(sku) DO NOTHING",
        (sku, format(quantity, "x")),
    )
    if not inserted.rowcount:
        raise RequestError(409, "SKU already initialized")
    return 201, {"available": quantity}


def _reserve(db, sku, quantity, key):
    existing = db.execute(
        "SELECT id, sku, quantity, status FROM reservations WHERE key = ?", (key,)
    ).fetchone()
    if existing is not None:
        reservation_id, original_sku, original_quantity, status = existing
        if sku != original_sku or quantity != int(original_quantity, 16):
            raise RequestError(409, "Key already used with different input")
        return 200, {"id": reservation_id, "status": status}

    available = _available(db, sku)
    if available < quantity:
        raise RequestError(409, "Insufficient stock")
    _set_available(db, sku, available - quantity)
    inserted = db.execute(
        "INSERT INTO reservations (key, sku, quantity, status) VALUES (?, ?, ?, 'held')",
        (key, sku, format(quantity, "x")),
    )
    return 201, {"id": inserted.lastrowid, "status": "held"}


def _cancel(db, reservation_id):
    row = db.execute(
        "SELECT sku, quantity, status FROM reservations WHERE id = ?", (reservation_id,)
    ).fetchone()
    if row is None:
        raise RequestError(404, "Unknown reservation")
    sku, quantity, status = row
    if status == "held":
        _set_available(db, sku, _available(db, sku) + int(quantity, 16))
        db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
    return 200, {"id": reservation_id, "status": "cancelled"}


def _connect(db_path):
    db = sqlite3.connect(db_path, timeout=30)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def _write(db_path, operation, *args):
    with closing(_connect(db_path)) as db, db:
        # Acquire the write lock before reading stock or reservation state.
        db.execute("BEGIN IMMEDIATE")
        return operation(db, *args)


def _dispatch(db_path, environ):
    method = environ["REQUEST_METHOD"]
    try:
        path = environ["PATH_INFO"].encode("latin-1").decode("utf-8")
    except UnicodeError:
        raise RequestError(400, "Invalid URL encoding") from None

    stock = re.fullmatch(r"/stock/([^/]*)", path)
    if stock and method in ("PUT", "GET"):
        sku = _nonblank(stock[1])
        if method == "GET":
            with closing(_connect(db_path)) as db:
                return 200, {"available": _available(db, sku)}
        body = _read_json(environ, required=True)
        return _write(db_path, _initialize, sku, _quantity(body, 0))

    if path == "/reservations" and method == "POST":
        body = _read_json(environ, required=True)
        quantity = _quantity(body, 1)
        sku = _nonblank(body.get("sku"))
        key = _nonblank(body.get("key"))
        return _write(db_path, _reserve, sku, quantity, key)

    cancellation = re.fullmatch(r"/reservations/([0-9]+)/cancel", path)
    if cancellation and method == "POST":
        _read_json(environ, required=False)
        digits = cancellation[1].lstrip("0")
        if len(digits) > 19 or not digits or int(digits) > 2**63 - 1:
            raise RequestError(404, "Unknown reservation")
        return _write(db_path, _cancel, int(digits))

    raise RequestError(404, "Unknown route")


def create_app(db_path):
    """Create a WSGI application backed by a SQLite database file."""
    with closing(_connect(db_path)) as db:
        db.executescript(_SCHEMA)

    def application(environ, start_response):
        try:
            status, payload = _dispatch(db_path, environ)
        except RequestError as error:
            status, payload = error.status, {"error": str(error)}
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        start_response(
            f"{status} {HTTPStatus(status).phrase}",
            [("Content-Type", "application/json"), ("Content-Length", str(len(body)))],
        )
        return [body]

    return application


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db_path", help="Path to the SQLite database file")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, create_app(args.db_path)) as server:
        server.serve_forever()
