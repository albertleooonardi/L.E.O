"""Menu, table QR ordering, private tracking, and member pickup orders."""
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import StringConstraints

from . import security
from .auth import Body, Db, MaybeUser, Member
from .db import write
from .orders import Lines, create_order, load_order, load_orders

router = APIRouter(prefix="/api")
OptionalName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class TableOrder(Body):
    table_token: str
    customer_name: OptionalName = ""
    items: Lines


class PickupOrder(Body):
    items: Lines


def active_table(db, token: str):
    table = db.execute("SELECT * FROM cafe_tables WHERE qr_token = ? AND active = 1",
                       (token,)).fetchone()
    if table is None:
        raise HTTPException(404, "This table code isn't in use. Ask at the counter for help.")
    return table


@router.get("/menu")
def menu(db: Db):
    return [dict(r) for r in db.execute(
        "SELECT id, name, description, category, price_cents FROM menu_items"
        " WHERE active = 1 ORDER BY id")]


@router.get("/tables/{token}")
def table(token: str, db: Db):
    return {"label": active_table(db, token)["label"]}


@router.post("/table-orders", status_code=201)
def place_table_order(body: TableOrder, db: Db, user: MaybeUser):
    member = user if user and user["role"] == "member" else None
    token = security.new_token()
    with write(db):
        order_id = create_order(
            db, "table", body.items, table_id=active_table(db, body.table_token)["id"],
            member_id=member["id"] if member else None,
            customer_name=body.customer_name or (member["name"] if member else ""),
            tracking_hash=security.token_hash(token))
    # The token is returned once and never stored in plain form.
    return {"tracking_token": token, "order": load_order(db, "o.id = ?", (order_id,))}


@router.get("/track/{token}")
def track(token: str, db: Db):
    return load_order(db, "o.tracking_hash = ?", (security.token_hash(token),))


@router.post("/pickup-orders", status_code=201)
def place_pickup_order(body: PickupOrder, db: Db, member: Member):
    with write(db):
        order_id = create_order(db, "pickup", body.items, member_id=member["id"],
                                customer_name=member["name"])
    return load_order(db, "o.id = ?", (order_id,))


@router.get("/my/orders")
def my_orders(db: Db, member: Member):
    return load_orders(db, "o.member_id = ?", (member["id"],), tail="ORDER BY o.id DESC")


@router.get("/my/orders/{order_id}")
def my_order(order_id: int, db: Db, member: Member):
    return load_order(db, "o.id = ? AND o.member_id = ?", (order_id, member["id"]))
