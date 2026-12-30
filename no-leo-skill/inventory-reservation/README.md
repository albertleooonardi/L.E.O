# Inventory reservation app

A small app for reserving stock, on SQLite, with a web page that keeps working
offline. It needs Python 3 and nothing else.
Run every command from this folder.

## Start

```sh
python3 server.py
```

Open `http://127.0.0.1:8000` in a browser. The server is reachable only from
this computer, and it creates `inventory.db` with 3 units of `LAMP`. Use
`--port` and `--db` to change these. Restarting keeps the stock as it was; delete the database file
to start over.

## Working offline

- Every request is saved in the browser before it is sent, with its own
  operation ID. It stays pending until the server accepts or rejects it.
- After one online visit the page also opens and reloads offline. It then
  shows the last known stock and when it was checked.
- Pending requests are sent again, oldest first and with the same IDs, when
  the connection returns. The page also retries every 5 seconds while open.
- The queue belongs to one browser. Clearing its site data deletes the queue.

## Read stock

```sh
curl http://127.0.0.1:8000/api/stock/LAMP
```

```json
{"sku": "LAMP", "available": 3}
```

## Reserve stock

```sh
curl http://127.0.0.1:8000/api/reservations \
  -H 'Content-Type: application/json' \
  -d '{"operation_id": "a1", "sku": "LAMP", "quantity": 2}'
```

```json
{"operation_id": "a1", "sku": "LAMP", "quantity": 2, "available": 1}
```

The client makes up a unique `operation_id` for each reservation. If it gets
no answer, it can safely send the same request again: the saved result comes
back, also with status 201, and stock does not change. `available` in a
result is the stock right after that reservation, so read the stock endpoint
for the current number.

## Errors

Errors look like `{"error": "insufficient_stock", "message": "..."}`. None of
them change stock.

| Status | `error` | Meaning |
| --- | --- | --- |
| 400 | `invalid_request` | Malformed JSON, or a missing, extra or invalid field |
| 404 | `unknown_sku`, `not_found` | No such SKU, or no such endpoint |
| 409 | `operation_id_conflict` | The ID was used with a different SKU or quantity |
| 409 | `insufficient_stock` | Fewer units left than requested |
| 413 | `body_too_large` | Body over 10,000 bytes |
| 415 | `json_required` | `Content-Type` is not `application/json` |
| 500 | `internal_error` | Unexpected failure; details are in the server's terminal |
| 503 | `database_busy` | The database stayed locked for 10 seconds; send it again |

Only successful operations are saved. After an error, the same ID can be
used again.

## Test

```sh
python3 -m unittest discover -s tests
```

The browser tests need Google Chrome, Node.js and `playwright-core`, which the
app itself does not use:

```sh
npm install --no-save playwright-core
node tests/offline.mjs
node tests/two_clients.mjs
```

To use a copy of `playwright-core` from elsewhere, put its folder in the
`PLAYWRIGHT_CORE` environment variable.

Each run uses its own temporary database and port, so your `inventory.db` is
never touched. `offline.mjs` covers one browser that queues, reloads and syncs.

## Two clients competing for stock

`node tests/two_clients.mjs` runs this scenario and prints each step:

1. Start with a fresh database holding 3 `LAMP`.
2. Open two isolated browser contexts, take both offline, and queue 2 units in each.
3. Reload client A while it is offline. Its request is still queued.
4. Reconnect both. One request is accepted, the other is rejected, and stock is 1.
   Either client can win.
5. Send the accepted operation again. The original result comes back and stock stays 1.
6. Kill the server, start it on the same database, and send it once more, with
   the same outcome.

To save the pictures again, run `SHOTS=evidence node tests/two_clients.mjs`:

- [Offline, both requests waiting](evidence/1-offline-queue.png)
- [Reconnected, one accepted and one rejected](evidence/2-accepted-and-rejected.png)

To try it by hand, start the server with a new file, such as
`python3 server.py --db demo.db`, and open the page in a normal window and a
private window. Then set "Offline" in the Network tab of each window's
developer tools, and follow the steps above.
