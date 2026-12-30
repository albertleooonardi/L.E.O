"""Menu, guest table ordering and tracking, and member pickup orders."""
import secrets
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from .auth import hash_token, optional_user, require
from .db import get_conn, write
from .orders import NewOrder, create_order, read_order, read_orders

router = APIRouter(prefix="/api")
member = require("member")


@router.get("/menu")
def menu(conn: sqlite3.Connection = Depends(get_conn)):
    return [dict(row) for row in conn.execute(
        "SELECT id, slug, name, description, category, price_cents FROM menu_items WHERE active = 1 ORDER BY id")]


def active_table(conn: sqlite3.Connection, qr_token: str):
    table = conn.execute(
        "SELECT id, label FROM shop_tables WHERE qr_token = ? AND active = 1", (qr_token,)).fetchone()
    if table is None:
        raise HTTPException(404, "This table code is not in use. Ask at the counter for help.")
    return table


@router.get("/tables/{qr_token}")
def table(qr_token: str, conn: sqlite3.Connection = Depends(get_conn)):
    return {"label": active_table(conn, qr_token)["label"]}


@router.post("/tables/{qr_token}/orders", status_code=201)
def place_table_order(
    qr_token: str, body: NewOrder, user=Depends(optional_user), conn: sqlite3.Connection = Depends(get_conn)
):
    # Only the hash is stored: the full token exists in the customer's link alone.
    token = secrets.token_urlsafe(32)
    is_member = user is not None and user["role"] == "member"
    with write(conn):
        order_id = create_order(
            conn, body.lines, "table", table_id=active_table(conn, qr_token)["id"],
            member_id=user["id"] if is_member else None,
            customer_name=user["name"] if is_member else "", tracking_hash=hash_token(token))
    return {"tracking_token": token, "order": read_order(conn, order_id)}


@router.get("/track/{token}")
def track(token: str, conn: sqlite3.Connection = Depends(get_conn)):
    found = read_orders(conn, "o.tracking_hash = ?", (hash_token(token),))
    if not found:
        raise HTTPException(404, "This tracking link does not match an order.")
    return found[0]


@router.post("/member/orders", status_code=201)
def place_pickup_order(body: NewOrder, user=Depends(member), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        order_id = create_order(conn, body.lines, "pickup", member_id=user["id"], customer_name=user["name"])
    return read_order(conn, order_id)


@router.get("/member/orders")
def my_orders(user=Depends(member), conn: sqlite3.Connection = Depends(get_conn)):
    return read_orders(conn, "o.member_id = ? ORDER BY o.id DESC", (user["id"],))


@router.get("/member/orders/{order_id}")
def my_order(order_id: int, user=Depends(member), conn: sqlite3.Connection = Depends(get_conn)):
    # Another member's order looks the same as a missing one.
    found = read_orders(conn, "o.id = ? AND o.member_id = ?", (order_id, user["id"]))
    if not found:
        raise HTTPException(404, "Order not found.")
    return found[0]
