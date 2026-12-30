"""Phase 2: one guest QR order through payment, preparation and closure, with a server crash part-way."""
import sqlite3

import cv2
from harness import BASE, EVIDENCE, PHONE, overflow, shop, sign_in

with shop() as (server, open_page, check):
    def rows(table):
        return sqlite3.connect(server.db).execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    manager, cashier, barista = open_page(), open_page(), open_page()
    sign_in(manager, "manager")
    sign_in(cashier, "cashier")
    sign_in(barista, "barista")

    # Read the printed code the way a phone camera does, from pixels.
    manager.get_by_role("link", name="Table codes").click()
    code = manager.get_by_alt_text("QR code for Table 2")
    code.wait_for()
    code.screenshot(path=EVIDENCE / "p2-table-2-qr.png")
    scanned, *_ = cv2.QRCodeDetector().detectAndDecode(cv2.imread(str(EVIDENCE / "p2-table-2-qr.png")))
    check("Table 2's QR image decodes to its table link", scanned == f"{BASE}/t/corner-4p9x")

    guest = open_page(PHONE)
    guest.goto(scanned)
    guest.get_by_role("heading", name="Table 2").wait_for()
    guest.get_by_role("button", name="Add Latte").click()
    guest.get_by_role("button", name="Add Cappuccino").click()
    guest.get_by_role("button", name="Place order").click()
    guest.get_by_role("heading", name="Pay at the counter").wait_for()
    guest.screenshot(path=EVIDENCE / "p2-1-guest-placed.png")

    barista.get_by_text("The queue is clear").wait_for()
    cashier.get_by_role("heading", name="Order 1, Table 2").wait_for()
    check("cashier sees the table order without reloading", True)
    cashier.screenshot(path=EVIDENCE / "p2-2-cashier-payment.png")

    denied = barista.request.post(f"{BASE}/api/cashier/orders/1/payment", data={"method": "cash"})
    check("barista cannot record payment (403, nothing stored)", denied.status == 403 and rows("payments") == 0)

    cashier.get_by_role("button", name="Paid card").click()
    cashier.get_by_role("region", name="Being made").get_by_text("Order 1, Table 2").wait_for()
    again = cashier.request.post(f"{BASE}/api/cashier/orders/1/payment", data={"method": "cash"})
    check("repeating payment leaves one card payment",
          again.status == 200 and again.json()["payment_method"] == "card" and rows("payments") == 1)

    barista.get_by_role("heading", name="Order 1, Table 2").wait_for()
    check("the paid order reaches the barista", True)
    denied = cashier.request.post(f"{BASE}/api/barista/drinks/1/complete")
    check("cashier cannot complete a drink (403)", denied.status == 403 and rows("completions") == 0)
    barista.get_by_role("button", name="Mark Latte ready").click()
    guest.get_by_text("1 of 2 ready so far").wait_for()
    check("guest sees one of two drinks ready", True)
    guest.screenshot(path=EVIDENCE / "p2-3-guest-progress.png")
    barista.screenshot(path=EVIDENCE / "p2-3-barista-queue.png")

    server.kill()
    guest.get_by_text("last update we received").wait_for()
    guest.wait_for_timeout(300)
    check("while the server is down the guest keeps the last status", guest.get_by_text("1 of 2 ready so far").is_visible())
    server.start()
    guest.get_by_text("last update we received").wait_for(state="hidden")
    check("after a crash and restart the order, payment and completion are intact",
          guest.get_by_text("1 of 2 ready so far").is_visible() and rows("payments") == rows("completions") == 1)

    # Staff sessions survived too: no new sign-in.
    barista.get_by_role("button", name="Mark Cappuccino ready").click()
    barista.get_by_text("is ready to hand over").wait_for()
    guest.get_by_role("heading", name="Your order is ready").wait_for()
    check("guest sees the order is ready", True)
    guest.screenshot(path=EVIDENCE / "p2-4-guest-ready.png")
    cashier.get_by_role("button", name="Close order").click()
    guest.get_by_role("heading", name="Order complete").wait_for()
    check("cashier closes the order and the guest sees it", True)

    # An unpaid walk-in must not count as a sale.
    cashier.get_by_role("link", name="New walk-in").click()
    cashier.get_by_role("button", name="Add Espresso").click()
    cashier.get_by_label("Customer name").fill("Jo")
    cashier.get_by_role("button", name="Create order").click()
    cashier.get_by_role("heading", name="Order 2, Walk-in for Jo").wait_for()

    manager.get_by_role("link", name="Dashboard").click()
    manager.get_by_text("from 1 paid order").wait_for()
    check("manager sees one sale of $9.25", manager.get_by_text("$9.25 from 1 paid order").is_visible())
    line = manager.get_by_role("region", name="Payments by cashier").locator("tbody tr").all_inner_texts()
    check("cashier credit: Cleo Park, one $9.25 card payment", [r.split() for r in line] == [["Cleo", "Park", "1", "$0.00", "$9.25", "$9.25"]])
    line = manager.get_by_role("region", name="Drinks completed by barista").locator("tbody tr").all_inner_texts()
    check("barista credit: Bram Oduya, two drinks", [r.split() for r in line] == [["Bram", "Oduya", "2"]])
    manager.get_by_text("Order 1, Table 2").click()
    trail = manager.locator("details[open]").inner_text()
    check("order activity names who did each step", all(text in trail for text in (
        "$9.25 card payment recorded by Cleo Park", "Latte made by Bram Oduya", "Cappuccino made by Bram Oduya", "Closed by Cleo Park")))
    manager.screenshot(path=EVIDENCE / "p2-5-manager.png", full_page=True)
    for page, name in ((manager, "manager"), (cashier, "cashier"), (barista, "barista")):
        page.set_viewport_size(PHONE)
        page.wait_for_timeout(200)
        page.screenshot(path=EVIDENCE / f"p2-6-{name}-phone.png")
        check(f"{name} screen fits a phone", not overflow(page))
