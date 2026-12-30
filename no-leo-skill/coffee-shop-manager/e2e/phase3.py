"""Phase 3 on the real app: a guest latte from order to ready, stock deduction, retries, restart and shortage."""
import sqlite3
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from harness import BASE, EVIDENCE, PHONE, overflow, shop, sign_in

with shop() as (server, open_page, check):
    def db(sql):
        return sqlite3.connect(server.db).execute(sql).fetchall()

    def stock():
        return tuple(q for q, in db("SELECT quantity FROM ingredients ORDER BY id"))

    def counts(drink):
        """(completions, deductions of beans and milk) recorded for one drink."""
        return (db(f"SELECT count(*) FROM completions WHERE drink_id = {drink}")[0][0],
                db(f"SELECT change FROM stock_movements WHERE drink_id = {drink} ORDER BY ingredient_id"))

    def together(page, drink, times=20):
        """The same completion sent many times at once over separate connections."""
        cookie = "; ".join(f"{c['name']}={c['value']}" for c in page.context.cookies())

        def send(_):
            request = urllib.request.Request(f"{BASE}/api/barista/drinks/{drink}/complete", method="POST", headers={"Cookie": cookie})
            try:
                return urllib.request.urlopen(request, timeout=20).status
            except urllib.error.HTTPError as error:
                return error.code
        with ThreadPoolExecutor(times) as pool:
            return set(pool.map(send, range(times)))

    def snap(page, name, **kwargs):
        page.screenshot(path=EVIDENCE / f"p3-{name}.png", **kwargs)

    def order(*drinks):
        guest.goto(f"{BASE}/t/window-7k2m")
        for drink in drinks:
            guest.get_by_role("button", name=f"Add {drink}", exact=True).click()
        guest.get_by_role("button", name="Place order").wait_for()
        if stock() == (2000, 10000):  # The first order only.
            snap(guest, "1-guest-menu")
        guest.get_by_role("button", name="Place order").click()
        guest.get_by_role("heading", name="Pay at the counter").wait_for()

    guest, manager, cashier, barista = open_page(PHONE), open_page(), open_page(), open_page()
    sign_in(manager, "manager")
    sign_in(cashier, "cashier")
    sign_in(barista, "barista")

    # Guest to ready, with a latte and an espresso.
    order("Latte", "Espresso")
    snap(guest, "2-guest-placed")
    cashier.get_by_role("button", name="Paid card").click()
    guest.get_by_role("heading", name="We're making your drinks").wait_for()
    snap(guest, "3-guest-paid")
    check("payment alone uses no stock", stock() == (2000, 10000))
    latte, espresso = (db(f"SELECT id FROM order_drinks WHERE name = '{n}'")[0][0] for n in ("Latte", "Espresso"))
    barista.get_by_role("button", name="Mark Latte ready").click()
    guest.get_by_text("1 of 2 ready so far").wait_for()
    snap(guest, "4-guest-one-ready")
    check("one latte takes exactly 18 g and 200 ml", stock() == (1982, 9800) and counts(latte) == (1, [(-18,), (-200,)]))

    check("20 simultaneous retries: one completion, one deduction",
          together(barista, latte) == {200} and counts(latte) == (1, [(-18,), (-200,)]) and stock() == (1982, 9800))
    server.kill()
    server.start()
    check("20 more after a server crash and restart: still one of each",
          together(barista, latte) == {200} and counts(latte) == (1, [(-18,), (-200,)]) and stock() == (1982, 9800))
    check("20 simultaneous first attempts on the espresso: one completion, one deduction",
          together(barista, espresso) == {200} and counts(espresso) == (1, [(-18,)]) and stock() == (1964, 9800))
    guest.get_by_role("heading", name="Your order is ready").wait_for()
    snap(guest, "5-guest-ready")
    cashier.get_by_role("button", name="Close order").click()
    guest.get_by_role("heading", name="Order complete").wait_for()

    # Not enough milk: 150 ml counted, 200 ml needed.
    barista.get_by_role("link", name="Stock").click()
    barista.get_by_role("button", name="Counted").click()
    barista.get_by_label("Ingredient").select_option(label="Milk")
    barista.get_by_label("Amount on the shelf (ml)").fill("150")
    barista.get_by_label("Note").fill("Fridge check")
    barista.get_by_role("button", name="Save count").click()
    barista.get_by_text("Milk: 150 ml in stock.").wait_for()
    barista.get_by_text("Low stock: Milk, 150 ml left").wait_for()
    snap(barista, "6-barista-stock")
    order("Latte")
    cashier.get_by_role("button", name="Paid cash").click()
    barista.get_by_role("link", name="Drinks to make").click()
    barista.get_by_role("button", name="Mark Latte ready").click()
    barista.get_by_text("Milk: needs 200 ml, 150 ml left").wait_for()
    second = db("SELECT max(id) FROM order_drinks")[0][0]
    snap(barista, "7-barista-shortage")
    check("shortage: drink open, beans and milk both unchanged", stock() == (1964, 150) and counts(second) == (0, []))
    guest.get_by_role("heading", name="We're making your drinks").wait_for()  # Their page refreshes every 3 seconds.
    check("shortage: guest still sees the drink as not made", guest.get_by_text("Not made yet").is_visible())

    denied = cashier.request.post(f"{BASE}/api/barista/stock/movements", data={
        "ingredient_id": 2, "kind": "received", "amount": 5000, "request_id": "cashier-try"})
    check("cashier cannot adjust stock (403, nothing changed)", denied.status == 403 and stock() == (1964, 150))
    denied = barista.request.post(f"{BASE}/api/cashier/orders/2/payment", data={"method": "cash"})
    check("barista cannot record payment (403)", denied.status == 403)

    manager.goto(f"{BASE}/manager")
    manager.get_by_text("Low stock: Milk, 150 ml left").wait_for()
    check("manager sees the low-stock item", True)
    snap(manager, "8-manager-low-stock")

    barista.get_by_role("link", name="Stock").click()
    barista.get_by_label("Ingredient").select_option(label="Milk")
    barista.get_by_label("Amount received (ml)").fill("6000")
    barista.get_by_role("button", name="Record delivery").click()
    barista.get_by_text("Milk: 6,150 ml in stock.").wait_for()
    barista.get_by_role("button", name="Wasted").click()
    barista.get_by_label("Amount wasted (ml)").fill("50")
    barista.get_by_role("button", name="Record waste").click()
    barista.get_by_text("Milk: 6,100 ml in stock.").wait_for()
    check("barista records a delivery and waste", stock() == (1964, 6100))
    barista.get_by_role("link", name="Drinks to make").click()
    barista.get_by_role("button", name="Mark Latte ready").click()
    guest.get_by_role("heading", name="Your order is ready").wait_for()
    check("the same drink can be finished after the delivery", stock() == (1946, 5900) and counts(second) == (1, [(-18,), (-200,)]))

    manager.get_by_text("from 2 paid orders").wait_for()
    inventory = manager.get_by_role("region", name="Inventory")
    inventory.get_by_text("5,900 ml now").wait_for()
    text = " ".join(inventory.inner_text().split())
    check("manager inventory matches the database", "1,946 g now Used 54 g" in text and "Used 400 ml Received 6,000 ml Wasted 50 ml" in text)
    check("low-stock warning clears", manager.get_by_text("Low stock:").count() == 0)
    check("sales and credit: $12.50, Cleo Park 2 payments, Bram Oduya 3 drinks",
          manager.get_by_text("$12.50 from 2 paid orders").is_visible()
          and "Cleo Park 2" in " ".join(manager.get_by_role("region", name="Payments by cashier").inner_text().split())
          and "Bram Oduya 3" in " ".join(manager.get_by_role("region", name="Drinks completed by barista").inner_text().split()))
    check("stock history explains every quantity", db(
        "SELECT 1 FROM ingredients i WHERE quantity != (SELECT sum(change) FROM stock_movements WHERE ingredient_id = i.id)") == [])
    snap(manager, "9-manager-dashboard", full_page=True)
    barista.get_by_role("link", name="Stock").click()
    barista.get_by_role("heading", name="Update stock").wait_for()
    for page, name in ((manager, "manager"), (barista, "stock")):
        page.set_viewport_size(PHONE)
        page.wait_for_timeout(200)
        snap(page, f"10-{name}-phone", full_page=True)
        check(f"{name} screen fits a phone", not overflow(page))
