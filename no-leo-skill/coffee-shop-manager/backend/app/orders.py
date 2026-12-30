"""Creating and reading orders, shared by every role's routes."""
import sqlite3

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .db import now

MAX_DRINKS = 20


class Line(BaseModel):
    menu_item_id: int
    quantity: int = Field(ge=1, le=MAX_DRINKS)


class NewOrder(BaseModel):
    lines: list[Line] = Field(min_length=1, max_length=50)


def create_order(
    conn: sqlite3.Connection, lines: list[Line], kind: str, *,
    table_id=None, member_id=None, created_by=None, customer_name="", tracking_hash=None,
) -> int:
    """Insert an unpaid order. Call inside write()."""
    if sum(line.quantity for line in lines) > MAX_DRINKS:
        raise HTTPException(422, f"An order can have up to {MAX_DRINKS} drinks.")
    drinks = []
    for line in lines:
        item = conn.execute(
            "SELECT id, name, price_cents FROM menu_items WHERE id = ? AND active = 1", (line.menu_item_id,)
        ).fetchone()
        if item is None:
            raise HTTPException(422, "One of these drinks is no longer on the menu. Reload the menu and try again.")
        drinks += [tuple(item)] * line.quantity
    order_id = conn.execute(
        """INSERT INTO orders (kind, table_id, member_id, created_by, customer_name, tracking_hash, total_cents, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (kind, table_id, member_id, created_by, customer_name, tracking_hash, sum(d[2] for d in drinks), now()),
    ).lastrowid
    conn.executemany(
        "INSERT INTO order_drinks (order_id, menu_item_id, name, price_cents) VALUES (?,?,?,?)",
        [(order_id, *drink) for drink in drinks],
    )
    return order_id


def read_orders(conn: sqlite3.Connection, where: str, params=(), *, staff=False) -> list[dict]:
    """Orders matching a fixed SQL condition. Staff names appear only when staff=True."""
    rows = conn.execute(
        f"""SELECT o.*, t.label AS table_label, p.method, p.amount_cents, p.paid_at,
                   pu.name AS paid_by, cu.name AS closed_by_name, ou.name AS created_by_name
            FROM orders o
            LEFT JOIN shop_tables t ON t.id = o.table_id
            LEFT JOIN payments p ON p.order_id = o.id
            LEFT JOIN users pu ON pu.id = p.cashier_id
            LEFT JOIN users cu ON cu.id = o.closed_by
            LEFT JOIN users ou ON ou.id = o.created_by
            WHERE {where}""",
        params,
    ).fetchall()
    orders = []
    for row in rows:
        drinks = conn.execute(
            """SELECT d.id, d.name, d.price_cents, m.slug, c.completed_at, u.name AS completed_by
               FROM order_drinks d
               JOIN menu_items m ON m.id = d.menu_item_id
               LEFT JOIN completions c ON c.drink_id = d.id
               LEFT JOIN users u ON u.id = c.barista_id
               WHERE d.order_id = ? ORDER BY d.id""",
            (row["id"],),
        ).fetchall()
        order = {key: row[key] for key in (
            "id", "kind", "status", "table_label", "customer_name", "total_cents",
            "created_at", "paid_at", "ready_at", "closed_at")}
        order["drinks"] = [
            {key: d[key] for key in ("id", "name", "slug", "price_cents", "completed_at")}
            | ({"completed_by": d["completed_by"]} if staff else {})
            for d in drinks
        ]
        if staff:
            order |= {"created_by": row["created_by_name"], "paid_by": row["paid_by"],
                      "payment_method": row["method"], "closed_by": row["closed_by_name"]}
        orders.append(order)
    return orders


def read_order(conn: sqlite3.Connection, order_id: int, *, staff=False) -> dict:
    found = read_orders(conn, "o.id = ?", (order_id,), staff=staff)
    if not found:
        raise HTTPException(404, "Order not found.")
    return found[0]
