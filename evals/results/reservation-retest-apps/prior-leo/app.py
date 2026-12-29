"""SQLite-backed inventory reservation WSGI application."""

import argparse
from contextlib import closing
from http import HTTPStatus
import json
import re
import sqlite3
from wsgiref.simple_server import make_server


# Decimal text preserves quantities beyond SQLite's signed 64-bit integer range.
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


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def nonblank_string(value):
    return isinstance(value, str) and bool(value.strip())


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def read_object(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if length < 0:
            raise ValueError("Negative content length")
        body = environ["wsgi.input"].read(length)
        if len(body) != length:
            raise ValueError("Incomplete request body")
        payload = json.loads(body, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise RequestError(400, "Malformed JSON") from exc
    if not isinstance(payload, dict):
        raise RequestError(400, "Expected a JSON object")
    return payload


def initialize_stock(db, sku, payload):
    quantity = payload.get("quantity")
    if type(quantity) is not int or quantity < 0:
        raise RequestError(400, "Quantity must be a nonnegative integer")
    result = db.execute(
        "INSERT INTO stock (sku, available) VALUES (?, ?) ON CONFLICT(sku) DO NOTHING",
        (sku, str(quantity)),
    )
    if result.rowcount == 0:
        raise RequestError(409, "SKU already initialized")
    return 201, {"available": quantity}


def get_available(db, sku):
    row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
    if row is None:
        raise RequestError(404, "Unknown SKU")
    return int(row["available"])


def reserve(db, payload):
    sku, quantity, key = (payload.get(field) for field in ("sku", "quantity", "key"))
    if not nonblank_string(sku) or not nonblank_string(key):
        raise RequestError(400, "SKU and key must be nonblank strings")
    try:
        sku.encode("utf-8")
        key.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise RequestError(400, "SKU and key must be valid Unicode") from exc
    if type(quantity) is not int or quantity <= 0:
        raise RequestError(400, "Quantity must be a positive integer")

    existing = db.execute("SELECT * FROM reservations WHERE key = ?", (key,)).fetchone()
    if existing is not None:
        if (existing["sku"], int(existing["quantity"])) != (sku, quantity):
            raise RequestError(409, "Key already used with different input")
        return 200, {"id": existing["id"], "status": existing["status"]}

    available = get_available(db, sku)
    if quantity > available:
        raise RequestError(409, "Insufficient stock")
    db.execute("UPDATE stock SET available = ? WHERE sku = ?", (str(available - quantity), sku))
    result = db.execute(
        "INSERT INTO reservations (sku, quantity, key, status) VALUES (?, ?, ?, 'held')",
        (sku, str(quantity), key),
    )
    if result.rowcount != 1:
        raise sqlite3.DatabaseError("Reservation insert did not write a row")
    return 201, {"id": result.lastrowid, "status": "held"}


def cancel(db, reservation_id):
    row = db.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
    if row is None:
        raise RequestError(404, "Unknown reservation")
    if row["status"] == "held":
        sku = row["sku"]
        available = get_available(db, sku) + int(row["quantity"])
        db.execute("UPDATE stock SET available = ? WHERE sku = ?", (str(available), sku))
        db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (row["id"],))
    return 200, {"id": row["id"], "status": "cancelled"}


def dispatch(db, environ):
    method = environ["REQUEST_METHOD"]
    path = environ["PATH_INFO"]
    # WSGI carries URL bytes in a Latin-1 string.
    try:
        path = path.encode("latin-1").decode("utf-8")
    except UnicodeError:
        pass

    if path.startswith("/stock/") and method in ("GET", "PUT"):
        sku = path[len("/stock/"):]
        if "/" in sku:
            raise RequestError(404, "Unknown route")
        if not nonblank_string(sku):
            raise RequestError(400, "SKU must be a nonblank string")
        if method == "PUT":
            return initialize_stock(db, sku, read_object(environ))
        return 200, {"available": get_available(db, sku)}
    if path == "/reservations" and method == "POST":
        return reserve(db, read_object(environ))
    match = re.fullmatch(r"/reservations/([0-9]+)/cancel", path)
    if match and method == "POST":
        # Binding a string lets SQLite handle IDs outside its integer range.
        return cancel(db, match[1])
    raise RequestError(404, "Unknown route")


def create_app(db_path):
    """Return a WSGI application backed by the given SQLite database file."""
    def connect():
        db = sqlite3.connect(db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    with closing(connect()) as db:
        db.executescript(SCHEMA)

    def app(environ, start_response):
        try:
            with closing(connect()) as db, db:
                # Take the write lock before checking stock or reservation state.
                if environ["REQUEST_METHOD"] in ("POST", "PUT"):
                    db.execute("BEGIN IMMEDIATE")
                status, payload = dispatch(db, environ)
        except RequestError as exc:
            status, payload = exc.status, {"error": str(exc)}
        except sqlite3.Error:
            status, payload = 500, {"error": "Database operation failed"}

        body = json.dumps(payload).encode("utf-8")
        start_response(
            f"{status} {HTTPStatus(status).phrase}",
            [("Content-Type", "application/json"), ("Content-Length", str(len(body)))],
        )
        return [body]

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="inventory.sqlite3")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with make_server(args.host, args.port, create_app(args.db)) as server:
        print(f"Serving inventory API on http://{args.host}:{args.port}", flush=True)
        server.serve_forever()
