"""Tests for the reservation server, all through real HTTP and a real file."""

import http.client
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server import Handler, InventoryServer

SERVER = Path(__file__).with_name("server.py")


def call(port, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        return response.status, json.loads(response.read()), response.headers
    finally:
        connection.close()


def post(port, body, content_type="application/json"):
    if not isinstance(body, (bytes, str)):
        body = json.dumps(body)
    return call(port, "POST", "/api/reservations", body, {"Content-Type": content_type})


def order(operation_id, quantity=1, sku="LAMP"):
    return {"sku": sku, "quantity": quantity, "operation_id": operation_id}


def available(port):
    status, body, _ = call(port, "GET", "/api/stock")
    assert status == 200, body
    return {item["sku"]: item["available"] for item in body["items"]}["LAMP"]


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "inventory.db"
        # Silence request logs.
        original = Handler.log_message
        Handler.log_message = lambda *args: None
        self.addCleanup(setattr, Handler, "log_message", original)
        self.port = self.start()

    def start(self, db=None):
        server = InventoryServer(("127.0.0.1", 0), db or self.db)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def saved_operations(self):
        db = sqlite3.connect(self.db)
        try:
            return db.execute("SELECT count(*) FROM operations").fetchone()[0]
        finally:
            db.close()

    def assert_untouched(self, stock=3, operations=0):
        self.assertEqual(available(self.port), stock)
        self.assertEqual(self.saved_operations(), operations)

    def test_seed_stock(self):
        status, body, _ = call(self.port, "GET", "/api/stock")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"items": [{"sku": "LAMP", "available": 3}]})

    def test_pages(self):
        for path, kind in (
            ("/", "text/html"),
            ("/style.css", "text/css"),
            ("/app.js", "text/javascript"),
            ("/sw.js", "text/javascript"),
        ):
            with self.subTest(path):
                url = f"http://127.0.0.1:{self.port}{path}"
                with urllib.request.urlopen(url, timeout=30) as response:
                    self.assertEqual(response.headers.get_content_type(), kind)
                    self.assertTrue(response.read())
        for path in ("/server.py", "/../server.py", "/inventory.db"):
            self.assertEqual(call(self.port, "GET", path)[0], 404)

    def test_success_updates_stock_and_saves_result(self):
        status, body, _ = post(self.port, order("a", 2))
        self.assertEqual(status, 200)
        self.assertEqual(body, {**order("a", 2), "remaining": 1})
        self.assert_untouched(stock=1, operations=1)

    def test_replay_returns_saved_result(self):
        first = post(self.port, order("a"))
        post(self.port, order("b", 2))  # Stock is now 0.
        again = post(self.port, order("a"))
        self.assertEqual(again[:2], first[:2])
        self.assertIsNone(first[2]["Idempotent-Replayed"])
        self.assertEqual(again[2]["Idempotent-Replayed"], "true")
        self.assert_untouched(stock=0, operations=2)

    def test_reused_id_with_different_input_conflicts(self):
        post(self.port, order("a"))
        for changed in (order("a", 2), order("a", 99), order("a", sku="OTHER")):
            with self.subTest(changed):
                status, body, _ = post(self.port, changed)
                self.assertEqual(status, 409)
                self.assertEqual(body["error"]["code"], "operation_conflict")
        self.assert_untouched(stock=2, operations=1)

    def test_insufficient_stock_is_not_saved(self):
        for quantity in (4, 10**30):  # The second does not fit in SQLite.
            status, body, _ = post(self.port, order("a", quantity))
            self.assertEqual(status, 409)
            self.assertEqual(body["error"]["code"], "insufficient_stock")
            self.assertEqual(body["error"]["available"], 3)
        self.assert_untouched()

    def test_unknown_sku(self):
        status, body, _ = post(self.port, order("a", sku="CHAIR"))
        self.assertEqual((status, body["error"]["code"]), (404, "unknown_sku"))
        self.assert_untouched()

    def test_invalid_requests_leave_stock_unchanged(self):
        bodies = [
            b"", b"{", b"\xff", b"[" * 10000, "null", "[]", {},
            {"sku": "LAMP", "quantity": 1},
            {**order("a"), "extra": 1},
            *(order("a", q) for q in (0, -1, 1.0, 1.5, "1", True, None)),
            *(order(i) for i in ("", " ", "a\n", "\ud800", "x" * 129, 1, None)),
            *(order("a", sku=s) for s in ("", "a b", 1, None, [])),
        ]
        for body in bodies:
            with self.subTest(str(body)[:60]):
                status, answer, _ = post(self.port, body)
                self.assertEqual(status, 400)
                self.assertIn("message", answer["error"])
        self.assertEqual(post(self.port, order("a"), "text/plain")[0], 415)
        self.assertEqual(post(self.port, b" " * 20000)[0], 413)
        self.assertEqual(call(self.port, "GET", "/api/reservations")[0], 405)
        self.assertEqual(call(self.port, "GET", "/nope")[0], 404)
        self.assert_untouched()

    def test_failed_save_rolls_back_stock(self):
        db = sqlite3.connect(self.db)
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON operations"
            " BEGIN SELECT RAISE(ABORT, 'disk trouble'); END"
        )
        self.assertEqual(post(self.port, order("a"))[0], 503)
        self.assert_untouched()
        db.execute("DROP TRIGGER fail")
        db.close()
        self.assertEqual(post(self.port, order("a"))[0], 200)
        self.assert_untouched(stock=2, operations=1)

    def race(self, ports, bodies):
        """Send all bodies at the same moment, spread over the ports."""
        barrier = threading.Barrier(len(bodies))

        def send(job):
            index, body = job
            barrier.wait()
            return post(ports[index % len(ports)], body)

        with ThreadPoolExecutor(len(bodies)) as pool:
            return list(pool.map(send, enumerate(bodies)))

    def test_concurrent_requests_for_the_last_unit(self):
        for attempt in range(10):
            with self.subTest(attempt):
                self.db = self.db.with_name(f"last-{attempt}.db")
                # Two servers on one file, so a lock inside one is not enough.
                ports = [self.start(), self.start()]
                self.port = ports[0]
                post(self.port, order("setup", 2))
                results = self.race(ports, [order(f"op-{i}") for i in range(16)])
                statuses = sorted(status for status, _, _ in results)
                self.assertEqual(statuses, [200] + [409] * 15)
                for status, body, _ in results:
                    if status == 409:
                        self.assertEqual(body["error"]["code"], "insufficient_stock")
                self.assert_untouched(stock=0, operations=2)

    def test_concurrent_duplicates_apply_once(self):
        for attempt in range(10):
            with self.subTest(attempt):
                self.db = self.db.with_name(f"dup-{attempt}.db")
                ports = [self.start(), self.start()]
                self.port = ports[0]
                results = self.race(ports, [order("same")] * 16)
                for status, body, _ in results:
                    self.assertEqual(status, 200)
                    self.assertEqual(body, {**order("same"), "remaining": 2})
                fresh = [r for r in results if not r[2]["Idempotent-Replayed"]]
                self.assertEqual(len(fresh), 1)
                self.assert_untouched(stock=2, operations=1)


class ReopenTest(unittest.TestCase):
    def run_server(self, db):
        process = subprocess.Popen(
            [sys.executable, str(SERVER), "--port", "0", "--db", str(db)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process, int(process.stdout.readline().rsplit(":", 1)[1])

    def test_state_survives_a_killed_process(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "inventory.db"
            process, port = self.run_server(db)
            first = post(port, order("a", 2))
            self.assertEqual(first[0], 200)
            process.kill()
            process.wait()

            _, port = self.run_server(db)
            self.assertEqual(available(port), 1)  # Not seeded again.
            self.assertEqual(post(port, order("a", 2))[:2], first[:2])
            self.assertEqual(post(port, order("a", 1))[0], 409)
            self.assertEqual(available(port), 1)
            self.assertEqual(post(port, order("b"))[0], 200)
            self.assertEqual(available(port), 0)


if __name__ == "__main__":
    unittest.main()
