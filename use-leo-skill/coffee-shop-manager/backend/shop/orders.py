"""Order creation and the order shape shared by every screen."""
from typing import Annotated, Optional

from fastapi import HTTPException
from pydantic import Field

from .auth import Body
from .db import now


class Line(Body):
    menu_item_id: int
    quantity: int = Field(ge=1, le=20, strict=True)


Lines = Annotated[list[Line], Field(min_length=1, max_length=30)]


def create_order(db, kind: str, lines: list[Line], *, table_id: Optional[int] = None,
                 member_id: Optional[int] = None, created_by: Optional[int] = None,
                 customer_name: str = "", tracking_hash: Optional[str] = None) -> int:
    """Insert an order priced from the current menu. Call inside write()."""
    menu = {r["id"]: r for r in db.execute("SELECT * FROM menu_items WHERE active = 1")}
    drinks = []
    for line in lines:
        item = menu.get(line.menu_item_id)
        if item is None:
            raise HTTPException(422, "A drink in this order is no longer on the menu.")
        drinks += [(item["id"], item["name"], item["price_cents"])] * line.quantity
    order_id = db.execute(
        "INSERT INTO orders (kind, table_id, member_id, created_by, customer_name,"
        " tracking_hash, total_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, table_id, member_id, created_by, customer_name, tracking_hash,
         sum(d[2] for d in drinks), now())).lastrowid
    db.executemany(
        "INSERT INTO drinks (order_id, menu_item_id, name, price_cents) VALUES (?, ?, ?, ?)",
        [(order_id, *d) for d in drinks])
    return order_id


def load_orders(db, where: str, params=(), *, tail: str = "ORDER BY o.id",
                staff_names: bool = False) -> list[dict]:
    """Load orders with their drinks. `where` and `tail` are always literals in this code.

    staff_names adds who took payment, made each drink, and closed the order.
    It stays off for customers.
    """
    rows = db.execute(
        "SELECT o.*, t.label AS table_label, p.created_at AS paid_at, pc.name AS paid_to,"
        " cb.name AS closed_by_name FROM orders o"
        " LEFT JOIN cafe_tables t ON t.id = o.table_id"
        " LEFT JOIN payments p ON p.order_id = o.id"
        " LEFT JOIN users pc ON pc.id = p.cashier_id"
        " LEFT JOIN users cb ON cb.id = o.closed_by"
        f" WHERE {where} {tail}", params).fetchall()
    orders = {}
    for r in rows:
        order = {k: r[k] for k in ("id", "kind", "status", "table_label", "customer_name",
                                   "total_cents", "created_at", "paid_at", "closed_at")}
        if staff_names:
            order |= {"paid_to": r["paid_to"], "closed_by": r["closed_by_name"]}
        orders[r["id"]] = order | {"drinks": []}
    if orders:
        marks = ",".join("?" * len(orders))
        for d in db.execute(
                "SELECT d.*, c.created_at AS ready_at, b.name AS made_by FROM drinks d"
                " LEFT JOIN completions c ON c.drink_id = d.id"
                " LEFT JOIN users b ON b.id = c.barista_id"
                f" WHERE d.order_id IN ({marks}) ORDER BY d.id", list(orders)):
            drink = {k: d[k] for k in ("id", "name", "price_cents", "ready_at")}
            if staff_names:
                drink["made_by"] = d["made_by"]
            orders[d["order_id"]]["drinks"].append(drink)
    return list(orders.values())


def load_order(db, where: str, params, **kw) -> dict:
    found = load_orders(db, where, params, **kw)
    if not found:
        raise HTTPException(404, "We can't find that order.")
    return found[0]
