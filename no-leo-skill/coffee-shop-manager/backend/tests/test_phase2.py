import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import TABLE, register


@pytest.fixture
def placed(shop, item):
    """A guest order of two lattes and an espresso, plus its tracking path."""
    r = shop().post(f"/api/tables/{TABLE}/orders", json={"lines": [item("latte", 2), item("espresso")]}).json()
    return r["order"], f"/api/track/{r['tracking_token']}"


def pay(client, order, method="cash"):
    return client.post(f"/api/cashier/orders/{order['id']}/payment", json={"method": method})


def complete(client, drink):
    return client.post(f"/api/barista/drinks/{drink['id']}/complete")


def add_staff(tmp_path, name, assignment):
    """A second person with the same password as the seeded ones."""
    db = sqlite3.connect(tmp_path / "shop.db")
    db.execute("""INSERT INTO users (name, email, password_hash, role, assignment, created_at)
                  SELECT ?, ?, password_hash, role, assignment, created_at FROM users WHERE assignment = ?""",
               (name, f"{name.lower()}@example.com", assignment))
    db.commit()


def test_lifecycle_and_manager_credit(shop, placed):
    order, track = placed
    cashier, barista, manager, guest = shop("cashier"), shop("barista"), shop("manager"), shop()
    assert barista.get("/api/barista/queue").json() == []  # Unpaid orders stay out.
    assert pay(cashier, order, "card").json()["status"] == "paid"
    [queued] = barista.get("/api/barista/queue").json()
    assert queued["id"] == order["id"]

    for i, drink in enumerate(queued["drinks"], start=1):
        assert guest.get(track).json()["status"] == "paid"
        complete(barista, drink)
        seen = guest.get(track).json()
        assert sum(d["completed_at"] is not None for d in seen["drinks"]) == i
    assert seen["status"] == "ready"
    assert "completed_by" not in seen["drinks"][0] and "paid_by" not in seen  # Staff names stay internal.
    assert barista.get("/api/barista/queue").json() == []
    assert cashier.post(f"/api/cashier/orders/{order['id']}/close").json()["status"] == "closed"
    assert guest.get(track).json()["status"] == "closed"
    assert cashier.get("/api/cashier/orders").json() == []

    report = manager.get("/api/manager/dashboard").json()
    assert (report["paid_orders"], report["sales_cents"], report["open_orders"]) == (1, 1250, {})
    assert [(d["orders"], d["sales_cents"]) for d in report["by_day"]] == [(1, 1250)]
    assert [(i["name"], i["drinks"], i["sales_cents"]) for i in report["by_item"]] == [("Latte", 2, 950), ("Espresso", 1, 300)]
    assert [(c["name"], c["payments"], c["card_cents"], c["cash_cents"]) for c in report["cashiers"]] == [("Cleo Park", 1, 1250, 0)]
    assert [(b["name"], b["drinks"]) for b in report["baristas"]] == [("Bram Oduya", 3)]
    [row] = manager.get("/api/manager/orders").json()["orders"]
    assert (row["paid_by"], row["closed_by"]) == ("Cleo Park", "Cleo Park")
    assert {d["completed_by"] for d in row["drinks"]} == {"Bram Oduya"}


def test_repeats_keep_the_first_result_and_credit(shop, placed, tmp_path):
    order, _ = placed
    add_staff(tmp_path, "Second", "cashier")
    add_staff(tmp_path, "Third", "barista")
    first = pay(shop("cashier"), order, "cash").json()
    again = pay(shop("second"), order, "card")
    assert again.status_code == 200
    assert (again.json()["paid_by"], again.json()["payment_method"], again.json()["paid_at"]) == ("Cleo Park", "cash", first["paid_at"])
    drink = order["drinks"][0]
    complete(shop("barista"), drink)
    repeat = complete(shop("third"), drink)
    assert repeat.status_code == 200 and repeat.json()["drinks"][0]["completed_by"] == "Bram Oduya"
    report = shop("manager").get("/api/manager/dashboard").json()
    assert (report["paid_orders"], report["sales_cents"]) == (1, 1250)
    assert {b["name"]: b["drinks"] for b in report["baristas"]} == {"Bram Oduya": 1, "Third": 0}


def test_split_order_credits_each_barista(shop, placed, tmp_path):
    order, _ = placed
    add_staff(tmp_path, "Third", "barista")
    pay(shop("cashier"), order)
    complete(shop("barista"), order["drinks"][0])
    third = shop("third")
    complete(third, order["drinks"][1])
    complete(third, order["drinks"][2])
    report = shop("manager").get("/api/manager/dashboard").json()
    assert {b["name"]: b["drinks"] for b in report["baristas"]} == {"Bram Oduya": 1, "Third": 2}


