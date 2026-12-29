"""SQLite-backed inventory reservation WSGI application."""

import argparse
from contextlib import closing
import json
import re
import sqlite3
from http import HTTPStatus
from wsgiref.simple_server import make_server


# Store quantities as decimal text to avoid SQLite's signed 64-bit integer limit.
SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku TEXT PRIMARY KEY NOT NULL,
    available TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    request_key TEXT UNIQUE NOT NULL,
    sku TEXT NOT NULL REFERENCES stock(sku),
    quantity TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('held', 'cancelled'))
);
"""


class BadRequest(ValueError):
    pass


def reject_constant(value):
    raise BadRequest(f"Invalid JSON constant: {value}")


def read_object(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if length <= 0:
            raise BadRequest
        raw = environ["wsgi.input"].read(length)
        if len(raw) != length:
            raise BadRequest
        body = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (ValueError, OverflowError, RecursionError) as exc:
        raise BadRequest from exc
    if not isinstance(body, dict):
        raise BadRequest
    return body


def nonblank(value):
    if not isinstance(value, str) or not value.strip():
        raise BadRequest
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise BadRequest from exc
    return value


def quantity(body, minimum):
    value = body.get("quantity")
    if type(value) is not int or value < minimum:
        raise BadRequest
    return value


def error(status, message):
    return status, {"error": message}


def stock_request(db, method, sku, environ):
    if method == "GET":
        row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
        if row is None:
            return error(404, "Unknown SKU")
        return 200, {"available": int(row[0])}

    initial = quantity(read_object(environ), 0)
    with db:
        cursor = db.execute(
            "INSERT INTO stock (sku, available) VALUES (?, ?) ON CONFLICT(sku) DO NOTHING",
            (sku, str(initial)),
        )
        if cursor.rowcount == 0:
            return error(409, "SKU already initialized")
    return 201, {"available": initial}


def reserve(db, environ):
    body = read_object(environ)
    sku = nonblank(body.get("sku"))
    key = nonblank(body.get("key"))
    units = quantity(body, 1)

    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT id, sku, quantity, status FROM reservations WHERE request_key = ?",
            (key,),
        ).fetchone()
        if existing is not None:
            reservation_id, original_sku, original_quantity, status = existing
            if sku != original_sku or units != int(original_quantity):
                return error(409, "Key already used with different input")
            return 200, {"id": reservation_id, "status": status}

        row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
        if row is None:
            return error(404, "Unknown SKU")
        available = int(row[0])
        if units > available:
            return error(409, "Insufficient stock")

        db.execute("UPDATE stock SET available = ? WHERE sku = ?", (str(available - units), sku))
        cursor = db.execute(
            "INSERT INTO reservations (request_key, sku, quantity, status) VALUES (?, ?, ?, 'held')",
            (key, sku, str(units)),
        )
        if cursor.rowcount != 1:
            raise sqlite3.DatabaseError("Reservation insert did not write a row")
        reservation_id = cursor.lastrowid
    return 201, {"id": reservation_id, "status": "held"}


def cancel(db, reservation_id):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """
            SELECT reservations.sku, quantity, status, available
            FROM reservations JOIN stock ON stock.sku = reservations.sku
            WHERE reservations.id = ?
            """,
            (reservation_id,),
        ).fetchone()
        if row is None:
            return error(404, "Unknown reservation")

        sku, units, status, available = row
        if status == "held":
            db.execute(
                "UPDATE stock SET available = ? WHERE sku = ?",
                (str(int(available) + int(units)), sku),
            )
            db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
    return 200, {"id": reservation_id, "status": "cancelled"}


def dispatch(db, environ):
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO", "")
    stock = re.fullmatch(r"/stock/([^/]*)", path)
    cancellation = re.fullmatch(r"/reservations/([0-9]+)/cancel", path)
    if stock and method in {"GET", "PUT"}:
        # WSGI exposes URL bytes through ISO-8859-1 code points.
        try:
            sku = stock[1].encode("latin-1").decode("utf-8")
        except UnicodeError as exc:
            raise BadRequest from exc
        return stock_request(db, method, nonblank(sku), environ)
    if path == "/reservations" and method == "POST":
        return reserve(db, environ)
    if cancellation and method == "POST":
        digits = cancellation[1].lstrip("0") or "0"
        if len(digits) > 19 or int(digits) > 2**63 - 1:
            return error(404, "Unknown reservation")
        return cancel(db, int(digits))
    return error(404, "Unknown endpoint")


def create_app(db_path):
    """Initialize a SQLite database file and return its WSGI application."""
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript(SCHEMA)

    def application(environ, start_response):
        try:
            with closing(sqlite3.connect(db_path, timeout=10)) as db:
                db.execute("PRAGMA foreign_keys = ON")
                status, body = dispatch(db, environ)
        except BadRequest:
            status, body = error(400, "Invalid request")
        except sqlite3.Error:
            status, body = error(500, "Database operation failed")

        payload = json.dumps(body).encode("utf-8")
        start_response(
            f"{status} {HTTPStatus(status).phrase}",
            [("Content-Type", "application/json"), ("Content-Length", str(len(payload)))],
        )
        return [payload]

    return application


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="inventory.sqlite3", help="SQLite database file")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with make_server(args.host, args.port, create_app(args.db)) as server:
        print(f"Serving inventory API on http://{args.host}:{args.port}", flush=True)
        server.serve_forever()
