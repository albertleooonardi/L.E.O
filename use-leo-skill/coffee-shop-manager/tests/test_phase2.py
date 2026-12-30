from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest


def pay(c, order_id):
    return c.post(f"/cashier/orders/{order_id}/payment")


def ready(c, drink_id):
    return c.post(f"/barista/drinks/{drink_id}/ready")


def test_guest_order_from_placement_to_closure_and_reports(shop):
    cashier, barista, manager = (shop.staff(w) for w in ("cashier", "barista", "manager"))
    order, link = shop.table_order("Latte", "Espresso")
    oid, (latte, espresso) = order["id"], [d["id"] for d in order["drinks"]]
    guest = shop.client()
    status = lambda: guest.get(f"/track/{link}").json()["status"]

    # Unpaid work is invisible to the barista and cannot be completed or closed.
    assert barista.get("/barista/queue").json() == []
    assert ready(barista, latte).status_code == 409
    assert cashier.post(f"/cashier/orders/{oid}/close").status_code == 409
    assert manager.get("/manager/dashboard").json()["sales"] == {"orders": 0, "cents": 0}

    assert pay(cashier, oid).json()["status"] == "paid"
    assert [o["id"] for o in barista.get("/barista/queue").json()] == [oid]
    ready(barista, latte)
    assert status() == "paid"
    assert cashier.post(f"/cashier/orders/{oid}/close").status_code == 409
    ready(barista, espresso)
    assert status() == "ready"
    assert barista.get("/barista/queue").json() == []
    assert cashier.post(f"/cashier/orders/{oid}/close").json()["status"] == "closed"
    assert status() == "closed"

    d = manager.get("/manager/dashboard").json()
    assert d["progress"] == {"awaiting_payment": 0, "paid": 0, "ready": 0, "closed": 1}
    assert d["sales"] == {"orders": 1, "cents": 775}
    assert [(r["day"], r["cents"]) for r in d["by_day"]] == [(datetime.now().date().isoformat(), 775)]
    assert {r["name"]: r["cents"] for r in d["by_item"]} == {"Latte": 475, "Espresso": 300}
    assert [(r["name"], r["payments"], r["cents"]) for r in d["by_cashier"]] == [("Cass Okoro", 1, 775)]
    assert [(r["name"], r["drinks"]) for r in d["by_barista"]] == [("Bo Lindqvist", 2)]
    seen = manager.get("/manager/orders").json()["orders"][0]
    assert (seen["id"], seen["paid_to"], seen["closed_by"]) == (oid, "Cass Okoro", "Cass Okoro")
    assert {x["made_by"] for x in seen["drinks"]} == {"Bo Lindqvist"}
    # Customers do not see staff names.
    assert "Okoro" not in guest.get(f"/track/{link}").text


STAFF_ROUTES = [
    ("GET", "/cashier/orders", "cashier"),
    ("POST", "/cashier/orders", "cashier"),
    ("POST", "/cashier/orders/1/payment", "cashier"),
    ("POST", "/cashier/orders/1/close", "cashier"),
    ("GET", "/barista/queue", "barista"),
    ("POST", "/barista/drinks/1/ready", "barista"),
    ("GET", "/barista/stock", "barista"),
    ("GET", "/manager/dashboard", "manager"),
    ("GET", "/manager/orders", "manager"),
    ("GET", "/manager/tables", "manager"),
]


def test_every_staff_route_rejects_every_other_role(shop):
    shop.table_order("Latte")
    people = {w: shop.staff(w) for w in ("cashier", "barista", "manager")}
    people["member"], people[None] = shop.member(), shop.client()
    body = {"items": [{"menu_item_id": 1, "quantity": 1}]}
    for method, path, owner in STAFF_ROUTES:
        for who, c in people.items():
            if who == owner:
                continue
            r = c.request(method, path, json=body if path == "/cashier/orders" and method == "POST" else None)
            assert r.status_code == (403 if who else 401), (method, path, who, r.status_code)
    assert shop.sql("SELECT (SELECT COUNT(*) FROM orders), (SELECT COUNT(*) FROM payments),"
                    " (SELECT COUNT(*) FROM completions)") == [(1, 0, 0)]


