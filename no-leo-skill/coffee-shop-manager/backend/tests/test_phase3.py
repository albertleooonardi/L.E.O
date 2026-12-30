import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import TABLE
from fastapi.testclient import TestClient

from app.main import app

# Written by the Phase 2 build: order 1 closed (latte, mocha), order 2 paid with one of two lattes made.
PHASE2_DB = Path(__file__).parent / "fixtures" / "phase2.db"


@pytest.fixture
def db(tmp_path):
    return lambda sql, *params: sqlite3.connect(tmp_path / "shop.db", isolation_level=None).execute(sql, params).fetchall()


@pytest.fixture
def paid(shop, item):
    """Place and pay for an order; returns its drinks."""
    def make(*slugs):
        order = shop().post(f"/api/tables/{TABLE}/orders", json={"lines": [item(s) for s in slugs]}).json()["order"]
        shop("cashier").post(f"/api/cashier/orders/{order['id']}/payment", json={"method": "cash"})
        return order["drinks"]
    return make


def complete(client, drink):
    return client.post(f"/api/barista/drinks/{drink['id']}/complete")


def stock(db):
    """(beans, milk), after checking that the movement history explains both."""
    assert db("""SELECT i.name FROM ingredients i
                 WHERE quantity != (SELECT sum(change) FROM stock_movements WHERE ingredient_id = i.id)""") == []
    return tuple(q for q, in db("SELECT quantity FROM ingredients ORDER BY id"))


def set_stock(barista, beans, milk):
    for ingredient, amount in ((1, beans), (2, milk)):
        r = barista.post("/api/barista/stock/movements", json={
            "ingredient_id": ingredient, "kind": "count", "amount": amount, "request_id": f"set-stock-{ingredient}-{amount}"})
        assert r.status_code == 200


def test_latte_deducts_18g_and_200ml_once(shop, paid, db):
    [latte] = paid("latte")
    barista = shop("barista")
    assert stock(db) == (2000, 10000)
    for _ in range(3):
        assert complete(barista, latte).status_code == 200
        assert stock(db) == (1982, 9800)
    assert db("SELECT kind, change FROM stock_movements WHERE drink_id = ? ORDER BY ingredient_id", latte["id"]) == [
        ("used", -18), ("used", -200)]
    with TestClient(app):  # A new application start: migrations and seed run again.
        assert complete(barista, latte).status_code == 200
    assert stock(db) == (1982, 9800)
    assert db("SELECT count(*) FROM completions") == [(1,)]


def test_every_menu_drink_has_a_recipe(shop, db):
    assert db("SELECT name FROM menu_items WHERE id NOT IN (SELECT menu_item_id FROM recipes)") == []


def test_concurrent_completion_deducts_once(shop, paid, db):
    [latte] = paid("latte")
    barista = shop("barista")
    with ThreadPoolExecutor(12) as pool:
        assert {r.status_code for r in pool.map(lambda _: complete(barista, latte), range(24))} == {200}
    assert stock(db) == (1982, 9800)
    assert db("SELECT count(*) FROM completions") == [(1,)]


def test_drinks_racing_for_the_last_milk(shop, paid, db):
    drinks = paid(*["latte"] * 5)
    barista = shop("barista")
    set_stock(barista, 2000, 500)  # Enough milk for two.
    with ThreadPoolExecutor(5) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda d: complete(barista, d), drinks))
    assert codes == [200, 200, 409, 409, 409]
    assert stock(db) == (2000 - 36, 100)
    assert db("SELECT count(*) FROM completions") == [(2,)]


