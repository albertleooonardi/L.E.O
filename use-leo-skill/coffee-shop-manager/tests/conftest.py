"""Run the real server as a separate process on a temporary database."""
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
PASSWORD = "tincup-demo"


class Shop:
    def __init__(self, db: Path):
        self.db_path = db
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.clients = []
        self.start()

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "shop.main:app", "--port", str(self.port),
             "--log-level", "warning"],
            cwd=BACKEND, env={**os.environ, "COFFEE_DB": str(self.db_path)})
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{self.port}/api/menu")
                return
            except httpx.TransportError:
                time.sleep(0.05)
        raise RuntimeError("server did not start")

    def kill(self):
        self.process.kill()
        self.process.wait()

    def client(self) -> httpx.Client:
        c = httpx.Client(base_url=f"http://127.0.0.1:{self.port}/api", timeout=20)
        self.clients.append(c)
        return c

    def staff(self, who: str) -> httpx.Client:
        c = self.client()
        r = c.post("/auth/sign-in", json={"email": f"{who}@tincup.test", "password": PASSWORD})
        assert r.status_code == 200, r.text
        return c

    def member(self, name="Ana") -> httpx.Client:
        c = self.client()
        r = c.post("/auth/register", json={
            "name": name, "email": f"{name.lower()}@example.test", "password": "long-enough"})
        assert r.status_code == 201, r.text
        return c

    def sql(self, query, *params):
        con = sqlite3.connect(self.db_path)
        try:
            rows = con.execute(query, params).fetchall()
            con.commit()
            return rows
        finally:
            con.close()

    def item(self, name):
        return self.sql("SELECT id FROM menu_items WHERE name = ?", name)[0][0]

    def table_order(self, *names, client=None, table="Table 1"):
        token = self.sql("SELECT qr_token FROM cafe_tables WHERE label = ?", table)[0][0]
        r = (client or self.client()).post("/table-orders", json={
            "table_token": token,
            "items": [{"menu_item_id": self.item(n), "quantity": 1} for n in names]})
        assert r.status_code == 201, r.text
        return r.json()["order"], r.json()["tracking_token"]


@pytest.fixture
def shop(tmp_path):
    s = Shop(tmp_path / "shop.db")
    yield s
    for c in s.clients:
        c.close()
    s.kill()
