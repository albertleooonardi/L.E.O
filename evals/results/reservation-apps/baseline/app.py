"""SQLite-backed WSGI inventory reservation API."""

import argparse
import json
import sqlite3
from http import HTTPStatus
from threading import Lock
from wsgiref.simple_server import make_server


class InvalidRequest(ValueError):
    """The request body or a supplied value is invalid."""


def read_json(environ, *, optional=False):
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if optional and length == 0:
            return
        raw = environ["wsgi.input"].read(length)
        if len(raw) != length:
            raise ValueError
        return json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise InvalidRequest from exc


def reject_constant(value):
    raise ValueError("Invalid JSON constant: " + value)


def valid_string(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def create_app(db_path):
    """Return a WSGI callable using the given SQLite database path."""
    db = sqlite3.connect(db_path, timeout=30, check_same_thread=False)
    lock = Lock()
    # Store quantities as decimal text to avoid SQLite's 64-bit integer limit.
    db.executescript("""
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
    """)

    def initialize(sku, quantity):
        cursor = db.execute(
            "INSERT INTO stock VALUES (?, ?) ON CONFLICT(sku) DO NOTHING",
            (sku, str(quantity)),
        )
        if cursor.rowcount == 0:
            return 409, {"error": "SKU already initialized"}
        return 201, {"available": quantity}

    def get_stock(sku):
        row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
        if row is None:
            return 404, {"error": "Unknown SKU"}
        return 200, {"available": int(row[0])}

    def reserve(sku, quantity, key):
        existing = db.execute(
            "SELECT id, sku, quantity, status FROM reservations WHERE key = ?", (key,)
        ).fetchone()
        if existing is not None:
            reservation_id, original_sku, original_quantity, status = existing
            if original_sku != sku or int(original_quantity) != quantity:
                return 409, {"error": "Key already used with different input"}
            return 200, {"id": reservation_id, "status": status}

        code, stock = get_stock(sku)
        if code == 404:
            return code, stock
        available = stock["available"]
        if available < quantity:
            return 409, {"error": "Insufficient stock"}

        db.execute(
            "UPDATE stock SET available = ? WHERE sku = ?",
            (str(available - quantity), sku),
        )
        cursor = db.execute(
            "INSERT INTO reservations (key, sku, quantity, status) VALUES (?, ?, ?, 'held')",
            (key, sku, str(quantity)),
        )
        return 201, {"id": cursor.lastrowid, "status": "held"}

    def cancel(reservation_id):
        # SQLite row IDs are signed 64-bit integers.
        if reservation_id > 2**63 - 1:
            return 404, {"error": "Unknown reservation"}
        row = db.execute(
            "SELECT sku, quantity, status FROM reservations WHERE id = ?", (reservation_id,)
        ).fetchone()
        if row is None:
            return 404, {"error": "Unknown reservation"}
        sku, quantity, status = row
        if status == "held":
            _, stock = get_stock(sku)
            db.execute(
                "UPDATE stock SET available = ? WHERE sku = ?",
                (str(stock["available"] + int(quantity)), sku),
            )
            db.execute(
                "UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,)
            )
        return 200, {"id": reservation_id, "status": "cancelled"}

    def write(operation, *args):
        # Acquire SQLite's writer lock before reading state, including across app instances.
        with lock, db:
            db.execute("BEGIN IMMEDIATE")
            return operation(*args)

    def dispatch(environ):
        method = environ["REQUEST_METHOD"]
        # WSGI represents path bytes as Latin-1 text.
        path = environ["PATH_INFO"].encode("latin-1").decode("utf-8")
        parts = path.split("/")
        if path.startswith("/stock/"):
            sku = path[len("/stock/"):]
            if not valid_string(sku):
                raise InvalidRequest
            if method == "GET":
                with lock:
                    return get_stock(sku)
            if method == "PUT":
                body = read_json(environ)
                quantity = body.get("quantity") if isinstance(body, dict) else None
                if type(quantity) is not int or quantity < 0:
                    raise InvalidRequest
                return write(initialize, sku, quantity)

        if path == "/reservations" and method == "POST":
            body = read_json(environ)
            if not isinstance(body, dict):
                raise InvalidRequest
            sku, quantity, key = (body.get(field) for field in ("sku", "quantity", "key"))
            if not valid_string(sku) or not valid_string(key):
                raise InvalidRequest
            if type(quantity) is not int or quantity <= 0:
                raise InvalidRequest
            return write(reserve, sku, quantity, key)

        if len(parts) == 4 and parts[1] == "reservations" and parts[3] == "cancel":
            if method == "POST":
                identifier = parts[2]
                if not identifier.isascii() or not identifier.isdecimal():
                    raise InvalidRequest
                read_json(environ, optional=True)
                digits = identifier.lstrip("0")
                reservation_id = int(digits or "0") if len(digits) <= 19 else 2**63
                return write(cancel, reservation_id)

        return 404, {"error": "Unknown endpoint"}

    def app(environ, start_response):
        try:
            code, payload = dispatch(environ)
        except (InvalidRequest, UnicodeError):
            code, payload = 400, {"error": "Invalid request"}
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        start_response(
            f"{code} {HTTPStatus(code).phrase}",
            [("Content-Type", "application/json"), ("Content-Length", str(len(body)))],
        )
        return [body]

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="inventory.sqlite3", help="SQLite database path")
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port")
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, create_app(args.db)) as server:
        print(f"Serving on http://127.0.0.1:{args.port}", flush=True)
        server.serve_forever()
