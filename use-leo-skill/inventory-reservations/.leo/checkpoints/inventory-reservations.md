# Checkpoint for inventory reservations

Status: verified (all three phases)

## Target
- Offline-capable inventory reservation app: Python 3, SQLite, and a local web interface
  in plain HTML, CSS and JavaScript.
- Phase 1: server only, checked with `python3 -m unittest`.
- Phase 2: dashboard with an offline queue, checked with `test_offline.cjs`.
- Phase 3: two-client conflict and server restart checks, with `test_two_clients.cjs`.

## Verification
Phase 1, passed with `python3 -m unittest` (11 tests, then 8 more full runs without a failure).
- Seed and stock endpoint: LAMP starts at 3 — `test_seed_stock`
- Stock update and saved result share one transaction — `test_success_updates_stock_and_saves_result`;
  `test_failed_save_rolls_back_stock` forces the save to fail and finds stock unchanged
- Same ID and payload returns the saved result — `test_replay_returns_saved_result`
- Same ID, different input returns 409 — `test_reused_id_with_different_input_conflicts`
- Invalid, unknown-SKU and insufficient-stock requests change nothing —
  `test_invalid_requests_leave_stock_unchanged`, `test_unknown_sku`, `test_insufficient_stock_is_not_saved`
- 16 requests over two servers on one file: one gets the last unit — `test_concurrent_requests_for_the_last_unit`
- 16 simultaneous duplicates apply once — `test_concurrent_duplicates_apply_once`
- Stock, replay and conflict survive a killed process and reopening — `test_state_survives_a_killed_process`
- The tests failed as they should with the transaction removed, with the commit placed
  before the save, and with reseeding on open.

Phase 2, passed with `node test_offline.cjs` in headless Google Chrome, in one scenario:
- Offline, two requests are saved with their operation IDs and shown as pending
- An offline reload keeps the page, both requests and their IDs. They stay pending
  through an automatic retry, and the server log shows no page or API request.
- Back online, the first reply is dropped after the server acted. The retry reuses the
  ID, the request becomes accepted, and stock drops once (3 to 1).
- The second request, for 5 units, becomes rejected. Results survive another reload.
- The scenario failed as it should with a new ID on retry, with offline requests marked
  accepted, and without the service worker.
- `server.py` changed to serve the page, so `python3 -m unittest` was rerun: 12 passed,
  including the new `test_pages`.

Phase 3, passed 4 of 4 runs with `node test_two_clients.cjs` in headless Google Chrome:
- New database with 3 LAMP. Two isolated contexts go offline and queue 2 units each. A's
  queue survives an offline reload, and the server log shows nothing got through.
- After both reconnect: one accepted, one rejected for insufficient stock, stock 1
- Replaying the accepted request returns the identical body, before and after restarting
  the server on the same file. Stock stays 1 and the database holds one operation.
- The scenario failed as it should with reseeding on open and with saved IDs ignored.
- Files from Phases 1 and 2 are unchanged. Their tests were rerun and passed.
- Evidence: `screenshots/two-clients-offline.png`, `screenshots/two-clients-synced.png`

Not tested:
- Client B winning (A won all 4 runs)
- A server restart while requests are still queued in a browser
- Real network loss (Playwright's offline mode was used), other browsers, phones
- The manual steps in `README.md`, by hand in a visible browser

Dependencies: the files below, Python 3.9.6, SQLite 3.54.0, macOS. For the browser test:
Node 24.13.1, Playwright 1.66.0-alpha-2026-12-10 from the npx cache (via `NODE_PATH`), and
Google Chrome 159 (`BROWSER_CHANNEL=chrome`).

Recorded state: base revision 13eba9a, this folder untracked. SHA-256:
- `server.py` de089e2dc06f666b86e95e17bd51cc4303f329b56ab10c19a56d3f424b58933e
- `test_server.py` ae9e0fb009418576cc96661437d22f9ee62e3f78131475064c07ebc8fb91b389
- `test_offline.cjs` a779d74d18a0dd838766fd97d4cfe7febbe38fff553e709da8f345e8f719da49
- `web/index.html` 2e161a1d2c0f51e942950875a546675510ae723cfd5c55393ddb88f7ea602b73
- `web/style.css` 0395e073d78d37a40ed8cbc710f0a5490961db5f7e130132a1235187a53a1920
- `web/app.js` 6835e62128d6102b5b5fda3dfda765ed38ae5d8f60de53526b38447371c497d7
- `web/sw.js` 968017d40d780345c6d74562cfa99698436259782fe815a21936ef5e9662f2a7
- `test_two_clients.cjs` 6c075ebe11a7452d52bee5e8bb64318f53ce1fa7a536f2c93b4c1c74bbae7af9

## Decisions and current work
- `BEGIN IMMEDIATE` takes the write lock before any read, so it also holds across processes.
- Only successes are saved. A failed ID can be retried and may then succeed.
- The ID is checked before the SKU and stock, so a used ID with different input is always
  `operation_conflict`.
- Both kinds of 409 differ by `error.code`. `remaining` in a replay is the original value.
- Only `application/json` is accepted, and there are no CORS headers, so other sites
  cannot reserve stock from a browser.
- API details are in `README.md`.
- Each request has its own `localStorage` key, written before the first send. If it cannot
  be saved, it is not sent.
- Timeouts, 5xx and unreadable replies leave a request pending. Only a 200 with the same
  ID accepts it, and only a 4xx with an error code rejects it. Rejected is final.
- Requests go out oldest first, one tab at a time (Web Locks), retried every 5 seconds.
- `web/sw.js` caches only the page files and never handles `/api`.
- Playwright's offline mode does not cover Chrome's own update check for `/sw.js`, so the
  test ignores that one request in the server log.

## Next action
- None for the requested phases. The gaps above are optional follow-ups.