def test_concurrent_confirmations_record_once(shop, placed, tmp_path):
    order, _ = placed
    cashier, barista = shop("cashier"), shop("barista")
    with ThreadPoolExecutor(8) as pool:
        assert {r.status_code for r in pool.map(lambda _: pay(cashier, order), range(16))} == {200}
        # All drinks at once: whichever finishes last must move the order to ready.
        work = order["drinks"] * 5
        assert {r.status_code for r in pool.map(lambda d: complete(barista, d), work)} == {200}
    db = sqlite3.connect(tmp_path / "shop.db")
    assert db.execute("SELECT count(*) FROM payments").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM completions").fetchone()[0] == 3
    assert db.execute("SELECT status FROM orders").fetchone()[0] == "ready"


def test_steps_cannot_be_skipped(shop, placed):
    order, track = placed
    cashier, barista = shop("cashier"), shop("barista")
    close = f"/api/cashier/orders/{order['id']}/close"
    assert complete(barista, order["drinks"][0]).status_code == 409
    assert cashier.post(close).status_code == 409
    pay(cashier, order)
    complete(barista, order["drinks"][0])
    assert cashier.post(close).status_code == 409
    assert shop().get(track).json()["status"] == "paid"
    assert pay(cashier, {"id": 999}).status_code == 404
    assert complete(barista, {"id": 999}).status_code == 404


def test_every_staff_route_allows_exactly_one_role(shop, placed):
    order, track = placed
    routes = [
        ("cashier", "GET", "/api/cashier/orders", None),
        ("cashier", "POST", "/api/cashier/orders", {"lines": [{"menu_item_id": 1, "quantity": 1}]}),
        ("cashier", "POST", f"/api/cashier/orders/{order['id']}/payment", {"method": "cash"}),
        ("cashier", "POST", f"/api/cashier/orders/{order['id']}/close", None),
        ("barista", "GET", "/api/barista/queue", None),
        ("barista", "POST", f"/api/barista/drinks/{order['drinks'][0]['id']}/complete", None),
        ("barista", "GET", "/api/barista/stock", None),
        ("barista", "POST", "/api/barista/stock/movements",
         {"ingredient_id": 1, "kind": "count", "amount": 5, "request_id": "role-check"}),
        ("manager", "GET", "/api/manager/dashboard", None),
        ("manager", "GET", "/api/manager/orders", None),
        ("manager", "GET", "/api/manager/tables", None),
    ]
    member = shop()
    register(member, "Ana")
    clients = {"guest": shop(), "member": member} | {r: shop(r) for r in ("cashier", "barista", "manager")}
    for allowed, method, path, body in routes:
        for role, client in clients.items():
            if role != allowed:
                expected = 401 if role == "guest" else 403
                assert client.request(method, path, json=body).status_code == expected, (role, method, path)
    # None of those attempts changed anything.
    assert shop().get(track).json()["status"] == "awaiting_payment"
    assert [i["quantity"] for i in clients["barista"].get("/api/barista/stock").json()["ingredients"]] == [2000, 10000]
    for allowed, method, path, _ in routes:
        if method == "GET":
            assert clients[allowed].get(path).status_code == 200


def test_walk_in(shop, item):
    order = shop("cashier").post("/api/cashier/orders", json={"lines": [item("mocha")], "customer_name": " Jo "}).json()
    assert (order["kind"], order["customer_name"], order["created_by"], order["status"]) == ("walk_in", "Jo", "Cleo Park", "awaiting_payment")


def test_reports_split_by_local_day_and_period(shop, placed, item, tmp_path):
    order, _ = placed
    cashier = shop("cashier")
    pay(cashier, order)
    today = cashier.post("/api/cashier/orders", json={"lines": [item("espresso")]}).json()
    pay(cashier, today)
    db = sqlite3.connect(tmp_path / "shop.db")
    db.execute("UPDATE payments SET paid_at = '2026-01-05T12:00:00.000+00:00' WHERE order_id = ?", (order["id"],))
    db.commit()
    manager = shop("manager")
    get = lambda period: manager.get(f"/api/manager/dashboard?period={period}").json()
    assert (get("today")["sales_cents"], get("week")["sales_cents"], get("all")["sales_cents"]) == (300, 300, 1550)
    assert [d["sales_cents"] for d in get("all")["by_day"]] == [300, 1250]


def test_manager_can_page_through_all_orders(shop, item):
    cashier, manager = shop("cashier"), shop("manager")
    for _ in range(30):
        cashier.post("/api/cashier/orders", json={"lines": [item("espresso")]})
    first = manager.get("/api/manager/orders").json()
    rest = manager.get(f"/api/manager/orders?before={first['orders'][-1]['id']}").json()
    assert (first["more"], rest["more"]) == (True, False)
    assert [o["id"] for o in first["orders"] + rest["orders"]] == list(range(30, 0, -1))
