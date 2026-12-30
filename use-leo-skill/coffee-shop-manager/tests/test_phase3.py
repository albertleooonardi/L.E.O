import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from conftest import Shop
from test_phase2 import pay, ready

PHASE2_TABLES = ("users", "cafe_tables", "menu_items", "orders", "drinks", "payments", "completions")


def stock(shop):
    return dict(shop.sql("SELECT name, quantity FROM ingredients"))


def set_stock(shop, **quantities):
    """Set exact levels, keeping the movement history in step."""
    for name, quantity in quantities.items():
        shop.sql("INSERT INTO stock_movements (ingredient_id, kind, change, created_at)"
                 " SELECT id, 'opening', ? - quantity, '2026-01-01T00:00:00.000+00:00'"
                 " FROM ingredients WHERE name = ? AND quantity <> ?", quantity, name, quantity)
        shop.sql("UPDATE ingredients SET quantity = ? WHERE name = ?", quantity, name)


def deductions(shop):
    return shop.sql("SELECT i.name, m.change FROM stock_movements m JOIN ingredients i"
                    " ON i.id = m.ingredient_id WHERE m.kind = 'drink' ORDER BY m.id")


def counts(shop):
    return shop.sql("SELECT (SELECT COUNT(*) FROM completions),"
                    " (SELECT COUNT(*) FROM stock_movements WHERE kind = 'drink')")[0]


def assert_history_adds_up(shop):
    assert shop.sql("SELECT i.name FROM ingredients i WHERE i.quantity <>"
                    " (SELECT SUM(change) FROM stock_movements WHERE ingredient_id = i.id)") == []


def paid(shop, *names):
    order, link = shop.table_order(*names)
    assert pay(shop.staff("cashier"), order["id"]).status_code == 200
    return order, link


def move(c, shop, kind, name, amount, request_id="request-0001", **more):
    ingredient = shop.sql("SELECT id FROM ingredients WHERE name = ?", name)[0][0]
    return c.post("/barista/stock", json={"request_id": request_id, "ingredient_id": ingredient,
                                          "kind": kind, "amount": amount, **more})


def test_one_latte_uses_18_g_and_200_ml_once_even_after_a_killed_server(shop):
    order, _ = paid(shop, "Latte")
    drink = order["drinks"][0]["id"]
    barista = shop.staff("barista")
    set_stock(shop, Beans=100, Milk=1000)
    assert ready(barista, drink).json()["status"] == "ready"
    after = {"Beans": 82, "Milk": 800}
    assert stock(shop) == after
    assert ready(barista, drink).status_code == 200
    shop.kill()
    shop.start()
    assert ready(barista, drink).status_code == 200
    assert stock(shop) == after
    assert deductions(shop) == [("Beans", -18), ("Milk", -200)]
    assert counts(shop) == (1, 2)
    assert_history_adds_up(shop)


def test_concurrent_completions_across_two_servers_and_a_restart_deduct_once(shop):
    order, _ = paid(shop, "Latte")
    drink = order["drinks"][0]["id"]
    set_stock(shop, Beans=100, Milk=1000)
    other = Shop(shop.db_path)
    try:
        baristas = [shop.staff("barista"), other.staff("barista")]
        with ThreadPoolExecutor(16) as pool:
            codes = list(pool.map(lambda i: ready(baristas[i % 2], drink).status_code, range(32)))
        assert codes == [200] * 32
        shop.kill()
        shop.start()
        with ThreadPoolExecutor(16) as pool:
            codes = list(pool.map(lambda i: ready(baristas[i % 2], drink).status_code, range(32)))
        assert codes == [200] * 32
    finally:
        for c in other.clients:
            c.close()
        other.kill()
    assert stock(shop) == {"Beans": 82, "Milk": 800}
    assert counts(shop) == (1, 2)


def test_two_lattes_racing_for_the_last_ingredients(shop):
    order, link = paid(shop, "Latte", "Latte")
    barista = shop.staff("barista")
    set_stock(shop, Beans=100, Milk=399)
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda d: ready(barista, d["id"]).status_code, order["drinks"]))
    assert codes == [200, 409]
    assert stock(shop) == {"Beans": 82, "Milk": 199}
    assert counts(shop) == (1, 2)
    assert shop.client().get(f"/track/{link}").json()["status"] == "paid"


@pytest.mark.parametrize("levels", [{"Beans": 100, "Milk": 199}, {"Beans": 17, "Milk": 1000}])
def test_insufficient_ingredient_changes_nothing_until_stock_arrives(shop, levels):
    order, link = paid(shop, "Latte")
    drink = order["drinks"][0]["id"]
    barista = shop.staff("barista")
    set_stock(shop, **levels)
    r = ready(barista, drink)
    assert r.status_code == 409
    short = "Milk" if levels["Milk"] < 200 else "Beans"
    assert short.lower() in r.json()["detail"]
    assert stock(shop) == levels
    assert counts(shop) == (0, 0)
    assert barista.get("/barista/queue").json()[0]["drinks"][0]["ready_at"] is None
    assert shop.client().get(f"/track/{link}").json()["status"] == "paid"
    # The same drink can be finished once the delivery is in.
    assert move(barista, shop, "received", short, 1000).status_code == 200
    assert ready(barista, drink).json()["status"] == "ready"
    assert counts(shop) == (1, 2)


def test_exact_stock_is_enough_and_a_retry_at_zero_still_succeeds(shop):
    order, _ = paid(shop, "Latte")
    barista = shop.staff("barista")
    set_stock(shop, Beans=18, Milk=200)
    for _ in range(2):
        assert ready(barista, order["drinks"][0]["id"]).status_code == 200
    assert stock(shop) == {"Beans": 0, "Milk": 0}


