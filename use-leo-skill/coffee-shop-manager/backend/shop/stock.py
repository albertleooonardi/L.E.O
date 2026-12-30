"""Ingredients, recipes, and every change to stock.

ingredients.quantity is the current level, and stock_movements explains it: the
changes for an ingredient always add up to its quantity. Call the functions that
write inside write(), so both change together or not at all.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field, StringConstraints

from .auth import Barista, Body, Db
from .db import now, write

router = APIRouter(prefix="/api")


class StockEntry(Body):
    # Made up by the browser for each entry, so sending the same one twice records it once.
    request_id: str = Field(min_length=8, max_length=64)
    ingredient_id: int
    kind: Literal["received", "waste", "count"]
    amount: int = Field(ge=0, le=1_000_000, strict=True)
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


def record(db, ingredient_id: int, kind: str, change: int, user_id: int, *,
           completion_id=None, request_id=None, amount=None, note="") -> None:
    db.execute(
        "INSERT INTO stock_movements (ingredient_id, kind, change, user_id, completion_id,"
        " request_id, amount, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ingredient_id, kind, change, user_id, completion_id, request_id, amount, note, now()))
    db.execute("UPDATE ingredients SET quantity = quantity + ? WHERE id = ?", (change, ingredient_id))


def deduct_recipe(db, menu_item_id: int, completion_id: int, barista_id: int) -> None:
    """Use up one drink's ingredients. Raises 409, and so rolls back, if any is short."""
    recipe = db.execute(
        "SELECT i.id, i.name, i.unit, i.quantity AS left, r.quantity AS needed"
        " FROM recipe_items r JOIN ingredients i ON i.id = r.ingredient_id"
        " WHERE r.menu_item_id = ? ORDER BY i.id", (menu_item_id,)).fetchall()
    short = [f"{r['needed']} {r['unit']} of {r['name'].lower()} ({r['left']} {r['unit']} left)"
             for r in recipe if r["left"] < r["needed"]]
    if short:
        raise HTTPException(409, f"Not enough stock. This drink needs {' and '.join(short)}."
                                 " It is still open, and no stock was used.")
    for r in recipe:
        record(db, r["id"], "drink", -r["needed"], barista_id, completion_id=completion_id)


def load_stock(db) -> dict:
    return {
        "ingredients": [dict(r) | {"low": r["quantity"] <= r["low_at"]} for r in db.execute(
            "SELECT id, name, unit, quantity, low_at FROM ingredients ORDER BY name")],
        # Deductions are left out here because each one already shows as a finished drink.
        "activity": [dict(r) for r in db.execute(
            "SELECT m.id, i.name, i.unit, m.kind, m.change, m.note, m.created_at, u.name AS by"
            " FROM stock_movements m JOIN ingredients i ON i.id = m.ingredient_id"
            " LEFT JOIN users u ON u.id = m.user_id WHERE m.kind <> 'drink'"
            " ORDER BY m.id DESC LIMIT 6")],
        "without_recipe": [r["name"] for r in db.execute(
            "SELECT name FROM menu_items WHERE active = 1 AND id NOT IN"
            " (SELECT menu_item_id FROM recipe_items) ORDER BY id")],
    }


@router.get("/barista/stock")
def stock(db: Db, _: Barista):
    return load_stock(db)


@router.post("/barista/stock")
def change_stock(body: StockEntry, db: Db, barista: Barista):
    """Receive stock, record waste, or set the level to a counted amount."""
    if body.amount == 0 and body.kind != "count":
        raise HTTPException(422, "Enter an amount above zero.")
    with write(db):
        done = db.execute("SELECT * FROM stock_movements WHERE request_id = ?", (body.request_id,)).fetchone()
        if done and any(done[k] != getattr(body, k) for k in ("ingredient_id", "kind", "amount", "note")):
            raise HTTPException(409, "That entry was already used for something else. Try again.")
        if not done:
            item = db.execute("SELECT * FROM ingredients WHERE id = ?", (body.ingredient_id,)).fetchone()
            if item is None:
                raise HTTPException(404, "We can't find that ingredient.")
            change = {"received": body.amount, "waste": -body.amount,
                      "count": body.amount - item["quantity"]}[body.kind]
            if item["quantity"] + change < 0:
                raise HTTPException(409, f"Only {item['quantity']} {item['unit']} of"
                                         f" {item['name'].lower()} is in stock. Nothing was changed.")
            record(db, item["id"], body.kind, change, barista["id"],
                   request_id=body.request_id, amount=body.amount, note=body.note)
    return load_stock(db)
