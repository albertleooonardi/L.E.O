import sqlite3

import pytest
from conftest import TABLE, register


def test_guest_orders_from_qr_and_tracks_only_that_order(shop, item):
    guest = shop()
    first = guest.post(f"/api/tables/{TABLE}/orders", json={"lines": [item("latte", 2), item("espresso")]})
    second = guest.post(f"/api/tables/{TABLE}/orders", json={"lines": [item("mocha")]})
    assert first.status_code == second.status_code == 201
    a, b = first.json(), second.json()
    assert a["order"]["status"] == "awaiting_payment"
    assert a["order"]["table_label"] == "Table 1"
    assert a["order"]["total_cents"] == 2 * 475 + 300
    assert [d["name"] for d in a["order"]["drinks"]] == ["Latte", "Latte", "Espresso"]
    # A different device with only the link sees that order and no other.
    assert shop().get(f"/api/track/{a['tracking_token']}").json()["id"] == a["order"]["id"]
    assert shop().get(f"/api/track/{b['tracking_token']}").json()["id"] == b["order"]["id"]
    # The order number is not enough.
    assert shop().get(f"/api/track/{a['order']['id']}").status_code == 404
    assert shop().get(f"/api/member/orders/{a['order']['id']}").status_code == 401


@pytest.mark.parametrize("token", ["retired-5n1c", "nope"])
def test_inactive_or_unknown_table_is_rejected(shop, item, token):
    assert shop().get(f"/api/tables/{token}").status_code == 404
    assert shop().post(f"/api/tables/{token}/orders", json={"lines": [item("latte")]}).status_code == 404


def test_tracking_token_is_not_stored(shop, item, tmp_path):
    token = shop().post(f"/api/tables/{TABLE}/orders", json={"lines": [item("latte")]}).json()["tracking_token"]
    stored = sqlite3.connect(tmp_path / "shop.db").execute("SELECT tracking_hash FROM orders").fetchone()[0]
    assert token != stored


def test_member_registers_orders_and_sees_only_own_history(shop, item):
    ana, ben = shop(), shop()
    user = register(ana, "Ana")
    assert (user["role"], user["assignment"]) == ("member", None)
    register(ben, "Ben")
    order = ana.post("/api/member/orders", json={"lines": [item("flat-white")]}).json()
    assert (order["kind"], order["table_label"], order["customer_name"]) == ("pickup", None, "Ana")
    assert [o["id"] for o in ana.get("/api/member/orders").json()] == [order["id"]]
    assert ana.get(f"/api/member/orders/{order['id']}").status_code == 200
    # Ownership boundary.
    assert ben.get("/api/member/orders").json() == []
    assert ben.get(f"/api/member/orders/{order['id']}").status_code == 404


def test_registration_cannot_choose_a_role(shop):
    r = shop().post("/api/auth/register", json={
        "name": "Eve", "email": "eve@example.com", "password": "long-enough", "role": "manager", "assignment": "cashier"})
    assert (r.json()["role"], r.json()["assignment"]) == ("member", None)


def test_registration_errors(shop):
    client = shop()
    register(client, "Ana")
    again = {"name": "Ana", "email": "ANA@example.com", "password": "long-enough"}
    assert client.post("/api/auth/register", json=again).status_code == 409
    short = client.post("/api/auth/register", json={**again, "email": "x@example.com", "password": "short"})
    assert short.status_code == 422 and "8 characters" in short.json()["detail"]


def test_pickup_needs_a_member(shop, item):
    body = {"lines": [item("latte")]}
    assert shop().post("/api/member/orders", json=body).status_code == 401
    for role in ("manager", "cashier", "barista"):
        assert shop(role).post("/api/member/orders", json=body).status_code == 403


def test_bad_orders_are_rejected(shop, item):
    guest = shop()
    url = f"/api/tables/{TABLE}/orders"
    for lines in ([], [item("latte", 0)], [item("latte", -1)], [item("latte", 15), item("mocha", 15)],
                  [{"menu_item_id": 999, "quantity": 1}]):
        assert guest.post(url, json={"lines": lines}).status_code == 422, lines


def test_price_is_fixed_at_submission(shop, item, tmp_path):
    guest = shop()
    placed = guest.post(f"/api/tables/{TABLE}/orders", json={"lines": [item("latte")]}).json()
    db = sqlite3.connect(tmp_path / "shop.db")
    db.execute("UPDATE menu_items SET price_cents = 999, name = 'Big latte' WHERE slug = 'latte'")
    db.commit()
    order = guest.get(f"/api/track/{placed['tracking_token']}").json()
    assert (order["total_cents"], order["drinks"][0]["name"], order["drinks"][0]["price_cents"]) == (475, "Latte", 475)


def test_logout_ends_the_session_on_the_server(shop):
    client = shop("manager")
    cookie = client.cookies["shop_session"]
    client.post("/api/auth/logout")
    assert shop().get("/api/auth/me", headers={"Cookie": f"shop_session={cookie}"}).json() is None