@pytest.mark.parametrize("trigger", [
    "BEFORE UPDATE OF status ON orders",
    "BEFORE INSERT ON completions",
    "BEFORE INSERT ON stock_movements WHEN NEW.change = -200",  # beans written, milk fails
    "BEFORE UPDATE OF quantity ON ingredients WHEN NEW.name = 'Milk'",
])
def test_a_failed_write_rolls_back_completion_and_stock_together(shop, trigger):
    order, _ = paid(shop, "Latte")
    barista = shop.staff("barista")
    before = stock(shop)
    shop.sql(f"CREATE TRIGGER fail {trigger} BEGIN SELECT RAISE(ABORT, 'x'); END")
    assert ready(barista, order["drinks"][0]["id"]).status_code == 503
    assert (stock(shop), counts(shop)) == (before, (0, 0))
    shop.sql("DROP TRIGGER fail")
    assert ready(barista, order["drinks"][0]["id"]).json()["status"] == "ready"
    assert stock(shop) == {"Beans": before["Beans"] - 18, "Milk": before["Milk"] - 200}


def test_phase_2_history_is_preserved_and_only_new_completions_deduct(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript((Path(__file__).parent / "phase2.sql").read_text())
    con.close()
    read = lambda s: {t: s.sql(f"SELECT * FROM {t} ORDER BY id") for t in PHASE2_TABLES}
    con = sqlite3.connect(path)
    before = {t: con.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in PHASE2_TABLES}
    con.close()
    assert [len(before[t]) for t in ("orders", "payments", "completions")] == [3, 2, 3]

    shop = Shop(path)
    try:
        assert read(shop) == before
        barista, manager = shop.staff("barista"), shop.staff("manager")
        report = manager.get("/manager/dashboard", params={"from": "2026-01-01", "to": "2099-01-01"}).json()
        assert report["sales"] == {"orders": 2, "cents": 775 + 950}
        opening = stock(shop)
        made, still_open = [d[0] for d in before["drinks"] if d[1] == 2]
        assert ready(barista, made).status_code == 200  # an old completion, retried
        assert (stock(shop), counts(shop)) == (opening, (3, 0))
        assert ready(barista, still_open).json()["status"] == "ready"
        assert stock(shop) == {"Beans": opening["Beans"] - 18, "Milk": opening["Milk"] - 200}
        shop.kill()
        shop.start()  # a second start does not seed stock again
        assert stock(shop) == {"Beans": opening["Beans"] - 18, "Milk": opening["Milk"] - 200}
        after = read(shop)
        assert after["payments"] == before["payments"]
        assert after["completions"][:3] == before["completions"]
        assert after["drinks"] == before["drinks"]
        assert_history_adds_up(shop)
    finally:
        for c in shop.clients:
            c.close()
        shop.kill()


def test_a_drink_without_a_recipe_completes_without_deducting(shop):
    order, _ = paid(shop, "Espresso")
    before = stock(shop)
    assert ready(shop.staff("barista"), order["drinks"][0]["id"]).status_code == 200
    assert (stock(shop), counts(shop)) == (before, (1, 0))
    assert "Espresso" in shop.staff("manager").get("/manager/dashboard").json()["stock"]["without_recipe"]


def test_barista_receives_wastes_and_counts_and_manager_sees_low_stock(shop):
    barista, manager = shop.staff("barista"), shop.staff("manager")
    set_stock(shop, Beans=2000, Milk=1500)
    assert move(barista, shop, "received", "Milk", 500, "request-0001").status_code == 200
    # A repeated submission is recorded once. Reusing its ID for something else is refused.
    assert move(barista, shop, "received", "Milk", 500, "request-0001").status_code == 200
    assert move(barista, shop, "received", "Milk", 501, "request-0001").status_code == 409
    assert stock(shop)["Milk"] == 2000
    assert move(barista, shop, "waste", "Milk", 2001, "request-0002").status_code == 409
    assert move(barista, shop, "waste", "Milk", 1100, "request-0003", note="Left out").status_code == 200
    assert move(barista, shop, "count", "Beans", 1990, "request-0004").status_code == 200
    assert stock(shop) == {"Beans": 1990, "Milk": 900}
    assert_history_adds_up(shop)

    d = manager.get("/manager/dashboard").json()["stock"]
    assert {i["name"]: (i["quantity"], i["unit"], i["low"]) for i in d["ingredients"]} == {
        "Beans": (1990, "g", False), "Milk": (900, "ml", True)}
    latest = d["activity"][0]
    assert (latest["name"], latest["change"], latest["by"]) == ("Beans", -10, "Bo Lindqvist")
    totals = {r["name"]: r for r in manager.get("/manager/dashboard").json()["by_ingredient"]}
    assert (totals["Milk"]["received"], totals["Milk"]["waste"], totals["Beans"]["count"]) == (500, -1100, -10)


@pytest.mark.parametrize("kind,amount", [
    ("received", 0), ("waste", 0), ("waste", -5), ("received", 1.5), ("received", "5"),
    ("received", 10**9), ("count", -1), ("drink", 5)])
def test_bad_stock_entries_change_nothing(shop, kind, amount):
    before = stock(shop)
    assert move(shop.staff("barista"), shop, kind, "Milk", amount).status_code == 422
    assert stock(shop) == before


def test_only_a_barista_can_change_stock(shop):
    before = stock(shop)
    people = {w: shop.staff(w) for w in ("cashier", "manager")} | {"member": shop.member(), None: shop.client()}
    for who, c in people.items():
        expected = 403 if who else 401
        assert move(c, shop, "received", "Milk", 5).status_code == expected, who
        assert c.get("/barista/stock").status_code == expected, who
    assert stock(shop) == before
