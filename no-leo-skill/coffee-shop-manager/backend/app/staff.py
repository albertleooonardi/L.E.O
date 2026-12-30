"""Cashier and barista work. Every step is safe to repeat: the first recorded result stands."""
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import require
from .db import get_conn, now, write
from .orders import NewOrder, create_order, read_order, read_orders
from .stock import deduct_recipe

router = APIRouter(prefix="/api")
cashier = require("staff", "cashier")
barista = require("staff", "barista")


class WalkIn(NewOrder):
    customer_name: str = Field("", max_length=80)


class Payment(BaseModel):
    method: Literal["cash", "card"]


def order_status(conn: sqlite3.Connection, order_id: int) -> str:
    row = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Order not found.")
    return row["status"]


@router.get("/cashier/orders")
def open_orders(user=Depends(cashier), conn: sqlite3.Connection = Depends(get_conn)):
    return read_orders(conn, "o.status != 'closed' ORDER BY o.id", staff=True)


@router.post("/cashier/orders", status_code=201)
def walk_in(body: WalkIn, user=Depends(cashier), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        order_id = create_order(
            conn, body.lines, "walk_in", created_by=user["id"], customer_name=body.customer_name.strip())
    return read_order(conn, order_id, staff=True)


@router.post("/cashier/orders/{order_id}/payment")
def record_payment(order_id: int, body: Payment, user=Depends(cashier), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        if order_status(conn, order_id) == "awaiting_payment":
            # The amount comes from the order, never from the request.
            conn.execute(
                """INSERT INTO payments (order_id, cashier_id, method, amount_cents, paid_at)
                   SELECT id, ?, ?, total_cents, ? FROM orders WHERE id = ?""",
                (user["id"], body.method, now(), order_id))
            conn.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order_id,))
    return read_order(conn, order_id, staff=True)


@router.post("/cashier/orders/{order_id}/close")
def close_order(order_id: int, user=Depends(cashier), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        status = order_status(conn, order_id)
        if status not in ("ready", "closed"):
            raise HTTPException(409, "This order can't be closed until it is paid and every drink is ready.")
        if status == "ready":
            conn.execute("UPDATE orders SET status = 'closed', closed_at = ?, closed_by = ? WHERE id = ?",
                         (now(), user["id"], order_id))
    return read_order(conn, order_id, staff=True)


@router.get("/barista/queue")
def queue(user=Depends(barista), conn: sqlite3.Connection = Depends(get_conn)):
    return read_orders(conn, "o.status = 'paid' ORDER BY p.paid_at, o.id", staff=True)


@router.post("/barista/drinks/{drink_id}/complete")
def complete_drink(drink_id: int, user=Depends(barista), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        drink = conn.execute(
            """SELECT d.order_id, d.menu_item_id, o.status, c.id AS completion_id
               FROM order_drinks d JOIN orders o ON o.id = d.order_id
               LEFT JOIN completions c ON c.drink_id = d.id
               WHERE d.id = ?""", (drink_id,)).fetchone()
        if drink is None:
            raise HTTPException(404, "Drink not found.")
        if drink["status"] == "awaiting_payment":
            raise HTTPException(409, "This order has not been paid yet.")
        if drink["completion_id"] is None:
            # Same transaction as the completion: both are saved, or neither is.
            deduct_recipe(conn, drink_id, drink["menu_item_id"], user["id"])
            at = now()
            conn.execute("INSERT INTO completions (drink_id, barista_id, completed_at) VALUES (?,?,?)",
                         (drink_id, user["id"], at))
            conn.execute(
                """UPDATE orders SET status = 'ready', ready_at = ?
                   WHERE id = ? AND NOT EXISTS (
                       SELECT 1 FROM order_drinks d LEFT JOIN completions c ON c.drink_id = d.id
                       WHERE d.order_id = orders.id AND c.id IS NULL)""",
                (at, drink["order_id"]))
    return read_order(conn, drink["order_id"], staff=True)
