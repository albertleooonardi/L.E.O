import contextlib
import http.client
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from server import create_server  # noqa: E402

JSON = {"Content-Type": "application/json"}


def request(port, method, path, body=None, headers=JSON):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


def reserve(port, operation_id, quantity=1, sku="LAMP"):
    payload = {"operation_id": operation_id, "sku": sku, "quantity": quantity}
    return request(port, "POST", "/api/reservations", json.dumps(payload))


def stock(port, sku="LAMP"):
    return request(port, "GET", "/api/stock/" + sku)


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db_path = os.path.join(folder.name, "inventory.db")
        self.port = self.start()

    def start(self, **options):
        server = create_server(self.db_path, **options)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()

        def stop():
            server.shutdown()
            thread.join()
            server.server_close()

        self.addCleanup(stop)
        return server.server_address[1]

    def sql(self, statement):
        db = sqlite3.connect(self.db_path)
        try:
            with db:
                return db.execute(statement).fetchall()
        finally:
            db.close()

    def assert_untouched(self, available=3, operations=0):
        self.assertEqual(self.sql("SELECT available FROM stock WHERE sku = 'LAMP'"), [(available,)])
        self.assertEqual(self.sql("SELECT count(*) FROM operations"), [(operations,)])


class StockTests(ServerTestCase):
    def test_lamp_starts_with_three_units(self):
        self.assertEqual(stock(self.port), (200, {"sku": "LAMP", "available": 3}))

    def test_unknown_sku_is_not_found(self):
        status, body = stock(self.port, "CHAIR")
        self.assertEqual((status, body["error"]), (404, "unknown_sku"))

    def test_unknown_path_is_not_found(self):
        for method in ("GET", "POST"):
            status, body = request(self.port, method, "/nope", "{}")
            self.assertEqual((status, body["error"]), (404, "not_found"))


