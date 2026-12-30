"""Inventory reservation server: a web page and a JSON API over SQLite."""

import argparse
import json
import re
import sqlite3
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT_DB = Path(__file__).with_name("inventory.db")
WEB = Path(__file__).with_name("web")
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
}
MAX_BODY_BYTES = 16 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9._:-]{1,128}")
RESERVATION_FIELDS = {"sku", "quantity", "operation_id"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku TEXT PRIMARY KEY,
    available INTEGER NOT NULL CHECK (available >= 0)
);
CREATE TABLE IF NOT EXISTS operations (
    operation_id TEXT PRIMARY KEY,
    sku TEXT NOT NULL REFERENCES stock (sku),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    result TEXT NOT NULL
);
INSERT OR IGNORE INTO stock (sku, available) VALUES ('LAMP', 3);
"""


class ApiError(Exception):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.body = {"error": {"code": code, "message": message, **details}}


class Inventory:
    """Stock and saved operations. Each call uses its own connection."""

    def __init__(self, path):
        self.path = str(path)
        with self._connect() as db:
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA + "COMMIT;")

    @contextmanager
    def _connect(self):
        # isolation_level=None: transactions are only the ones written out here.
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            yield db
        finally:
            db.close()  # Rolls back anything not committed.

    def stock(self):
        with self._connect() as db:
            rows = db.execute("SELECT sku, available FROM stock ORDER BY sku")
            return [{"sku": sku, "available": available} for sku, available in rows]

    def reserve(self, sku, quantity, operation_id):
        """Return (result, replayed). Raises ApiError without changing stock."""
        with self._connect() as db:
            # Take the write lock before reading, so that no other request can
            # change the stock or save this ID between the checks and the update.
            db.execute("BEGIN IMMEDIATE")

            saved = db.execute(
                "SELECT sku, quantity, result FROM operations WHERE operation_id = ?",
                (operation_id,),
            ).fetchone()
            if saved:
                if saved[:2] != (sku, quantity):
                    raise ApiError(
                        409,
                        "operation_conflict",
                        "This operation ID was already used with different input.",
                    )
                return json.loads(saved[2]), True

            row = db.execute(
                "SELECT available FROM stock WHERE sku = ?", (sku,)
            ).fetchone()
            if row is None:
                raise ApiError(404, "unknown_sku", "There is no such SKU.")
            available = row[0]
            if quantity > available:
                raise ApiError(
                    409,
                    "insufficient_stock",
                    "Not enough stock for this reservation.",
                    available=available,
                )

            result = {
                "operation_id": operation_id,
                "sku": sku,
                "quantity": quantity,
                "remaining": available - quantity,
            }
            db.execute(
                "UPDATE stock SET available = ? WHERE sku = ?",
                (result["remaining"], sku),
            )
            db.execute(
                "INSERT INTO operations (operation_id, sku, quantity, result)"
                " VALUES (?, ?, ?, ?)",
                (operation_id, sku, quantity, json.dumps(result)),
            )
            db.execute("COMMIT")
            return result, False


def parse_reservation(raw):
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ApiError(400, "invalid_json", "The body must be valid JSON.") from None
    if not isinstance(data, dict) or set(data) != RESERVATION_FIELDS:
        raise ApiError(
            400,
            "invalid_request",
            "Send an object with exactly sku, quantity and operation_id.",
        )
    for field in ("sku", "operation_id"):
        value = data[field]
        if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
            raise ApiError(
                400,
                "invalid_request",
                f"{field} must be 1 to 128 letters, digits, or . _ : - characters.",
            )
    # type() rather than isinstance(), because True is also an int.
    if type(data["quantity"]) is not int or data["quantity"] < 1:
        raise ApiError(400, "invalid_request", "quantity must be a positive integer.")
    return data


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _dispatch(self):
        path = self.path.split("?", 1)[0]
        if path in PAGES:
            allowed, action = "GET", lambda: self._get_page(*PAGES[path])
        else:
            allowed, action = {
                "/api/stock": ("GET", self._get_stock),
                "/api/reservations": ("POST", self._post_reservation),
            }.get(path, (None, None))
        try:
            if allowed is None:
                raise ApiError(404, "not_found", "There is no such endpoint.")
            if allowed != self.command:
                raise ApiError(405, "method_not_allowed", f"Use {allowed}.")
            status, body, headers = action()
        except ApiError as error:
            status, body, headers = error.status, error.body, {}
            if status == 405:
                headers["Allow"] = allowed
        except sqlite3.Error as error:
            self.log_error("Database error: %s", error)
            status, headers = 503, {}
            body = ApiError(
                503,
                "database_unavailable",
                "The database is unavailable. Retry with the same operation ID.",
            ).body
        self._send(status, body, headers)

    def _get_page(self, name, content_type):
        return 200, (WEB / name).read_bytes(), {
            "Content-Type": content_type,
            "Content-Security-Policy": "default-src 'self'; img-src data:;"
            " frame-ancestors 'none'",
        }

    def _get_stock(self):
        return 200, {"items": self.server.inventory.stock()}, {}

    def _post_reservation(self):
        # Browsers cannot send this type cross-site without a CORS preflight,
        # which this server never approves, so other sites cannot reserve stock.
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "unsupported_media_type", "Send application/json.")
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,10}", length):
            raise ApiError(411, "length_required", "Send a valid Content-Length.")
        if int(length) > MAX_BODY_BYTES:
            raise ApiError(413, "body_too_large", "The body is too large.")
        request = parse_reservation(self.rfile.read(int(length)))
        result, replayed = self.server.inventory.reserve(**request)
        return 200, result, {"Idempotent-Replayed": "true"} if replayed else {}

    def _send(self, status, body, headers):
        if isinstance(body, bytes):
            payload = body
        else:
            payload = json.dumps(body).encode()
            headers = {"Content-Type": "application/json", **headers}
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers.items():
            self.send_header(name, value)
        if status >= 400:
            # The body may be unread, so the connection cannot be reused.
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)


class InventoryServer(ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, address, db_path):
        self.inventory = Inventory(db_path)
        super().__init__(address, Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite file")
    args = parser.parse_args()
    server = InventoryServer((args.host, args.port), args.db)
    print("Listening on http://%s:%d" % server.server_address[:2], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
