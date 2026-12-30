"""SQLite access: connection settings, schema migrations and write transactions."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "shop.db"

# Each entry runs once, in order. PRAGMA user_version records how many have run,
# so an existing database is upgraded in place. Append; never edit a shipped entry.
MIGRATIONS = [
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('manager', 'staff', 'member')),
        assignment TEXT CHECK (assignment IN ('cashier', 'barista')),
        created_at TEXT NOT NULL,
        CHECK ((role = 'staff') = (assignment IS NOT NULL))
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id),
        expires_at TEXT NOT NULL
    );
    CREATE TABLE shop_tables (
        id INTEGER PRIMARY KEY,
        label TEXT NOT NULL UNIQUE,
        qr_token TEXT NOT NULL UNIQUE,
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
    );
    CREATE TABLE menu_items (
        id INTEGER PRIMARY KEY,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        description TEXT NOT NULL,
        category TEXT NOT NULL,
        price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
    );
    CREATE TABLE orders (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('table', 'pickup', 'walk_in')),
        status TEXT NOT NULL DEFAULT 'awaiting_payment'
            CHECK (status IN ('awaiting_payment', 'paid', 'ready', 'closed')),
        table_id INTEGER REFERENCES shop_tables(id),
        member_id INTEGER REFERENCES users(id),
        created_by INTEGER REFERENCES users(id),
        customer_name TEXT NOT NULL DEFAULT '',
        tracking_hash TEXT UNIQUE,
        total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
        created_at TEXT NOT NULL,
        ready_at TEXT,
        closed_at TEXT,
        closed_by INTEGER REFERENCES users(id),
        CHECK ((kind = 'table') = (table_id IS NOT NULL)),
        CHECK (kind != 'pickup' OR member_id IS NOT NULL),
        CHECK ((kind = 'walk_in') = (created_by IS NOT NULL))
    );
    CREATE INDEX orders_status ON orders(status);
    CREATE INDEX orders_member ON orders(member_id);
    -- One row per drink, with its name and price copied at submission.
    CREATE TABLE order_drinks (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES orders(id),
        menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
        name TEXT NOT NULL,
        price_cents INTEGER NOT NULL CHECK (price_cents >= 0)
    );
    CREATE INDEX order_drinks_order ON order_drinks(order_id);
    CREATE TABLE payments (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
        cashier_id INTEGER NOT NULL REFERENCES users(id),
        method TEXT NOT NULL CHECK (method IN ('cash', 'card')),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        paid_at TEXT NOT NULL
    );
    CREATE TABLE completions (
        id INTEGER PRIMARY KEY,
        drink_id INTEGER NOT NULL UNIQUE REFERENCES order_drinks(id),
        barista_id INTEGER NOT NULL REFERENCES users(id),
        completed_at TEXT NOT NULL
    );
    """,
    """
    -- quantity is in whole units (g or ml) and always equals the sum of its movements.
    CREATE TABLE ingredients (
        id INTEGER PRIMARY KEY,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        unit TEXT NOT NULL CHECK (unit IN ('g', 'ml')),
        quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
        low_at INTEGER NOT NULL CHECK (low_at >= 0)
    );
    CREATE TABLE recipes (
        menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
        ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
        amount INTEGER NOT NULL CHECK (amount > 0),
        PRIMARY KEY (menu_item_id, ingredient_id)
    );
    CREATE TABLE stock_movements (
        id INTEGER PRIMARY KEY,
        ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
        kind TEXT NOT NULL CHECK (kind IN ('opening', 'used', 'received', 'waste', 'count')),
        change INTEGER NOT NULL,
        drink_id INTEGER REFERENCES order_drinks(id),
        user_id INTEGER REFERENCES users(id),
        note TEXT NOT NULL DEFAULT '',
        request_id TEXT UNIQUE,
        at TEXT NOT NULL,
        CHECK ((kind = 'used') = (drink_id IS NOT NULL)),
        UNIQUE (drink_id, ingredient_id)
    );
    """,
]


def db_path() -> Path:
    return Path(os.environ.get("COFFEE_DB", DEFAULT_DB))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect() -> sqlite3.Connection:
    # isolation_level=None: transactions start only where write() says so.
    # FastAPI may open and use a request's connection on different threads.
    conn = sqlite3.connect(db_path(), isolation_level=None, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


@contextmanager
def write(conn: sqlite3.Connection):
    """Take the write lock before reading, so check-then-write steps cannot interleave."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def migrate() -> None:
    db_path().parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        done = conn.execute("PRAGMA user_version").fetchone()[0]
        for version, script in enumerate(MIGRATIONS[done:], start=done + 1):
            conn.executescript(f"BEGIN IMMEDIATE; {script}; PRAGMA user_version = {version}; COMMIT;")
    finally:
        conn.close()


def get_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
