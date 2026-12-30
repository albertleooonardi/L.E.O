"""SQLite schema, connections, and seed data.

Money is integer cents. Timestamps are UTC ISO-8601 strings; reports group them
by the server's local day (set TZ to the shop's time zone).
"""
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .security import hash_password

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "coffee.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('manager', 'staff', 'member')),
    assignment TEXT CHECK (assignment IN ('cashier', 'barista')),
    created_at TEXT NOT NULL,
    CHECK ((role = 'staff') = (assignment IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cafe_tables (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL UNIQUE,
    qr_token TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('table', 'pickup', 'walk_in')),
    status TEXT NOT NULL DEFAULT 'awaiting_payment'
        CHECK (status IN ('awaiting_payment', 'paid', 'ready', 'closed')),
    table_id INTEGER REFERENCES cafe_tables(id),
    member_id INTEGER REFERENCES users(id),
    created_by INTEGER REFERENCES users(id),
    customer_name TEXT NOT NULL DEFAULT '',
    tracking_hash TEXT UNIQUE,
    total_cents INTEGER NOT NULL CHECK (total_cents > 0),
    created_at TEXT NOT NULL,
    closed_at TEXT,
    closed_by INTEGER REFERENCES users(id),
    CHECK ((kind = 'table') = (table_id IS NOT NULL)),
    CHECK (kind <> 'pickup' OR member_id IS NOT NULL),
    CHECK (kind <> 'walk_in' OR created_by IS NOT NULL),
    CHECK ((status = 'closed') = (closed_at IS NOT NULL))
);
-- One row per drink. Name and price are copied from the menu at submission.
CREATE TABLE IF NOT EXISTS drinks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0)
);
-- UNIQUE(order_id) and UNIQUE(drink_id) back the "exactly one" rules.
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    cashier_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS completions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    drink_id INTEGER NOT NULL UNIQUE REFERENCES drinks(id),
    barista_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
-- Quantities are whole units: grams for beans, milliliters for milk.
CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    unit TEXT NOT NULL CHECK (unit IN ('g', 'ml')),
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    low_at INTEGER NOT NULL CHECK (low_at >= 0)
);
CREATE TABLE IF NOT EXISTS recipe_items (
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (menu_item_id, ingredient_id)
);
-- UNIQUE(completion_id, ingredient_id) backs "one deduction per completion".
-- amount is what the barista typed; change is its effect on the quantity.
CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    kind TEXT NOT NULL CHECK (kind IN ('opening', 'received', 'waste', 'count', 'drink')),
    change INTEGER NOT NULL,
    user_id INTEGER REFERENCES users(id),
    completion_id INTEGER REFERENCES completions(id),
    request_id TEXT UNIQUE,
    amount INTEGER,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (completion_id, ingredient_id),
    CHECK ((kind = 'drink') = (completion_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS drinks_order ON drinks(order_id);
CREATE INDEX IF NOT EXISTS orders_member ON orders(member_id);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status);
"""

DEMO_PASSWORD = "tincup-demo"
STAFF = [
    ("Mara Quill", "manager@tincup.test", "manager", None),
    ("Cass Okoro", "cashier@tincup.test", "staff", "cashier"),
    ("Bo Lindqvist", "barista@tincup.test", "staff", "barista"),
]
TABLES = [("Table 1", 1), ("Table 2", 1), ("Table 3", 1), ("Table 4", 1),
          ("Window bar", 1), ("Patio", 0)]
MENU = [
    ("Espresso", "Two short shots, nothing else.", "Black", 300),
    ("Americano", "Espresso let down with hot water.", "Black", 350),
    ("Pour over", "One mug, brewed to order. Takes about four minutes.", "Black", 450),
    ("Latte", "Espresso with plenty of steamed milk.", "With milk", 475),
    ("Flat white", "Shorter and stronger than a latte.", "With milk", 450),
    ("Cappuccino", "Equal parts espresso, milk, and foam.", "With milk", 450),
    ("Mocha", "A latte with dark chocolate stirred in.", "With milk", 525),
    ("Cold brew", "Steeped overnight, served over ice.", "Iced", 425),
    ("Iced latte", "Espresso and cold milk over ice.", "Iced", 500),
]
# Name, unit, opening quantity, and the level at which it counts as low.
INGREDIENTS = [("Beans", "g", 2000, 500), ("Milk", "ml", 5000, 1000)]
RECIPES = {"Latte": {"Beans": 18, "Milk": 200}}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect() -> sqlite3.Connection:
    path = Path(os.environ.get("COFFEE_DB") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI may run a dependency and its endpoint on different worker threads.
    # Each request still owns its connection and uses it from one thread at a time.
    con = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db():
    con = connect()
    try:
        yield con
    finally:
        con.close()


@contextmanager
def write(con: sqlite3.Connection):
    """Take the write lock up front so check-then-write sequences cannot interleave."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def init_db() -> None:
    con = connect()
    try:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA)
        with write(con):
            if not con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                seed_shop(con)
            # Separate, so a database from before inventory gets it on the next start.
            if not con.execute("SELECT 1 FROM ingredients LIMIT 1").fetchone():
                seed_inventory(con)
    finally:
        con.close()


def seed_shop(con) -> None:
    con.executemany(
        "INSERT INTO users (name, email, role, assignment, password_hash, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(*s, hash_password(DEMO_PASSWORD), now()) for s in STAFF])
    con.executemany(
        "INSERT INTO cafe_tables (label, active, qr_token) VALUES (?, ?, ?)",
        [(*t, secrets.token_urlsafe(12)) for t in TABLES])
    con.executemany(
        "INSERT INTO menu_items (name, description, category, price_cents)"
        " VALUES (?, ?, ?, ?)", MENU)


def seed_inventory(con) -> None:
    con.executemany(
        "INSERT INTO ingredients (name, unit, quantity, low_at) VALUES (?, ?, ?, ?)", INGREDIENTS)
    con.execute("INSERT INTO stock_movements (ingredient_id, kind, change, created_at)"
                " SELECT id, 'opening', quantity, ? FROM ingredients", (now(),))
    con.executemany(
        "INSERT INTO recipe_items (menu_item_id, ingredient_id, quantity)"
        " SELECT m.id, i.id, ? FROM menu_items m, ingredients i WHERE m.name = ? AND i.name = ?",
        [(n, drink, ingredient) for drink, needs in RECIPES.items() for ingredient, n in needs.items()])
