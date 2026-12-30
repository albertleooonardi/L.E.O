-- A database written by the Phase 2 build, before inventory existed. Synthetic data.
BEGIN TRANSACTION;
CREATE TABLE cafe_tables (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL UNIQUE,
    qr_token TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1
);
INSERT INTO "cafe_tables" VALUES(1,'Table 1','KIw2c8SgHunQOosy',1);
INSERT INTO "cafe_tables" VALUES(2,'Table 2','7bIF-moiPNTMunQ3',1);
INSERT INTO "cafe_tables" VALUES(3,'Table 3','glQ-Lw8u-_2JkpfV',1);
INSERT INTO "cafe_tables" VALUES(4,'Table 4','E7cgcfdgqE9p8p3z',1);
INSERT INTO "cafe_tables" VALUES(5,'Window bar','S3OvsCSUjbYc0GNQ',1);
INSERT INTO "cafe_tables" VALUES(6,'Patio','BNeYrr-Q9voAesFM',0);
CREATE TABLE completions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    drink_id INTEGER NOT NULL UNIQUE REFERENCES drinks(id),
    barista_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
INSERT INTO "completions" VALUES(1,1,3,'2026-12-30T14:31:40.369+00:00');
INSERT INTO "completions" VALUES(2,2,3,'2026-12-30T14:31:40.370+00:00');
INSERT INTO "completions" VALUES(3,3,3,'2026-12-30T14:31:40.372+00:00');
CREATE TABLE drinks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0)
);
INSERT INTO "drinks" VALUES(1,1,4,'Latte',475);
INSERT INTO "drinks" VALUES(2,1,1,'Espresso',300);
INSERT INTO "drinks" VALUES(3,2,4,'Latte',475);
INSERT INTO "drinks" VALUES(4,2,4,'Latte',475);
INSERT INTO "drinks" VALUES(5,3,4,'Latte',475);
CREATE TABLE menu_items (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    active INTEGER NOT NULL DEFAULT 1
);
INSERT INTO "menu_items" VALUES(1,'Espresso','Two short shots, nothing else.','Black',300,1);
INSERT INTO "menu_items" VALUES(2,'Americano','Espresso let down with hot water.','Black',350,1);
INSERT INTO "menu_items" VALUES(3,'Pour over','One mug, brewed to order. Takes about four minutes.','Black',450,1);
INSERT INTO "menu_items" VALUES(4,'Latte','Espresso with plenty of steamed milk.','With milk',475,1);
INSERT INTO "menu_items" VALUES(5,'Flat white','Shorter and stronger than a latte.','With milk',450,1);
INSERT INTO "menu_items" VALUES(6,'Cappuccino','Equal parts espresso, milk, and foam.','With milk',450,1);
INSERT INTO "menu_items" VALUES(7,'Mocha','A latte with dark chocolate stirred in.','With milk',525,1);
INSERT INTO "menu_items" VALUES(8,'Cold brew','Steeped overnight, served over ice.','Iced',425,1);
INSERT INTO "menu_items" VALUES(9,'Iced latte','Espresso and cold milk over ice.','Iced',500,1);
CREATE TABLE orders (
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
INSERT INTO "orders" VALUES(1,'table','closed',1,NULL,NULL,'','b45d5bd605e11054fc01ed143ce6796f8e0757e635723c808065cf7376452346',775,'2026-12-30T14:31:40.340+00:00','2026-12-30T14:31:40.374+00:00',2);
INSERT INTO "orders" VALUES(2,'table','paid',2,NULL,NULL,'','1aa18409888c381afc850b3f0f2e243f5ce9c0bc12d5b68fb03e07dbd2c89e5a',950,'2026-12-30T14:31:40.353+00:00',NULL,NULL);
INSERT INTO "orders" VALUES(3,'table','awaiting_payment',3,NULL,NULL,'','5eadd11e1eff1244922da1fd08252162a4af1df870b5b5e26bab305294b29b90',475,'2026-12-30T14:31:40.361+00:00',NULL,NULL);
CREATE TABLE payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    cashier_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
INSERT INTO "payments" VALUES(1,1,775,2,'2026-12-30T14:31:40.365+00:00');
INSERT INTO "payments" VALUES(2,2,950,2,'2026-12-30T14:31:40.367+00:00');
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('manager', 'staff', 'member')),
    assignment TEXT CHECK (assignment IN ('cashier', 'barista')),
    created_at TEXT NOT NULL,
    CHECK ((role = 'staff') = (assignment IS NOT NULL))
);
INSERT INTO "users" VALUES(1,'Mara Quill','manager@tincup.test','31637e49412a39e0b4ef38c22ad55ff8$5a3324067bd762ef00dd808fba4fa4dc18148b4dd8410d4f16a0d6a33a76b357c7b276c8d7423c89f7635b65120de086bdc0304abb3edb8e30789a508e772bbb','manager',NULL,'2026-12-30T14:31:40.205+00:00');
INSERT INTO "users" VALUES(2,'Cass Okoro','cashier@tincup.test','47078b76ad2f5516360ee7f4a6c228c4$48f8a5de5f592f805b3d9f7171a9975fd7ad11a79c8c89892a86302ea9e55588425d7d88e7cc969a8065efdd28fcdf37e871ee9e0b09fd24695b28815cf016d5','staff','cashier','2026-12-30T14:31:40.226+00:00');
INSERT INTO "users" VALUES(3,'Bo Lindqvist','barista@tincup.test','7e44132f157d285f53f639106bf699ae$de59891241b1bb62e1d38dec4a48eb22f8c8599a89449298829b01a847e21b596c862899e86a4c64df23fc39a83a369f3e6563302e90f48d5c1626eaa48a201f','staff','barista','2026-12-30T14:31:40.246+00:00');
CREATE INDEX drinks_order ON drinks(order_id);
CREATE INDEX orders_member ON orders(member_id);
CREATE INDEX orders_status ON orders(status);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('orders',3);
INSERT INTO "sqlite_sequence" VALUES('drinks',5);
INSERT INTO "sqlite_sequence" VALUES('payments',2);
INSERT INTO "sqlite_sequence" VALUES('completions',3);
COMMIT;
