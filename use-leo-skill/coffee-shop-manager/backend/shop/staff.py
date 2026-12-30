"""Cashier and barista actions. Each one is safe to repeat."""
from fastapi import APIRouter, HTTPException

from .auth import Barista, Body, Cashier, Db
from .customer import OptionalName
from .db import now, write
from .orders import Lines, create_order, load_order, load_orders
from .stock import deduct_recipe

router = APIRouter(prefix="/api")


class WalkInOrder(Body):
    customer_name: OptionalName = ""
    items: Lines


def order_status(db, order_id: int) -> str:
    row = db.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "We can't find that order.")
    return row["status"]


@router.get("/cashier/orders")
def open_orders(db: Db, _: Cashier):
    return load_orders(db, "o.status <> 'closed'")


@router.post("/cashier/orders", status_code=201)
def create_walk_in(body: WalkInOrder, db: Db, cashier: Cashier):
    with write(db):
        order_id = create_order(db, "walk_in", body.items, created_by=cashier["id"],
                                customer_name=body.customer_name)
    return load_order(db, "o.id = ?", (order_id,))


@router.post("/cashier/orders/{order_id}/payment")
def record_payment(order_id: int, db: Db, cashier: Cashier):
    """Record the simulated payment. A repeat keeps the first payment and its cashier."""
    with write(db):
        if order_status(db, order_id) == "awaiting_payment":
            db.execute(
                "INSERT INTO payments (order_id, amount_cents, cashier_id, created_at)"
                " SELECT id, total_cents, ?, ? FROM orders WHERE id = ?",
                (cashier["id"], now(), order_id))
            db.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order_id,))
    return load_order(db, "o.id = ?", (order_id,))


@router.post("/cashier/orders/{order_id}/close")
def close_order(order_id: int, db: Db, cashier: Cashier):
    with write(db):
        status = order_status(db, order_id)
        if status not in ("ready", "closed"):
            raise HTTPException(409, "Only a ready order can be closed.")
        if status == "ready":
            db.execute("UPDATE orders SET status = 'closed', closed_at = ?, closed_by = ?"
                       " WHERE id = ?", (now(), cashier["id"], order_id))
    return load_order(db, "o.id = ?", (order_id,))


@router.get("/barista/queue")
def queue(db: Db, _: Barista):
    return load_orders(db, "o.status = 'paid'", tail="ORDER BY p.created_at, o.id")


@router.post("/barista/drinks/{drink_id}/ready")
def mark_ready(drink_id: int, db: Db, barista: Barista):
    """Complete one drink. A repeat keeps the first completion and its barista.

    The completion, its stock deductions, and the order's move to Ready share one
    transaction. A repeat skips all three, so it works even when stock has run out.
    """
    with write(db):
        drink = db.execute(
            "SELECT d.order_id, d.menu_item_id, o.status, c.id AS completion_id FROM drinks d"
            " JOIN orders o ON o.id = d.order_id"
            " LEFT JOIN completions c ON c.drink_id = d.id WHERE d.id = ?", (drink_id,)).fetchone()
        if drink is None:
            raise HTTPException(404, "We can't find that drink.")
        if drink["completion_id"] is None:
            if drink["status"] != "paid":
                raise HTTPException(409, "This order hasn't been paid yet.")
            completion_id = db.execute(
                "INSERT INTO completions (drink_id, barista_id, created_at)"
                " VALUES (?, ?, ?)", (drink_id, barista["id"], now())).lastrowid
            deduct_recipe(db, drink["menu_item_id"], completion_id, barista["id"])
            db.execute(
                "UPDATE orders SET status = 'ready' WHERE id = ? AND NOT EXISTS ("
                " SELECT 1 FROM drinks d LEFT JOIN completions c ON c.drink_id = d.id"
                " WHERE d.order_id = orders.id AND c.id IS NULL)", (drink["order_id"],))
    return load_order(db, "o.id = ?", (drink["order_id"],))
