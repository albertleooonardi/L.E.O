# Inventory reservation API

Run the local development server with Python 3.9 or later.

```sh
python3 app.py --db inventory.sqlite3
```

The server listens on `127.0.0.1:8000` by default. Use `--host` and `--port` to change the address. Keep the same database file to retain stock and reservations across restarts. To embed the API in a WSGI server, import `create_app` from `app.py` and call it with the database file path.

| Request | JSON body | Success |
| --- | --- | --- |
| `PUT /stock/A` | `{"quantity":5}` | `201 {"available":5}` |
| `GET /stock/A` | | `200` with the current available quantity |
| `POST /reservations` | `{"sku":"A","quantity":2,"key":"order-1"}` | `201` with the reservation ID and status `held` |
| `POST /reservations/1/cancel` | | `200` with the reservation ID and status `cancelled` |

Replay a reservation with the same key, SKU, and quantity to get its current status with HTTP 200. Repeated cancellation returns the same cancelled reservation and restores stock only once. A duplicate stock initialization, mismatched key replay, or insufficient stock returns 409. Unknown SKUs and reservation IDs return 404. Invalid JSON or field values return 400. Database failures return 500.

Run the in-process WSGI tests with `python3 -m unittest -v`. They use temporary database files and require no listening port.
