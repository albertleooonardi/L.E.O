# Allowance report behind 9Router: findings and fix (2026-12-12)

Continues `allowance-report-handoff-2026-12-12.md`. Nothing was committed (the branch has many uncommitted changes).

## 1. Why no readings were saved

The hostname hypothesis was only part of it. A prior change (uncommitted) already added `upstream_host()` so header parsing and Gemini 429 parsing look at the model prefix. Live probes of the user's 9Router (`127.0.0.1:49877`) showed three more causes:

| Probe | Result |
|---|---|
| 1 chat call to `openrouter/liquid/lfm-3-1.7b:free` | HTTP 200. The router returns only `access-control-allow-origin, cache-control, connection, content-type, date, transfer-encoding, vary`. **No `x-ratelimit-*` headers**, so the `headers` source can never fire. A direct OpenRouter call was not made: the OpenRouter key lives only inside the router. |
| 1 chat call to `gemini/gemini-3.5-flash` | The upstream 429 comes back as **HTTP 503**. The Gemini body is quoted as an escaped string inside `error.message` (`[gemini/gemini-3.5-flash] [429]: {...}`). `read_limits` and `check_status` only looked at the status code, so the 429 was never recognised (no `learned` reading, no 429 handling). |
| Real Gemini `quotaId` | `GenerateRequestsPerDayPerProjectPerModel-FreeTier`. The regex `[A-Za-z0-9_]+` stopped at the hyphen, so even a direct, unwrapped Gemini free-tier 429 produced no reading. |
| `GET /api/providers` on the router | Connections have no `apiKey` field. `GET /api/usage/<id>` for OpenRouter and Gemini answers "Usage not available". The key L.E.O. stores per model is the router's own key (one distinct key for all 7 models), not an OpenRouter key. |

Conclusion: balance reads (`openrouter.ai/api/v1/key`) cannot work through the router, and headers are stripped. The only signal that reaches L.E.O. is the error body of a limited call.

## 2. Fix

- `backend/providers.py`
  - New `router_error(response)`: reads `[prefix/model] [NNN]: body` from a router error and returns the upstream status and body.
  - `read_limits`: uses that status/body for the Gemini 429 branch; the quota-id regex accepts hyphens; the cap falls back to `limit: N` in the message (here 20). It no longer touches `response.text` on a successful streamed response.
  - `check_status`: a router-wrapped upstream 429 is handled as HTTP 429 (retryable, `retry_after`, orchestrator "throttled" path saves a reading and emits the quota notice).
- `backend/api.py` (CLI relay): reads the body of any failed POST (was only 429), so a wrapped 503 is parsed.
- Tests (written first, failed before the change): `tests/test_allowances.py` (wrapped Gemini 429 gives `learned/day/requests/left 0/limit 20`; wrapped non-429 gives none) and `tests/test_providers.py` (wrapped 429 is `HTTP 429`, retryable, retry-after 12). All mocked.

Not done, by design: OpenRouter and Gemini balances stay unreadable behind the router, so those groups show a reading only after a limit is hit (`learned`), not before. Showing remaining quota earlier would need the user's own OpenRouter key stored in L.E.O. (a product decision) or 9Router exposing usage for API-key providers.

## 3. Verification

- Full suite: `.venv/bin/python -m pytest tests -q`: **538 passed, 47 skipped, 0 failed** (run after the last edit).
- Live, with the real call path (`providers.stream` with `on_limits`, one more call to the Gemini model through the router):
  ```
  127.0.0.1:49877:gemini | requests | day | learned | limit 20 | left 0 | resets 2026-12-13 00:00 UTC (Pacific midnight)
  ```
  Before: 0 rows in `allowances`, every group `unknown`.
- `Store.allowance_report`: both groups are now `blocked` (OpenRouter `:free` group from a router-level shared-limit 0 reading already written by the running server; Gemini group from the new reading).
- Web API: `GET /api/allowances?force=true` on :8000 returned 200 with the same two `blocked` groups (Gemini 0/20, resets 2026-12-13). `/usage/` returns 200.
- leocode: `Account.sync()` (what `/sync` runs) then the `/models` table renders:
  `Google Gemini  9Router · 4 models` with `0/20 requests left · resets 15:00` and `OpenRouter  9Router · 4 models` with `0 requests left · resets 16:46`.

## 4. Not verified

- A browser screenshot of the Usage page and an interactive leocode session: the web login needs the user's password (I did not create credentials), so the page was checked through its API (`/api/allowances`) and the page route status only. The CLI table was rendered by calling the same `models_table` that `/models` uses.
- The running dev server was not restarted; the new parsing runs in the code path I invoked directly. Restart `python -m backend.dev` for the server to use it.

## Side effects

- 1 OpenRouter `:free` call and 3 Gemini calls (all answered 503 wrapping a 429) went through the router; the Gemini free tier was already at its daily cap.
- Probe scripts are in `.leo-bench/allow/` (git-ignored). No keys or passwords were printed. A 10-minute web session was created and deleted for the API check.