def test_repeats_and_races_keep_one_record_and_the_first_credit(shop):
    cashier, barista = shop.staff("cashier"), shop.staff("barista")
    # A second cashier and barista, to prove a repeat does not move the credit.
    shop.sql("INSERT INTO users (name, email, password_hash, role, assignment, created_at)"
             " SELECT 'Second', 'second-' || email, password_hash, role, assignment, created_at"
             " FROM users WHERE role = 'staff'")
    cashier2, barista2 = shop.staff("second-cashier"), shop.staff("second-barista")
    order, _ = shop.table_order("Latte", "Mocha")
    oid, drinks = order["id"], [d["id"] for d in order["drinks"]]

    with ThreadPoolExecutor(12) as pool:
        assert {r.status_code for r in pool.map(lambda _: pay(cashier, oid), range(12))} == {200}
    assert pay(cashier2, oid).status_code == 200
    # Both drinks finish at once, each many times over: exactly one completion each, order Ready.
    with ThreadPoolExecutor(12) as pool:
        assert {r.status_code for r in pool.map(lambda i: ready(barista, drinks[i % 2]), range(12))} == {200}
    assert ready(barista2, drinks[0]).status_code == 200
    assert cashier.post(f"/cashier/orders/{oid}/close").status_code == 200
    assert cashier2.post(f"/cashier/orders/{oid}/close").status_code == 200

    assert shop.sql("SELECT amount_cents, u.name FROM payments JOIN users u ON u.id = cashier_id") == [(1000, "Cass Okoro")]
    assert shop.sql("SELECT u.name FROM completions JOIN users u ON u.id = barista_id") == [("Bo Lindqvist",)] * 2
    assert shop.sql("SELECT o.status, u.name FROM orders o JOIN users u ON u.id = o.closed_by") == [("closed", "Cass Okoro")]


def test_failed_payment_write_rolls_back(shop):
    cashier = shop.staff("cashier")
    order, _ = shop.table_order("Latte")
    shop.sql("CREATE TRIGGER fail BEFORE UPDATE OF status ON orders BEGIN SELECT RAISE(ABORT, 'x'); END")
    assert pay(cashier, order["id"]).status_code == 503
    assert shop.sql("SELECT COUNT(*) FROM payments") == [(0,)]
    shop.sql("DROP TRIGGER fail")
    assert pay(cashier, order["id"]).json()["status"] == "paid"


def test_failed_last_completion_rolls_back(shop):
    cashier, barista = shop.staff("cashier"), shop.staff("barista")
    order, _ = shop.table_order("Latte")
    pay(cashier, order["id"])
    shop.sql("CREATE TRIGGER fail BEFORE UPDATE OF status ON orders BEGIN SELECT RAISE(ABORT, 'x'); END")
    assert ready(barista, order["drinks"][0]["id"]).status_code == 503
    assert shop.sql("SELECT COUNT(*) FROM completions") == [(0,)]


def test_state_and_sessions_survive_a_killed_server(shop):
    cashier, barista, manager = (shop.staff(w) for w in ("cashier", "barista", "manager"))
    order, link = shop.table_order("Latte", "Espresso")
    drinks = [d["id"] for d in order["drinks"]]
    pay(cashier, order["id"])
    ready(barista, drinks[0])
    paths = [(manager, "/manager/dashboard"), (manager, "/manager/orders"),
             (barista, "/barista/queue"), (shop.client(), f"/track/{link}")]
    before = [c.get(p).json() for c, p in paths]
    shop.kill()
    shop.start()
    assert [c.get(p).json() for c, p in paths] == before
    assert shop.sql("SELECT COUNT(*) FROM users") == [(3,)]  # seeding did not run twice
    # Retrying across the restart still leaves one of each, and the order can finish.
    pay(cashier, order["id"])
    ready(barista, drinks[0])
    assert ready(barista, drinks[1]).json()["status"] == "ready"
    assert shop.sql("SELECT (SELECT COUNT(*) FROM payments), (SELECT COUNT(*) FROM completions)") == [(1, 2)]


def test_walk_in_order_and_pickup_reach_the_cashier(shop):
    cashier, ana = shop.staff("cashier"), shop.member()
    lines = {"items": [{"menu_item_id": shop.item("Mocha"), "quantity": 1}]}
    walk_in = cashier.post("/cashier/orders", json={**lines, "customer_name": "Lee"})
    assert (walk_in.status_code, walk_in.json()["kind"]) == (201, "walk_in")
    ana.post("/pickup-orders", json=lines)
    shop.table_order("Latte")
    assert [o["kind"] for o in cashier.get("/cashier/orders").json()] == ["walk_in", "pickup", "table"]


def test_sales_keep_their_day_and_price(shop):
    cashier, manager = shop.staff("cashier"), shop.staff("manager")
    order, _ = shop.table_order("Latte")
    pay(cashier, order["id"])
    shop.sql("UPDATE payments SET created_at = '2026-01-15T12:00:00.000+00:00'")
    shop.sql("UPDATE menu_items SET price_cents = 999")
    old = manager.get("/manager/dashboard", params={"from": "2026-01-14", "to": "2026-01-16"}).json()
    assert (old["sales"], old["by_item"][0]["cents"]) == ({"orders": 1, "cents": 475}, 475)
    assert manager.get("/manager/dashboard").json()["sales"]["orders"] == 0
    assert manager.get("/manager/dashboard", params={"from": "2026-01-16", "to": "2026-01-14"}).status_code == 422


@pytest.mark.parametrize("path", ["/cashier/orders/99/payment", "/cashier/orders/99/close"])
def test_missing_records(shop, path):
    assert shop.staff("cashier").post(path).status_code == 404
