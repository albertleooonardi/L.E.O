"""Manager-only views. Everything here is read-only.

Sales come from payments and drink counts come from completions, so each figure
traces back to one recorded event. Stock use comes from stock movements. Days are the server's local days.
"""
from datetime import date, timedelta
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, HTTPException, Query

from .auth import Db, Manager
from .orders import load_orders
from .stock import load_stock

router = APIRouter(prefix="/api/manager")


@router.get("/tables")
def tables(db: Db, _: Manager):
    return [dict(r) for r in db.execute(
        "SELECT id, label, qr_token FROM cafe_tables WHERE active = 1 ORDER BY id")]


@router.get("/dashboard")
def dashboard(db: Db, _: Manager,
              start: Annotated[Optional[date], Query(alias="from")] = None,
              end: Annotated[Optional[date], Query(alias="to")] = None):
    end = end or date.today()
    start = start or end - timedelta(days=6)
    if start > end:
        raise HTTPException(422, "The start date must be on or before the end date.")
    days = (start.isoformat(), end.isoformat())
    paid_in_range = "date(p.created_at, 'localtime') BETWEEN ? AND ?"

    def rows(sql, params=days):
        return [dict(r) for r in db.execute(sql, params)]

    db.execute("BEGIN")  # one snapshot, so every figure below agrees
    try:
        progress = dict.fromkeys(("awaiting_payment", "paid", "ready", "closed"), 0)
        progress |= {r["status"]: r["n"] for r in rows(
            "SELECT status, COUNT(*) AS n FROM orders GROUP BY status", ())}
        return {
            "from": days[0], "to": days[1], "progress": progress,
            "sales": rows("SELECT COUNT(*) AS orders, COALESCE(SUM(amount_cents), 0) AS cents"
                          f" FROM payments p WHERE {paid_in_range}")[0],
            "by_day": rows(
                "SELECT date(p.created_at, 'localtime') AS day, COUNT(*) AS orders,"
                f" SUM(p.amount_cents) AS cents FROM payments p WHERE {paid_in_range}"
                " GROUP BY day ORDER BY day DESC"),
            "by_item": rows(
                "SELECT d.name, COUNT(*) AS drinks, SUM(d.price_cents) AS cents FROM payments p"
                f" JOIN drinks d ON d.order_id = p.order_id WHERE {paid_in_range}"
                " GROUP BY d.menu_item_id, d.name ORDER BY cents DESC, d.name"),
            "by_cashier": rows(
                "SELECT u.name, COUNT(*) AS payments, SUM(p.amount_cents) AS cents,"
                " MAX(p.created_at) AS last_at FROM payments p JOIN users u ON u.id = p.cashier_id"
                f" WHERE {paid_in_range} GROUP BY u.id ORDER BY cents DESC, u.name"),
            "by_barista": rows(
                "SELECT u.name, COUNT(*) AS drinks, MAX(c.created_at) AS last_at"
                " FROM completions c JOIN users u ON u.id = c.barista_id"
                " WHERE date(c.created_at, 'localtime') BETWEEN ? AND ?"
                " GROUP BY u.id ORDER BY drinks DESC, u.name"),
            "by_ingredient": rows(
                "SELECT i.name, i.unit, " + ", ".join(
                    f"SUM(CASE m.kind WHEN '{k}' THEN m.change ELSE 0 END) AS {k}"
                    for k in ("received", "drink", "waste", "count")) +
                " FROM stock_movements m JOIN ingredients i ON i.id = m.ingredient_id"
                " WHERE m.kind <> 'opening' AND date(m.created_at, 'localtime') BETWEEN ? AND ?"
                " GROUP BY i.id ORDER BY i.name"),
            "stock": load_stock(db),
        }
    finally:
        db.execute("COMMIT")


@router.get("/orders")
def orders(db: Db, _: Manager,
           status: Optional[Literal["awaiting_payment", "paid", "ready", "closed"]] = None,
           limit: Annotated[int, Query(ge=1, le=1000)] = 25):
    found = load_orders(db, "(? IS NULL OR o.status = ?)", (status, status, limit + 1),
                        tail="ORDER BY o.id DESC LIMIT ?", staff_names=True)
    return {"orders": found[:limit], "more": len(found) > limit}
