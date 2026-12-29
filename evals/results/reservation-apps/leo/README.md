# Inventory reservation API

Run locally with Python 3.9 or later. No packages need to be installed.

```sh
python3 app.py inventory.sqlite3 --port 8000
```

The server listens on `127.0.0.1:8000` and creates the database file if needed.
Reuse the same file to retain inventory and reservations across restarts.
For another WSGI server, import `create_app` from `app` and pass the server
the callable returned by `create_app("inventory.sqlite3")`.

| Request | JSON body | Success |
| --- | --- | --- |
| `PUT /stock/<sku>` | `{"quantity":5}` | 201 with `{"available":5}` |
| `GET /stock/<sku>` | None | 200 with `{"available":5}` for a SKU with five units available |
| `POST /reservations` | `{"sku":"A","quantity":2,"key":"order-1"}` | 201 with `{"id":1,"status":"held"}` for a new hold |
| `POST /reservations/<id>/cancel` | None | 200 with `{"id":1,"status":"cancelled"}` for reservation 1 |

Replaying a reservation with the same key, SKU, and quantity returns 200 with
the original reservation's current status. A cancellation retry returns the
same response and restores stock only once.

Malformed JSON or invalid input returns 400. SKUs and keys must be nonblank
strings. Quantities must be integers, with zero allowed only for initial stock.
Unknown SKUs and reservation IDs return 404. Reinitializing a SKU, reusing a key
with different input, and requesting more units than are available return 409.
Error responses include an `error` message.
