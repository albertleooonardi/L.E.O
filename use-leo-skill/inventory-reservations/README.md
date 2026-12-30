# Inventory reservations

Needs Python 3 (standard library only). Run the commands from this folder.
The browser tests also need Node and Playwright.

## Run

```sh
python3 server.py
```

Then open <http://127.0.0.1:8000>. The server creates `inventory.db` next to the script,
with 3 units of SKU `LAMP`. Existing stock is kept on later starts. Use `--port` and
`--db` to change the defaults. There is no authentication, so keep it on this machine.

## Dashboard

The page shows available stock, a reservation form, and the requests made in this
browser. Each request is pending, accepted, or rejected.

A request is saved in browser storage with its operation ID before it is sent. If the
server cannot be reached, it stays pending through reloads and is retried every few
seconds with the same ID. Only the server's answer makes it accepted or rejected.

After one visit, the page also reloads without a network. Browser storage belongs to
the exact address, so `localhost:8000` and `127.0.0.1:8000` have separate queues.
Clearing the site's data deletes requests that are still pending.

## Read stock

```sh
curl http://127.0.0.1:8000/api/stock
```

```json
{"items": [{"sku": "LAMP", "available": 3}]}
```

## Reserve stock

```sh
curl http://127.0.0.1:8000/api/reservations \
  -H 'Content-Type: application/json' \
  -d '{"sku": "LAMP", "quantity": 1, "operation_id": "order-1"}'
```

```json
{"operation_id": "order-1", "sku": "LAMP", "quantity": 1, "remaining": 2}
```

Make a new operation ID for each reservation and reuse it when retrying. A replay
returns the same body, with the header `Idempotent-Replayed: true`. `remaining` is the
stock right after the original reservation, so read `/api/stock` for the current value.

Errors look like `{"error": {"code": "...", "message": "..."}}` and never change stock:

| Status | Code | Meaning |
| --- | --- | --- |
| 400 | `invalid_json`, `invalid_request` | Malformed input |
| 404 | `unknown_sku` | No such SKU |
| 409 | `operation_conflict` | The ID was already used with different input |
| 409 | `insufficient_stock` | Not enough units; `error.available` has the count |
| 503 | `database_unavailable` | Retry with the same operation ID |

Only successful reservations are saved. After any error, the same ID can be tried again.

## Test

```sh
python3 -m unittest -v
```

The browser tests each start their own server with a new temporary database:

```sh
npm install --no-save playwright
npx playwright install chromium
node test_offline.cjs
node test_two_clients.cjs
```

- `test_offline.cjs`: one browser goes offline, queues two requests, reloads, and syncs.
- `test_two_clients.cjs`: two clients compete for the same stock, as described below.

To use an installed Google Chrome instead of downloading Chromium, skip the second
command and set `BROWSER_CHANNEL=chrome`. Add a
folder name to save screenshots there. For `test_offline.cjs` it must already exist.

## Two offline clients

Two clients each queue 2 of the 3 units while offline. When they reconnect, one is
accepted, the other is rejected, and 1 unit is left.

![Both clients offline, each with a pending request](screenshots/two-clients-offline.png)

![After reconnecting, one request is accepted and the other rejected](screenshots/two-clients-synced.png)

To repeat the test and replace these screenshots:

```sh
node test_two_clients.cjs screenshots
```

To try it by hand in Chrome:

1. Start with a new database: `python3 server.py --db demo.db`, using a file that does
   not exist yet.
2. Open <http://127.0.0.1:8000> in a normal window and in an incognito window. These
   have separate storage, so they act as two clients.
3. In both, open DevTools, go to Network, and change "No throttling" to "Offline". Keep
   DevTools open.
4. Reserve 2 units in each. Both show Pending. Reload one, and its request is still there.
5. Change both back to "No throttling". One becomes Accepted and the other Rejected.
6. To replay the accepted request, copy its ID from DevTools, under Application, Local
   storage (`operation_id` in the `request:` entry), and send it again:

   ```sh
   curl -i http://127.0.0.1:8000/api/reservations \
     -H 'Content-Type: application/json' \
     -d '{"sku": "LAMP", "quantity": 2, "operation_id": "PASTE-THE-ID"}'
   ```

   It returns the original result with `Idempotent-Replayed: true`.
7. Stop the server with Ctrl+C, start it again with the same `--db demo.db`, and repeat
   step 6. The result is the same, and `/api/stock` still shows 1.
