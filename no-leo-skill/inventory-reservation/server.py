"""Inventory reservation server: a JSON API over SQLite plus the web page that uses it."""
import argparse
import json
import sqlite3
import sys
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

SEED_STOCK = [("LAMP", 3)]
JSON_TYPE = "application/json"
MAX_BODY = 10_000
MAX_DRAIN = 1_000_000
MAX_TEXT = 200
STOCK_PATH = "/api/stock/"
RESERVATIONS_PATH = "/api/reservations"
WEB = Path(__file__).resolve().parent / "web"
# A fixed list, so no request path ever reaches the file system.
PAGE_FILES = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/sw.js": ("sw.js", "text/javascript"),
}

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
"""


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.body = {"error": code, "message": message}


class Inventory:
    """Opens one connection per call, so any thread or process can use the file."""

    def __init__(self, db_path, busy_timeout):
        self.db_path = db_path
        self.busy_timeout = busy_timeout
        with self._connect() as db:
            db.executescript(SCHEMA)
            # Only adds missing SKUs: reopening must not refill the stock.
            db.executemany("INSERT OR IGNORE INTO stock VALUES (?, ?)", SEED_STOCK)

    @contextmanager
    def _connect(self):
        # isolation_level=None: transactions start only where the code says so.
        db = sqlite3.connect(self.db_path, timeout=self.busy_timeout, isolation_level=None)
        try:
            yield db
        finally:
            db.close()  # Rolls back anything that was not committed.

    @staticmethod
    def _available(db, sku):
        row = db.execute("SELECT available FROM stock WHERE sku = ?", (sku,)).fetchone()
        if row is None:
            raise ApiError(404, "unknown_sku", "No such SKU.")
        return row[0]

    def stock(self, sku):
        with self._connect() as db:
            return {"sku": sku, "available": self._available(db, sku)}

    def reserve(self, operation_id, sku, quantity):
        with self._connect() as db:
            # Take the write lock before reading, so no other request can change
            # the stock or save this ID between the checks and the update.
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute(
                "SELECT sku, quantity, result FROM operations WHERE operation_id = ?",
                (operation_id,)).fetchone()
            if saved:
                if saved[:2] != (sku, quantity):
                    raise ApiError(409, "operation_id_conflict",
                                   "This operation ID was used with different input.")
                return json.loads(saved[2])

            available = self._available(db, sku)
            if quantity > available:
                raise ApiError(409, "insufficient_stock", "Not enough units available.")
            result = {"operation_id": operation_id, "sku": sku, "quantity": quantity,
                      "available": available - quantity}
            db.execute("UPDATE stock SET available = ? WHERE sku = ?", (result["available"], sku))
            db.execute("INSERT INTO operations VALUES (?, ?, ?, ?)",
                       (operation_id, sku, quantity, json.dumps(result)))
            db.execute("COMMIT")
            return result


def invalid(message):
    return ApiError(400, "invalid_request", message)


def is_text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT:
        return False
    try:
        value.encode("utf-8")  # Lone surrogates are valid JSON but cannot be stored.
    except UnicodeEncodeError:
        return False
    return True


def parse_reservation(body):
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise invalid("The body must be valid JSON.") from None
    if not isinstance(data, dict) or set(data) != {"operation_id", "sku", "quantity"}:
        raise invalid("Send exactly operation_id, sku and quantity.")
    for field in ("operation_id", "sku"):
        if not is_text(data[field]):
            raise invalid("%s must be text of 1 to %d characters." % (field, MAX_TEXT))
    # type() rather than isinstance(): True is an int in Python.
    if type(data["quantity"]) is not int or data["quantity"] < 1:
        raise invalid("quantity must be a whole number of at least 1.")
    return data


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # Seconds a silent client may hold a thread.

    def do_GET(self):
        self._respond(self._get)

    def do_POST(self):
        self._respond(self._post)

    def _get(self):
        path = urlsplit(self.path).path
        if path in PAGE_FILES:
            name, content_type = PAGE_FILES[path]
            return 200, (WEB / name).read_bytes(), content_type + "; charset=utf-8"
        if not path.startswith(STOCK_PATH):
            raise ApiError(404, "not_found", "No such endpoint.")
        return 200, self._json(self.server.inventory.stock(unquote(path[len(STOCK_PATH):]))), JSON_TYPE

    def _post(self):
        # Read the body before any rejection: closing a socket with unread data
        # can reset the connection and lose the response.
        body = self._read_body()
        if urlsplit(self.path).path != RESERVATIONS_PATH:
            raise ApiError(404, "not_found", "No such endpoint.")
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "json_required", "Send Content-Type: application/json.")
        return 201, self._json(self.server.inventory.reserve(**parse_reservation(body))), JSON_TYPE

    def _read_body(self):
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()):
            raise invalid("A valid Content-Length is required.")
        length = int(length)
        if length > MAX_BODY:
            self.rfile.read(min(length, MAX_DRAIN))
            raise ApiError(413, "body_too_large", "The body is limited to %d bytes." % MAX_BODY)
        return self.rfile.read(length)

    @staticmethod
    def _json(body):
        return json.dumps(body).encode()

    def _respond(self, action):
        content_type = JSON_TYPE
        try:
            status, data, content_type = action()
        except ApiError as error:
            status, data = error.status, self._json(error.body)
        except OSError:
            self.close_connection = True  # The client went away or stopped sending.
            return
        except Exception as error:
            if isinstance(error, sqlite3.OperationalError) and "locked" in str(error):
                status, data = 503, self._json(
                    {"error": "database_busy", "message": "Try again."})
            else:
                traceback.print_exc(file=sys.stderr)
                status, data = 500, self._json(
                    {"error": "internal_error", "message": "Something went wrong."})
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # The default of 5 can refuse bursts of clients.


def create_server(db_path, port=0, busy_timeout=10.0):
    inventory = Inventory(db_path, busy_timeout)
    server = Server(("127.0.0.1", port), Handler)
    server.inventory = inventory
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="inventory.db")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = create_server(args.db, args.port)
    print("Serving on http://127.0.0.1:%d" % server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
