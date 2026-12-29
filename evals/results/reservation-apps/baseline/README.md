# Inventory reservation API

Run the local server with Python 3.8 or newer. It uses the standard library and creates the SQLite database file if needed.

```sh
python3 app.py --db inventory.sqlite3 --port 8000
```

The server listens on `http://127.0.0.1:8000`. Reuse the same database path on restart to retain stock and reservations. To embed the API in another WSGI server, import `create_app` from `app` and pass it the database path.

| Request | JSON body | Success |
| --- | --- | --- |
| `PUT /stock/A` | `{"quantity":5}` | `201 {"available":5}` |
| `GET /stock/A` | None | `200 {"available":5}` before any reservations |
| `POST /reservations` | `{"sku":"A","quantity":2,"key":"order-1"}` | `201 {"id":1,"status":"held"}` on a fresh database |
| `POST /reservations/1/cancel` | None | `200 {"id":1,"status":"cancelled"}` |

Replaying a reservation with the same key, SKU, and quantity returns HTTP 200 with its current status. A cancellation retry also returns HTTP 200 and restores stock only once. Reinitialization, conflicting key reuse, and insufficient stock return HTTP 409. Unknown SKUs and reservation IDs return HTTP 404. Malformed JSON and invalid values return HTTP 400. Quantities must be integers, with zero allowed only when initializing stock. SKUs and keys must be nonblank strings.
