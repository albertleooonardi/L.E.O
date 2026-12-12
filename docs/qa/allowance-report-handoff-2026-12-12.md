# Handoff: why the provider limits (allowance) report is empty

Written 2026-12-12. For a new session picking this task up cold.

## Goal

The allowance report shows each provider's limits: requests or tokens left, dollars, percent, and when each resets. For this user's setup it shows nothing. Every group is `unknown`, with no readings at all.

1. Confirm why no readings are being saved.
2. Fix it so models sent through 9Router still get readings.
3. Show the fix working live in the web **Usage** page and in leocode `/models` and `/usage`.

## How the report works

| Piece | Where |
|---|---|
| Endpoint | `GET /api/allowances[?force=true]`, `backend/api.py:942`. It runs `BalanceReader.refresh` first, then builds the report. `force` skips the 5-minute balance cache. |
| Report builder | `Store.allowance_report`, `backend/store.py:540` |
| Storage | `allowances` table, `backend/store.py:100`. Its key is (user, scope, unit, window, source). |
| Freshness, ranking, states | `backend/allowances.py` (`fresh`, `state`, `display_row`) |
| Grouping | `quota_group` and `allowance_scope`, `backend/providers.py:32-43`. Every `:free` model on one host is `host:free`. Models with the same prefix on one host are `host:<prefix>`. Any other model is `model:<id>`. |
| Web view | `frontend/src/pages/usage.astro` (Allowances section), `frontend/src/scripts/usage.ts`, `frontend/src/scripts/allowances.ts` |
| CLI view | `/models` and `/usage` (`leo-cli/leo_cli/ui.py:796`, `:843`), `models_table` (`leo-cli/leo_cli/render.py:467`). Server readings are synced to the CLI through `leo-cli/leo_cli/account.py:469-510`. |

Readings come from four sources. The first is the most trusted (`SOURCE_RANK`):

1. **`provider`** (`backend/allowance_balances.py`):
   - OpenRouter `GET /api/v1/key`. Only runs when the connection's host is `openrouter.ai` (lines 19 and 102).
   - The Codex quota through `NineRouter.codex_quota()`. Only for `cx/` models behind the router.
2. **`headers`**: `read_limits` (`backend/providers.py:73`) reads `x-ratelimit-*`, `anthropic-ratelimit-*` and `ratelimit-*` headers. It is called:
   - from the orchestrator (`observe_limits`, `backend/orchestrator.py:151`)
   - from the CLI relay (`backend/api.py:1108`) on every POST
3. **`learned`**: from a 429.
   - Gemini `quotaId` parsing only runs when the host is `generativelanguage.googleapis.com` (`backend/providers.py:97`).
   - Otherwise the orchestrator saves a generic `requests/unknown` reading with 0 left (`backend/orchestrator.py:492`).
4. **`counted`**: the fallback. It takes the last known request limit (per minute, hour or day) and counts the user's own calls against it.

States: `blocked` (0 left), `low` (20% or less), `ok`, `unknown` (no current reading) and `unlimited` (local models only).

## What was found (2026-12-12)

- The dev server is `python -m backend.dev` on :8000, with `LEO_DATA_DIR=.leo-fresh`. Its database is `.leo-fresh/leo.db`, **not** `.leo/leo.db`. That older database has no `allowances` table.
- `.leo-fresh/leo.db` has **0 rows in `allowances`**. The report for user `albertleonardi`:
  ```
  [unknown] 127.0.0.1:49877:free    (4 OpenRouter :free models)
  [unknown] 127.0.0.1:49877:gemini  (3 Gemini models)
  ```
- The legacy `quotas` table has one row for `127.0.0.1:49877:free`, with no limit. It expired on 2026-12-04.
- The CLI's database (`~/.config/leo-cli/leo.db`) has no readings either. Its groups are `localhost:8000:free` and `localhost:8000:gemini`, because the CLI sends its models through the server.
- All models go through **9Router at `127.0.0.1:49877`**.

## Leading hypothesis (not yet confirmed)

Two of the reading sources check the connection's hostname. Behind 9Router the hostname is `127.0.0.1`, so they never run:

- The OpenRouter balance check needs `openrouter.ai`.
- Gemini 429 parsing needs `generativelanguage.googleapis.com`.

That leaves headers and generic 429s. Headers count only if 9Router passes the upstream `x-ratelimit-*` headers on, and that is **unverified**. A generic 429 reading only lasts until its reset, so it is gone by now.

Also check that a reading saved under the router scope (`127.0.0.1:49877:free`) matches the scope the report groups by. `allowance_scope` can be overridden by a connection's `allowance_scope` field.

## Next steps

1. **Check whether 9Router passes the headers on.** Send one chat completion to a `:free` model through `127.0.0.1:49877` and compare its response headers with the same call made straight to `openrouter.ai`. This uses part of the daily free quota (about 50 requests a day across all `:free` models), so send 1–2 requests, not a loop. Read the router password from `store.get_router(uid)`. Never print it.
2. **Find the real provider behind each router model.** Look at how `ninerouter.py` maps prefixes (`openrouter/`, `gemini/`, `cx/`) to providers. Then decide on one of these:
   - Have `allowance_balances.balance` and the Gemini branch of `read_limits` find the real provider from the model prefix when `base_url` points at the router.
   - Or read balances through the router (does it expose a key or usage endpoint, as it does for Codex?).
   Do not trust the OpenRouter key that the router holds without checking how it is stored.
3. Write tests first (TDD). Add router-routed cases next to the current ones in `tests/test_allowances.py`, `tests/test_providers.py` and `tests/test_ninerouter.py`. Regular tests must use mocks and never call live providers.
4. Check it live:
   - `GET /api/allowances?force=true` returns groups that are not `unknown`.
   - The **Usage** page shows the cards.
   - leocode `/sync`, then `/models` and `/usage`, show the same readings.

## Tools

- Print the report for every user in a data folder:
  `.venv/bin/python <script> /Users/leonardi/Documents/Project/L.E.O/.leo-fresh`
  The script was written in the scratchpad of the 2026-12-12 session. If it's gone, rewrite it: open a `Store(Config(data_dir=…, database_url="sqlite:///…/leo.db"), encryption_key=None, legacy_local_quotas=True)`, then call `allowance_report(user_id)` for each row of `users`.
- Raw rows: `sqlite3 -readonly .leo-fresh/leo.db "select * from allowances"`

## Constraints

- Branch `personal-install-extras` has many uncommitted changes. Don't commit or reset anything unless asked.
- Keep test data in `.leo-bench/`, which is git-ignored. The scratchpad gets wiped.
- Never print API keys, the router password or device tokens.
