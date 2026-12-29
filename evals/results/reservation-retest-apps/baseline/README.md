# Inventory reservation API

Run locally with Python 3.9 or newer. No dependencies are required.

```sh
python3 app.py --db inventory.sqlite3 --port 8000
```

The server listens on `127.0.0.1:8000` by default. For a different WSGI server, import `create_app` from `app` and call it with the path to a SQLite database file. Reuse the same file across restarts to retain stock and reservations.

| Request | JSON body | Success |
| --- | --- | --- |
| `PUT /stock/A` | `{"quantity":5}` | `201 {"available":5}` |
| `GET /stock/A` | | `200 {"available":5}` before any holds |
| `POST /reservations` | `{"sku":"A","quantity":2,"key":"order-1"}` | `201 {"id":1,"status":"held"}` for a new key |
| `POST /reservations/1/cancel` | | `200 {"id":1,"status":"cancelled"}` |

An exact reservation retry returns 200 with the reservation's current status. Cancelling again returns 200 and restores no additional stock. A key used with different input, a duplicate stock initialization, or insufficient stock returns 409. Unknown SKUs and reservation IDs return 404. Invalid JSON or values return 400. Quantities must be integers, with a minimum of zero for initialization and one for reservations. SKUs and keys must be nonblank strings. Unexpected database failures return 500.

Run the in-process WSGI checks with `python3 -m unittest -v`. The checks use temporary SQLite files and require no listening port.
