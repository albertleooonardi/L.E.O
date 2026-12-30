"""Read-only reporting. Sales come from payments and drink counts from completions."""
import sqlite3
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query

from .auth import require
from .db import get_conn
from .orders import read_orders
from .stock import stock_report

router = APIRouter(prefix="/api/manager")
manager = require("manager")
PAGE = 25


def range_start(period: str) -> str:
    """Start of the period as a stored UTC timestamp. Days follow the server's local time zone."""
    if period == "all":
        return ""
    day = datetime.now().date() - timedelta(days=6 if period == "week" else 0)
    return datetime.combine(day, time()).astimezone(timezone.utc).isoformat(timespec="milliseconds")


@router.get("/dashboard")
def dashboard(period: Literal["today", "week", "all"] = "today", user=Depends(manager),
              conn: sqlite3.Connection = Depends(get_conn)):
    since = (range_start(period),)
    conn.execute("BEGIN")  # One snapshot, so every figure below agrees.
    try:
        payments = conn.execute("SELECT amount_cents, paid_at FROM payments WHERE paid_at >= ?", since).fetchall()
        days = defaultdict(lambda: {"orders": 0, "sales_cents": 0})
        for payment in payments:
            day = days[datetime.fromisoformat(payment["paid_at"]).astimezone().date().isoformat()]
            day["orders"] += 1
            day["sales_cents"] += payment["amount_cents"]

        def rows(sql, params=()):
            return [dict(row) for row in conn.execute(sql, params)]

        return {
            "sales_cents": sum(p["amount_cents"] for p in payments),
            "paid_orders": len(payments),
            "open_orders": {row["status"]: row["n"] for row in rows(
                "SELECT status, count(*) AS n FROM orders WHERE status != 'closed' GROUP BY status")},
            "by_day": [{"day": day, **days[day]} for day in sorted(days, reverse=True)],
            "by_item": rows(
                """SELECT m.slug, m.name, count(*) AS drinks, sum(d.price_cents) AS sales_cents
                   FROM payments p JOIN order_drinks d ON d.order_id = p.order_id
                   JOIN menu_items m ON m.id = d.menu_item_id
                   WHERE p.paid_at >= ? GROUP BY m.id ORDER BY sales_cents DESC, m.name""", since),
            # Staff with nothing recorded still appear, with zero.
            "cashiers": rows(
                """SELECT u.id, u.name, count(p.id) AS payments,
                          coalesce(sum(p.amount_cents) FILTER (WHERE p.method = 'cash'), 0) AS cash_cents,
                          coalesce(sum(p.amount_cents) FILTER (WHERE p.method = 'card'), 0) AS card_cents,
                          coalesce(sum(p.amount_cents), 0) AS sales_cents
                   FROM users u LEFT JOIN payments p ON p.cashier_id = u.id AND p.paid_at >= ?
                   WHERE u.assignment = 'cashier' GROUP BY u.id ORDER BY sales_cents DESC, u.name""", since),
            "baristas": rows(
                """SELECT u.id, u.name, count(c.id) AS drinks
                   FROM users u LEFT JOIN completions c ON c.barista_id = u.id AND c.completed_at >= ?
                   WHERE u.assignment = 'barista' GROUP BY u.id ORDER BY drinks DESC, u.name""", since),
            "stock": stock_report(conn, since[0]),
        }
    finally:
        conn.execute("COMMIT")


@router.get("/orders")
def orders(before: int | None = Query(None, ge=1), user=Depends(manager), conn: sqlite3.Connection = Depends(get_conn)):
    """Newest first. Pass the last order's id as `before` for the next page."""
    found = read_orders(conn, "(? IS NULL OR o.id < ?) ORDER BY o.id DESC LIMIT ?", (before, before, PAGE + 1), staff=True)
    return {"orders": found[:PAGE], "more": len(found) > PAGE}


@router.get("/tables")
def tables(user=Depends(manager), conn: sqlite3.Connection = Depends(get_conn)):
    return [dict(row) for row in conn.execute("SELECT label, qr_token FROM shop_tables WHERE active = 1 ORDER BY id")]
