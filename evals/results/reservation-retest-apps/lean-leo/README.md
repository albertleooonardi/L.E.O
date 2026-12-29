# Inventory reservation API

Run locally with Python 3.9 or later. The server listens at
`http://127.0.0.1:8000`. Use the same database path on each start to retain
stock and reservations.

```sh
python3 app.py inventory.sqlite3
```

To integrate with another WSGI server, import `create_app` from `app` and call
it with a SQLite database file path.

| Method and path | JSON request | Success |
| --- | --- | --- |
| `PUT /stock/<sku>` | `{"quantity":5}` | `201 {"available":5}` |
| `GET /stock/<sku>` | | `200 {"available":5}` |
| `POST /reservations` | `{"sku":"A","quantity":2,"key":"order-1"}` | `201 {"id":1,"status":"held"}` |
| `POST /reservations/<id>/cancel` | | `200 {"id":1,"status":"cancelled"}` |

Stock can be initialized once per SKU. Reusing a reservation key with the
same SKU and quantity returns HTTP 200 with the existing reservation's
current status. Cancelling a reservation releases its units once, and
subsequent cancellations return the same cancelled status.

SKUs and keys must be nonblank strings. Initial quantities must be
nonnegative integers, and reservation quantities must be positive integers.
Invalid requests return HTTP 400. Unknown SKUs and reservation IDs return
HTTP 404. Reinitialization, key conflicts, and insufficient stock return
HTTP 409. Unexpected database errors return HTTP 500.

Run the in-process WSGI tests without opening a network port.

```sh
python3 -m unittest -v
```
