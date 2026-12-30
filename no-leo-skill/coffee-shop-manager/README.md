# Coffee Shop Manager

One shop's orders, followed from a table QR code or remote pickup through payment, preparation and closure, with ingredient stock deducted as drinks are made. React and Tailwind CSS in front, FastAPI and SQLite behind. Payments are simulated and all data is synthetic.

All three phases of the brief are built.

## Set up and run

Needs [uv](https://docs.astral.sh/uv/) and Node 22 or later. From this folder:

```sh
uv venv --python 3.12
uv pip install -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)
.venv/bin/uvicorn app.main:app --app-dir backend --port 8000
```

Without uv, `python3 -m venv .venv` and `.venv/bin/pip install` do the same with Python 3.10 or later.

Open http://localhost:8000. The first start creates `data/shop.db` with the demo data. A database from Phase 2 is upgraded in place and keeps its orders, payments and completions. To start over, stop the server and delete `data/`.

| Account | Email | Works from |
| --- | --- | --- |
| Manager, Maya Hart | `manager@example.com` | `/manager` |
| Cashier, Cleo Park | `cashier@example.com` | `/cashier` |
| Barista, Bram Oduya | `barista@example.com` | `/barista`, `/barista/stock` |

The password for all three is `coffee-demo`. These accounts are for demos only.

## Demo: one guest order

Use separate browser profiles or private windows, because each keeps one sign-in.

1. As the manager, open **Table codes** and scan a code, or open `/t/corner-4p9x` (Table 2).
2. As the guest, add drinks and choose **Place order**. You land on the order's private tracking page.
3. As the cashier, choose **Paid cash** or **Paid card**.
4. As the barista, choose **Mark ready** for each drink. The guest's glasses fill as you go.
5. As the cashier, choose **Close order**.
6. As the manager, check the sale, the cashier's payment and the barista's drink count. Expand the order to see who did each step.
7. For stock, open **Stock** as the barista. Set the milk count to 150 ml, then try to finish a paid latte: it stays open and the manager sees a low-stock warning. Record a delivery and try again.

To scan with a real phone, start the server with `--host 0.0.0.0` and open **Table codes** at your computer's network address. The codes use whatever address that page was opened at.

## How the rules are enforced

- **Permissions:** every staff, manager and member route checks the signed-in role on the server. Another member's order returns 404.
- **Guest tracking:** each table order gets a random 256-bit link. The database keeps only its hash.
- **Repeats:** a payment is unique per order and a completion is unique per drink. Repeating either returns the first result, with the original staff credit.
- **Stock:** marking a drink ready saves its completion and takes its ingredients in one transaction. If anything is short, nothing is saved. Deductions are unique per drink and ingredient.
- **Stock history:** every change is recorded, so each quantity equals the sum of its history. Drinks finished before Phase 3 are not deducted.
- **Reporting:** sales come from recorded payments, and barista counts from recorded completions. Names and prices are copied onto the order when it is placed. Report days follow the server's local time zone.

## Recipes and opening stock

The brief sets the latte: 18 g of beans and 200 ml of milk. The other drinks' recipes, the opening stock (2,000 g and 10,000 ml) and the low-stock levels (500 g and 2,000 ml) are demo values in `backend/app/seed.py`. That file only fills an empty shop, so changing it does not alter an existing database. Only beans and milk are tracked.

## Checks

```sh
.venv/bin/python -m pytest backend/tests
.venv/bin/python e2e/phase1.py
.venv/bin/python e2e/phase2.py
.venv/bin/python e2e/phase3.py
```

The browser checks use installed Google Chrome, a throwaway database and port 8123 (`E2E_PORT` changes it). They replace the saved screenshots unless `E2E_EVIDENCE` names another folder. Results are in [VERIFICATION.md](VERIFICATION.md) and screenshots in [evidence/](evidence/).

## Settings

| Variable | Purpose |
| --- | --- |
| `COFFEE_DB` | Database file. Default `data/shop.db`. |
| `COOKIE_SECURE=1` | Send the session cookie over HTTPS only. Set this behind HTTPS. |

For frontend work, run `npm run dev` in `frontend/` beside the server.