@pytest.mark.parametrize("beans, milk, named", [(2000, 199, "Milk"), (17, 10000, "Coffee beans"), (0, 0, "Milk")])
def test_insufficient_stock_changes_nothing(shop, paid, db, beans, milk, named):
    [latte] = paid("latte")
    barista = shop("barista")
    set_stock(barista, beans, milk)
    r = complete(barista, latte)
    assert r.status_code == 409 and named in r.json()["detail"]
    assert stock(db) == (beans, milk)
    assert db("SELECT count(*) FROM completions") == [(0,)]
    assert db("SELECT count(*) FROM stock_movements WHERE kind = 'used'") == [(0,)]
    [order] = barista.get("/api/barista/queue").json()
    assert order["status"] == "paid" and order["drinks"][0]["completed_at"] is None
    # The same drink can be finished once stock arrives; exactly enough is enough.
    set_stock(barista, 18, 200)
    assert complete(barista, latte).json()["status"] == "ready"
    assert stock(db) == (0, 0)


@pytest.mark.parametrize("table, when", [("stock_movements", "NEW.ingredient_id = 2"), ("completions", "1")])
def test_a_failure_part_way_undoes_everything(shop, paid, db, table, when):
    [latte] = paid("latte")
    client = TestClient(app, raise_server_exceptions=False)
    client.cookies = shop("barista").cookies
    db(f"CREATE TRIGGER fail BEFORE INSERT ON {table} WHEN {when} BEGIN SELECT RAISE(ABORT, 'injected'); END")
    assert complete(client, latte).status_code == 500
    assert stock(db) == (2000, 10000)
    assert db("SELECT count(*) FROM completions") == [(0,)]
    db("DROP TRIGGER fail")
    assert complete(client, latte).status_code == 200
    assert stock(db) == (1982, 9800)


def test_receive_waste_and_count(shop, db):
    barista = shop("barista")

    def send(kind, amount, request_id, ingredient_id=2):
        return barista.post("/api/barista/stock/movements", json={
            "ingredient_id": ingredient_id, "kind": kind, "amount": amount, "note": "note", "request_id": request_id})

    assert send("received", 2000, "request-1").status_code == 200
    assert send("received", 2000, "request-1").status_code == 200  # A resend is recorded once.
    assert stock(db) == (2000, 12000)
    send("waste", 500, "request-2")
    send("count", 1500, "request-3")
    assert stock(db) == (2000, 1500)
    assert send("waste", 1501, "request-4").status_code == 409
    for kind, amount in (("received", 0), ("waste", -5), ("count", -1), ("used", 5), ("received", 1.5)):
        assert send(kind, amount, "request-5").status_code == 422
    assert send("received", 5, "request-6", ingredient_id=99).status_code == 404
    assert stock(db) == (2000, 1500)

    report = shop("manager").get("/api/manager/dashboard").json()["stock"]
    beans, milk = report["ingredients"]
    assert (beans["low"], milk["low"]) == (False, True)
    assert (milk["received"], milk["wasted"], milk["corrected"], milk["used"]) == (2000, 500, -10000, 0)
    assert (report["movements"][0]["kind"], report["movements"][0]["person"]) == ("count", "Bram Oduya")


def test_phase2_database_keeps_its_history(tmp_path, monkeypatch, db):
    shutil.copy(PHASE2_DB, tmp_path / "shop.db")
    monkeypatch.setenv("COFFEE_DB", str(tmp_path / "shop.db"))
    tables = ("users", "shop_tables", "menu_items", "orders", "order_drinks", "payments", "completions")
    snapshot = lambda: {t: db(f"SELECT * FROM {t} ORDER BY id") for t in tables}
    before = snapshot()
    assert len(before["payments"]) == 2 and len(before["completions"]) == 3
    with TestClient(app) as client:
        assert snapshot() == before
        assert stock(db) == (2000, 10000)  # Earlier drinks are not deducted.
        client.post("/api/auth/login", json={"email": "barista@example.com", "password": "coffee-demo"})
        made, unmade = client.get("/api/barista/queue").json()[0]["drinks"]
        assert complete(client, made).status_code == 200  # Finished in Phase 2: still no deduction.
        assert stock(db) == (2000, 10000) and snapshot() == before
        assert complete(client, unmade).json()["status"] == "ready"  # Finished now: the new rule applies.
        assert stock(db) == (1982, 9800)
        after = snapshot()
        assert after["payments"] == before["payments"] and after["completions"][:3] == before["completions"]
        assert after["orders"][0] == before["orders"][0]