class PageTests(ServerTestCase):
    def fetch(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(conn.close)
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()

    def test_page_files_are_served_with_their_type(self):
        for path, name, content_type in (
                ("/", "index.html", "text/html; charset=utf-8"),
                ("/style.css", "style.css", "text/css; charset=utf-8"),
                ("/app.js", "app.js", "text/javascript; charset=utf-8"),
                ("/sw.js", "sw.js", "text/javascript; charset=utf-8")):
            with self.subTest(path=path):
                status, sent_type, body = self.fetch(path)
                self.assertEqual((status, sent_type), (200, content_type))
                with open(os.path.join(ROOT, "web", name), "rb") as file:
                    self.assertEqual(body, file.read())

    def test_other_files_are_not_served(self):
        for path in ("/server.py", "/../server.py", "/web/app.js", "/inventory.db"):
            with self.subTest(path=path):
                self.assertEqual(self.fetch(path)[0], 404)


class ReservationTests(ServerTestCase):
    def test_success_updates_stock_and_saves_result(self):
        result = {"operation_id": "op-1", "sku": "LAMP", "quantity": 2, "available": 1}
        self.assertEqual(reserve(self.port, "op-1", 2), (201, result))
        self.assertEqual(stock(self.port)[1]["available"], 1)
        self.assert_untouched(available=1, operations=1)

    def test_stock_change_rolls_back_when_saving_result_fails(self):
        self.sql("CREATE TRIGGER fail BEFORE INSERT ON operations "
                 "BEGIN SELECT RAISE(ABORT, 'disk trouble'); END")
        with contextlib.redirect_stderr(io.StringIO()) as log:
            status, body = reserve(self.port, "op-1")
        self.assertEqual((status, body["error"]), (500, "internal_error"))
        self.assertIn("disk trouble", log.getvalue())
        self.assert_untouched()

    def test_insufficient_stock_changes_nothing(self):
        for quantity in (4, 10 ** 30):
            status, body = reserve(self.port, "op-1", quantity)
            self.assertEqual((status, body["error"]), (409, "insufficient_stock"))
        self.assert_untouched()

    def test_id_of_a_failed_operation_can_be_used_again(self):
        self.assertEqual(reserve(self.port, "op-1", 4)[0], 409)
        self.assertEqual(reserve(self.port, "op-1", 3)[0], 201)

    def test_unknown_sku_changes_nothing(self):
        status, body = reserve(self.port, "op-1", sku="CHAIR")
        self.assertEqual((status, body["error"]), (404, "unknown_sku"))
        self.assert_untouched()

    def test_busy_database_asks_client_to_retry(self):
        port = self.start(busy_timeout=0.05)
        db = sqlite3.connect(self.db_path, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            status, body = reserve(port, "op-1")
        finally:
            db.close()
        self.assertEqual((status, body["error"]), (503, "database_busy"))
        self.assert_untouched()


class InvalidRequestTests(ServerTestCase):
    def assert_rejected(self, body, expected=(400, "invalid_request"), headers=JSON):
        status, answer = request(self.port, "POST", "/api/reservations", body, headers)
        self.assertEqual((status, answer.get("error")), expected)
        self.assert_untouched()

    def test_invalid_fields(self):
        valid = {"operation_id": "op-1", "sku": "LAMP", "quantity": 1}
        changes = [("quantity", v) for v in (0, -1, 1.0, "1", True, None)]
        changes += [("operation_id", v) for v in ("", " ", 7, None, "x" * 201, "\ud800")]
        changes += [("sku", v) for v in ("", 7, None, "\ud800")]
        changes += [("extra", 1)]
        for field, value in changes:
            with self.subTest(field=field, value=value):
                self.assert_rejected(json.dumps({**valid, field: value}))
        for field in valid:
            with self.subTest(missing=field):
                self.assert_rejected(json.dumps({k: v for k, v in valid.items() if k != field}))

    def test_malformed_bodies(self):
        for body in ("", "{", "[]", "null", b"\xff", "[" * 9000):
            with self.subTest(body=body[:10]):
                self.assert_rejected(body)

    def test_bad_content_length(self):
        for length in ("abc", "-1"):
            with self.subTest(length=length):
                self.assert_rejected(None, headers={**JSON, "Content-Length": length})

    def test_oversized_body(self):
        self.assert_rejected("x" * 10001, (413, "body_too_large"))

    def test_other_content_type(self):
        # A web page on another origin can send text/plain without a CORS preflight.
        body = json.dumps({"operation_id": "op-1", "sku": "LAMP", "quantity": 1})
        self.assert_rejected(body, (415, "json_required"), {"Content-Type": "text/plain"})


class ReplayTests(ServerTestCase):
    def test_replay_returns_saved_result_even_after_stock_changed(self):
        first = reserve(self.port, "op-1", 1)
        self.assertEqual(first[0], 201)
        self.assertEqual(reserve(self.port, "op-2", 2)[0], 201)
        self.assertEqual(reserve(self.port, "op-1", 1), first)
        self.assert_untouched(available=0, operations=2)

    def test_same_id_with_different_input_conflicts(self):
        self.assertEqual(reserve(self.port, "op-1", 1)[0], 201)
        for changed in ({"quantity": 2}, {"sku": "CHAIR"}):
            with self.subTest(changed=changed):
                status, body = reserve(self.port, "op-1", **changed)
                self.assertEqual((status, body["error"]), (409, "operation_id_conflict"))
        self.assert_untouched(available=2, operations=1)


class ConcurrencyTests(ServerTestCase):
    CLIENTS = 24

    def race(self, operation_ids, ports):
        barrier = threading.Barrier(self.CLIENTS)

        def client(n):
            barrier.wait()
            return reserve(ports[n % len(ports)], operation_ids[n])

        with ThreadPoolExecutor(self.CLIENTS) as pool:
            return list(pool.map(client, range(self.CLIENTS)))

    def test_only_one_request_gets_the_last_unit(self):
        # Two servers share the file, so the database must do the locking.
        ports = [self.port, self.start()]
        self.assertEqual(reserve(self.port, "setup", 2)[0], 201)
        results = self.race(["op-%d" % n for n in range(self.CLIENTS)], ports)
        self.assertEqual(sorted(status for status, _ in results), [201] + [409] * (self.CLIENTS - 1))
        self.assertEqual({body["error"] for status, body in results if status == 409},
                         {"insufficient_stock"})
        self.assert_untouched(available=0, operations=2)

    def test_simultaneous_duplicates_reserve_once(self):
        results = self.race(["same"] * self.CLIENTS, [self.port, self.start()])
        self.assertEqual(results[0][0], 201)
        self.assertTrue(all(result == results[0] for result in results))
        self.assert_untouched(available=2, operations=1)


class ReopenTests(unittest.TestCase):
    def launch(self, db_path):
        process = subprocess.Popen(
            [sys.executable, "-u", os.path.join(ROOT, "server.py"), "--db", db_path, "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        match = re.search(r"http://127\.0\.0\.1:(\d+)", process.stdout.readline())
        self.assertIsNotNone(match, "server did not print its address")
        return process, int(match.group(1))

    def test_stock_and_results_survive_a_killed_server(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = os.path.join(folder, "inventory.db")
            process, port = self.launch(db_path)
            first = reserve(port, "op-1", 2)
            self.assertEqual(first[0], 201)
            process.kill()
            process.wait()

            process, port = self.launch(db_path)
            self.assertEqual(stock(port)[1]["available"], 1)
            self.assertEqual(reserve(port, "op-1", 2), first)
            self.assertEqual(reserve(port, "op-1", 1)[1]["error"], "operation_id_conflict")
            self.assertEqual(stock(port)[1]["available"], 1)
            process.kill()
            process.wait()


if __name__ == "__main__":
    unittest.main()
