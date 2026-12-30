# Tin Cup, a coffee shop manager

Follows an order from a table QR code or remote pickup through payment, preparation, and reporting. React, Tailwind CSS, FastAPI, and SQLite. Payments are simulated and all data is synthetic.

All three phases of the [PRD](../PRD.md) are built, including recipe-based inventory.

## Set up and run

You need Python 3.10 or newer, Node 22 or newer, and [uv](https://docs.astral.sh/uv/). From this folder:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
cd backend && ../.venv/bin/python -m uvicorn shop.main:app --port 8000
```

Open http://127.0.0.1:8000. The first start creates and seeds `backend/data/coffee.db`. Later starts keep what is there. A database from before inventory gets its opening stock and recipe on the next start, and its orders, payments, and completions stay as they were. To start over, stop the server and delete the `backend/data` folder.

| Demo account | Email | Password |
| --- | --- | --- |
| Manager | `manager@tincup.test` | `tincup-demo` |
| Cashier | `cashier@tincup.test` | `tincup-demo` |
| Barista | `barista@tincup.test` | `tincup-demo` |

| Setting | Purpose |
| --- | --- |
| `COFFEE_DB` | Path of the database file |
| `TZ` | The shop's time zone. Reports group sales by the server's local day. |
| `COOKIE_SECURE=1` | Send session cookies over HTTPS only. Set it whenever the app is served over HTTPS. |

## Demo

A browser holds one signed-in account at a time, so use a separate browser profile for each person.

1. As the manager, open **Table codes** and scan a code, or follow its link in a private window.
2. As the guest, add drinks and place the order. Keep the tracking page open.
3. As the cashier, record the payment.
4. As the barista, mark each drink ready. The guest's mugs fill as you go.
5. As the cashier, close the order.
6. As the manager, open the dashboard to see the sale, the cashier, the barista, and the stock that was used.
7. To see a shortage, open **Stock** as the barista, set milk to a count of 150, and try to finish a latte. It stays open until you receive more milk.

To scan from a phone, start the server with `--host 0.0.0.0` and open **Table codes** at the computer's network address. The codes point to whatever address that page was opened at.

## Checks

```sh
.venv/bin/python -m pytest -q tests
npm --prefix e2e ci && npm --prefix e2e test
```

The API tests can run one file per process at the same time. `tests/phase2.sql` is a database written by the Phase 2 build, used to check that upgrading keeps its history.

Both suites start real server processes on temporary databases. The browser suite needs the built frontend and Google Chrome. Its screenshots go to [evidence](evidence).

## How the rules are kept

- **Access:** each route checks the role on the server. A member asking for someone else's order gets "not found". A guest's tracking link holds a random 256-bit token, and the database stores only its hash.
- **One payment, one completion:** the database allows one payment per order and one completion per drink. A repeated request returns the existing record and keeps the original cashier or barista.
- **Order status** changes in the same transaction as the payment or completion that caused it.
- **Stock:** finishing a latte uses 18 g of beans and 200 ml of milk. The completion, both deductions, and the order status share one transaction. If anything is short, none of it is saved. Repeating a completion skips the deduction too.
- **Stock history:** every change is a row in `stock_movements`, and an ingredient's rows add up to its quantity. Resending the same delivery, waste, or count entry records it once.
- **Sales** come from payments, and drink counts come from completions. Drink names and prices are copied into the order when it is placed.

## Known limits

- Only the latte has a recipe, because the PRD defines no other. Finishing any other drink leaves stock unchanged, and the stock screens list those drinks.
- Opening stock (2,000 g of beans, 5,000 ml of milk) and the low-stock levels (500 g, 1,000 ml) are demo values. Changing them or a recipe needs a database edit.
- Orders cannot be cancelled or refunded, and the PRD does not define either.
- Sign-in attempts are not rate limited.
- Pages refresh every 3 to 5 seconds instead of receiving pushed updates.
- Tracking and table links appear in the server's access log. Add `--no-access-log` to turn it off.
