import pytest


def test_guest_orders_by_table_code_and_tracks_only_that_order(shop):
    guest = shop.client()
    first, first_link = shop.table_order("Latte", "Espresso", client=guest)
    second, second_link = shop.table_order("Mocha")
    assert first["table_label"] == "Table 1"
    assert first["status"] == "awaiting_payment"
    assert first["total_cents"] == 475 + 300
    assert guest.get(f"/track/{first_link}").json()["id"] == first["id"]
    assert guest.get(f"/track/{second_link}").json()["id"] == second["id"]
    # An order number, an altered link, or no account gives no access.
    for path in (f"/track/{first['id']}", f"/track/{first_link[:-1]}", f"/track/{first_link}x"):
        assert guest.get(path).status_code == 404
    assert guest.get(f"/my/orders/{first['id']}").status_code == 401
    # The database holds only a hash of the link.
    assert shop.sql("SELECT COUNT(*) FROM orders WHERE tracking_hash = ?", first_link) == [(0,)]


def test_inactive_and_unknown_tables_are_rejected(shop):
    token = shop.sql("SELECT qr_token FROM cafe_tables WHERE active = 0")[0][0]
    guest = shop.client()
    for t in (token, "nope"):
        assert guest.get(f"/tables/{t}").status_code == 404
        r = guest.post("/table-orders", json={
            "table_token": t, "items": [{"menu_item_id": 1, "quantity": 1}]})
        assert r.status_code == 404
    assert shop.sql("SELECT COUNT(*) FROM orders") == [(0,)]


@pytest.mark.parametrize("items", [
    [], [{"menu_item_id": 1, "quantity": 0}], [{"menu_item_id": 1, "quantity": 1.5}],
    [{"menu_item_id": 999, "quantity": 1}],
    [{"menu_item_id": 1, "quantity": 1}, {"menu_item_id": 999, "quantity": 1}],
    [{"menu_item_id": 1, "quantity": 1, "price_cents": 1}],
])
def test_bad_orders_leave_nothing_behind(shop, items):
    ana = shop.member()
    assert ana.post("/pickup-orders", json={"items": items}).status_code == 422
    assert shop.sql("SELECT (SELECT COUNT(*) FROM orders), (SELECT COUNT(*) FROM drinks)") == [(0, 0)]


def test_member_registers_orders_pickup_and_sees_only_own_history(shop):
    ana, ben = shop.member("Ana"), shop.member("Ben")
    assert ana.get("/me").json()["role"] == "member"
    order = ana.post("/pickup-orders", json={
        "items": [{"menu_item_id": shop.item("Latte"), "quantity": 2}]}).json()
    assert (order["kind"], order["table_label"], len(order["drinks"])) == ("pickup", None, 2)
    assert [o["id"] for o in ana.get("/my/orders").json()] == [order["id"]]
    assert ana.get(f"/my/orders/{order['id']}").status_code == 200
    assert ben.get("/my/orders").json() == []
    assert ben.get(f"/my/orders/{order['id']}").status_code == 404


def test_registration_cannot_choose_a_role(shop):
    r = shop.client().post("/auth/register", json={
        "name": "Eve", "email": "eve@example.test", "password": "long-enough", "role": "manager"})
    assert r.status_code == 422
    dup = shop.client().post("/auth/register", json={
        "name": "Eve", "email": "MANAGER@tincup.test", "password": "long-enough"})
    assert dup.status_code == 409


def test_accounts_and_sessions(shop):
    c = shop.client()
    assert c.post("/pickup-orders", json={"items": [{"menu_item_id": 1, "quantity": 1}]}).status_code == 401
    bad = c.post("/auth/sign-in", json={"email": "manager@tincup.test", "password": "wrong"})
    unknown = c.post("/auth/sign-in", json={"email": "no@one.test", "password": "wrong"})
    assert (bad.status_code, bad.json()) == (unknown.status_code, unknown.json())
    ana = shop.member()
    cookie = dict(ana.cookies)
    ana.post("/auth/sign-out")
    c.cookies.update(cookie)
    assert c.get("/me").json() is None  # the old cookie is dead on the server
    assert shop.sql("SELECT COUNT(*) FROM users WHERE password_hash LIKE '%long-enough%'") == [(0,)]


def test_menu_change_does_not_alter_a_placed_order(shop):
    _, link = shop.table_order("Latte")
    shop.sql("UPDATE menu_items SET price_cents = 999, name = 'Renamed' WHERE name = 'Latte'")
    order = shop.client().get(f"/track/{link}").json()
    assert (order["total_cents"], order["drinks"][0]["name"]) == (475, "Latte")


def test_staff_accounts_cannot_use_member_routes(shop):
    for who in ("manager", "cashier", "barista"):
        c = shop.staff(who)
        assert c.get("/my/orders").status_code == 403
        assert c.post("/pickup-orders", json={
            "items": [{"menu_item_id": 1, "quantity": 1}]}).status_code == 403
    assert shop.member().get("/manager/tables").status_code == 403
