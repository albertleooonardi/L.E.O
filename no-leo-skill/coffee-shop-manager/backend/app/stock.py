"""Ingredient stock: deductions for finished drinks, the barista's changes, and the shared stock report."""
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from .auth import require
from .db import get_conn, now, write

router = APIRouter(prefix="/api/barista/stock")
barista = require("staff", "barista")
MAX_AMOUNT = 1_000_000


def move(conn, ingredient_id: int, kind: str, change: int, user_id: int, *, drink_id=None, note="", request_id=None):
    """Change a quantity and record why. Call inside write(), after checking there is enough."""
    conn.execute("UPDATE ingredients SET quantity = quantity + ? WHERE id = ?", (change, ingredient_id))
    conn.execute(
        """INSERT INTO stock_movements (ingredient_id, kind, change, drink_id, user_id, note, request_id, at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (ingredient_id, kind, change, drink_id, user_id, note, request_id, now()))


def deduct_recipe(conn: sqlite3.Connection, drink_id: int, menu_item_id: int, user_id: int) -> None:
    """Take a drink's ingredients, or raise without taking any. Call inside the completion's write()."""
    recipe = conn.execute(
        """SELECT i.id, i.name, i.unit, i.quantity, r.amount
           FROM recipes r JOIN ingredients i ON i.id = r.ingredient_id WHERE r.menu_item_id = ? ORDER BY i.id""",
        (menu_item_id,)).fetchall()
    short = [f"{r['name']}: needs {r['amount']} {r['unit']}, {r['quantity']} {r['unit']} left"
             for r in recipe if r["quantity"] < r["amount"]]
    if short:
        raise HTTPException(409, f"Not enough stock. {'; '.join(short)}. The drink is still open.")
    for r in recipe:
        move(conn, r["id"], "used", -r["amount"], user_id, drink_id=drink_id)


def stock_report(conn: sqlite3.Connection, since: str = "") -> dict:
    """Current quantities, totals for movements from `since` onward, and the latest movements."""
    ingredients = conn.execute(
        """SELECT i.id, i.name, i.unit, i.quantity, i.low_at, i.quantity <= i.low_at AS low,
                  coalesce(-sum(s.change) FILTER (WHERE s.kind = 'used'), 0) AS used,
                  coalesce(sum(s.change) FILTER (WHERE s.kind = 'received'), 0) AS received,
                  coalesce(-sum(s.change) FILTER (WHERE s.kind = 'waste'), 0) AS wasted,
                  coalesce(sum(s.change) FILTER (WHERE s.kind = 'count'), 0) AS corrected
           FROM ingredients i LEFT JOIN stock_movements s ON s.ingredient_id = i.id AND s.at >= ?
           GROUP BY i.id ORDER BY i.id""", (since,)).fetchall()
    movements = conn.execute(
        """SELECT s.id, i.name AS ingredient, i.unit, s.kind, s.change, s.note, s.at, u.name AS person,
                  d.name AS drink, d.order_id
           FROM stock_movements s JOIN ingredients i ON i.id = s.ingredient_id
           LEFT JOIN users u ON u.id = s.user_id LEFT JOIN order_drinks d ON d.id = s.drink_id
           ORDER BY s.id DESC LIMIT 12""").fetchall()
    return {"ingredients": [dict(row) | {"low": bool(row["low"])} for row in ingredients],
            "movements": [dict(row) for row in movements]}


class Movement(BaseModel):
    ingredient_id: int
    kind: Literal["received", "waste", "count"]
    # For a count, the quantity actually on the shelf; otherwise the amount received or wasted.
    amount: int = Field(ge=0, le=MAX_AMOUNT)
    note: str = Field("", max_length=200)
    # Made by the client once per entry, so a resend is not recorded twice.
    request_id: str = Field(min_length=8, max_length=64)

    @model_validator(mode="after")
    def amount_moves_stock(self):
        if self.kind != "count" and self.amount == 0:
            raise ValueError("Enter an amount above zero.")
        return self


@router.get("")
def stock(user=Depends(barista), conn: sqlite3.Connection = Depends(get_conn)):
    return stock_report(conn)


@router.post("/movements")
def record_movement(body: Movement, user=Depends(barista), conn: sqlite3.Connection = Depends(get_conn)):
    with write(conn):
        if not conn.execute("SELECT 1 FROM stock_movements WHERE request_id = ?", (body.request_id,)).fetchone():
            row = conn.execute("SELECT * FROM ingredients WHERE id = ?", (body.ingredient_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Ingredient not found.")
            if body.kind == "waste" and body.amount > row["quantity"]:
                raise HTTPException(409, f"Only {row['quantity']} {row['unit']} of {row['name'].lower()} is recorded. "
                                         "Correct the count first if that is wrong.")
            change = {"received": body.amount, "waste": -body.amount, "count": body.amount - row["quantity"]}[body.kind]
            move(conn, body.ingredient_id, body.kind, change, user["id"],
                 note=body.note.strip(), request_id=body.request_id)
    return stock_report(conn)
