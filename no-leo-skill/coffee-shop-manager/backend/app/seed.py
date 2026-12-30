"""Synthetic demo data. Runs at startup and adds only what is missing, so an existing shop keeps its records."""
from .auth import hash_password
from .db import connect, now, write

DEMO_PASSWORD = "coffee-demo"

USERS = [
    ("Maya Hart", "manager@example.com", "manager", None),
    ("Cleo Park", "cashier@example.com", "staff", "cashier"),
    ("Bram Oduya", "barista@example.com", "staff", "barista"),
]

# QR tokens are printed on tables, so they identify a table and are not secrets.
TABLES = [
    ("Table 1", "window-7k2m", 1),
    ("Table 2", "corner-4p9x", 1),
    ("Table 3", "bench-8r3d", 1),
    ("Table 4", "patio-2w6h", 1),
    ("Table 9", "retired-5n1c", 0),
]

MENU = [
    ("espresso", "Espresso", "A short, strong shot.", "Coffee", 300),
    ("macchiato", "Macchiato", "Espresso with a spoon of foam.", "Coffee", 350),
    ("americano", "Americano", "Espresso with hot water.", "Coffee", 350),
    ("cappuccino", "Cappuccino", "Equal parts espresso, milk and foam.", "With milk", 450),
    ("latte", "Latte", "Espresso with plenty of steamed milk.", "With milk", 475),
    ("flat-white", "Flat white", "Double espresso, thin silky milk.", "With milk", 475),
    ("mocha", "Mocha", "Espresso, dark chocolate and milk.", "With milk", 525),
    ("cold-brew", "Cold brew", "Steeped overnight, served on ice.", "Cold", 450),
    ("iced-latte", "Iced latte", "Espresso and cold milk on ice.", "Cold", 500),
]

# slug, name, unit, opening quantity, low at
INGREDIENTS = [
    ("beans", "Coffee beans", "g", 2000, 500),
    ("milk", "Milk", "ml", 10000, 2000),
]

# Amounts per drink. The latte is set by the brief; the rest are demo values.
RECIPES = {
    "latte": {"beans": 18, "milk": 200},
    "espresso": {"beans": 18},
    "macchiato": {"beans": 18, "milk": 30},
    "americano": {"beans": 18},
    "cappuccino": {"beans": 18, "milk": 120},
    "flat-white": {"beans": 18, "milk": 150},
    "mocha": {"beans": 18, "milk": 180},
    "cold-brew": {"beans": 20},
    "iced-latte": {"beans": 18, "milk": 180},
}


def seed() -> None:
    conn = connect()
    try:
        with write(conn):
            if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                seed_shop(conn)
            # Separate, because a shop from before inventory has users but no ingredients.
            if not conn.execute("SELECT 1 FROM ingredients LIMIT 1").fetchone():
                seed_inventory(conn)
    finally:
        conn.close()


def seed_shop(conn) -> None:
    conn.executemany(
        "INSERT INTO users (name, email, password_hash, role, assignment, created_at) VALUES (?,?,?,?,?,?)",
        [(n, e, hash_password(DEMO_PASSWORD), r, a, now()) for n, e, r, a in USERS],
    )
    conn.executemany("INSERT INTO shop_tables (label, qr_token, active) VALUES (?,?,?)", TABLES)
    conn.executemany(
        "INSERT INTO menu_items (slug, name, description, category, price_cents) VALUES (?,?,?,?,?)", MENU
    )


def seed_inventory(conn) -> None:
    for slug, name, unit, quantity, low_at in INGREDIENTS:
        ingredient_id = conn.execute(
            "INSERT INTO ingredients (slug, name, unit, quantity, low_at) VALUES (?,?,?,?,?)",
            (slug, name, unit, quantity, low_at),
        ).lastrowid
        conn.execute(
            "INSERT INTO stock_movements (ingredient_id, kind, change, at) VALUES (?, 'opening', ?, ?)",
            (ingredient_id, quantity, now()),
        )
    conn.executemany(
        """INSERT INTO recipes (menu_item_id, ingredient_id, amount)
           SELECT m.id, i.id, ? FROM menu_items m, ingredients i WHERE m.slug = ? AND i.slug = ?""",
        [(amount, drink, slug) for drink, recipe in RECIPES.items() for slug, amount in recipe.items()],
    )
