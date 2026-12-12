# Allowance monitoring: tokens left and usage per model, in L.E.O and L.E.O.C.O.D.E

Date: 2026-12-10 · Status: proposed · Source: `docs/qa/design-review-2026-12-10.md`, Part 5

## 1. Problem

L.E.O.'s promise is "the cheapest of your models that can do it well". Most users run on free tiers and subscriptions that
stop answering when a daily or per-minute limit is reached. Today neither app tells them **how much is left, per model**,
before that happens:

- The web app shows only what was **used** (tokens, calls, cost, context). Nothing says how much is **left**.
- When a model hits its limit, the router quietly moves to the next one. The user sees a slower or weaker answer and no reason.
- leocode shows what is left for two providers only (the ChatGPT/Codex quota and an OpenRouter free-request estimate), and
  only inside `/models`. The status bar, where users look while a tree of agents runs, shows nothing.
- The OpenRouter estimate counts this device only, so it is wrong as soon as a second device or the web app uses the same key.
- Providers send the remaining requests and tokens with every response, but L.E.O. does not read those headers. It learns
  a limit only after a 429.
- There is no daily history, so nobody can see a trend or plan around a reset.

## 2. Goals and non-goals

**Goals**

1. For every connected model, both apps show **used**, **left** (when it can be known), **when it resets**, and **how sure we are**.
2. One source of truth on the server, so the web app and leocode show the same numbers for the same account.
3. The user always learns **why** a model was skipped or a tree went solo, while it happens.
4. While a run is going, users see its budget (calls, tokens, cost, time) count down.
5. Usage history per model: today, 7 days and 30 days.

**Non-goals (for this spec)**

- Changing routing policy. The router keeps its rules. It only reports its decisions better. (Section 12 discusses optional
  "prefer the model with more left".)
- Billing integration or payments. We show the balances providers report; we never top up.
- Per-team or per-organisation quotas.

## 3. Current state (verified in the code)

| Signal | Collected in | Web | leocode |
|---|---|---|---|
| Tokens, calls, cost per call | `store.calls` (server and each device's local store) | Usage page, per-chat panel | `/usage`, `/cost`: **this device only** |
| leocode totals on the server | `POST /api/cli/usage` → `cli_usage` table (`store.add_cli_usage`) | A separate "L.E.O.C.O.D.E" table on the usage page, **not merged** into the per-model figures | Not read back |
| Context used per chat | call ledger | Context meter | `/context` |
| Learned limit after a 429 | `providers.shared_reset`, `store.note_quota` → `quotas` (`name`, `request_limit`, `reset_at`) | **No** | `/models` ("Free models rate limited · retry …") |
| Requests since a time, per model set | `store.requests_since` | **No** | `/models` (OpenRouter "~N/M requests left · device estimate") |
| Codex quota (% left per window) | `NineRouter.codex_quota()` | **No** (only in `GET /api/cli/sync`) | `/models`, as "as of HH:MM" |
| Requests left for a tree | `tree.requests_left()` | No | Only a `warning` event once the tree has already gone solo |
| Provider rate-limit headers | **Not read** (only `x-ratelimit-reset` and `retry-after`) | No | No |
| Paid balance / key limit | **Not collected** | No | No |
| Live run budget | orchestrator limits | Only after the run | Only in the footer after the run |
| Usage over time | timestamps exist | No | No |

## 4. Concepts and vocabulary

- **Model**: one connection (provider + model id), as today.
- **Quota group**: models that share one limit. This already exists as `providers.quota_group()`: for example every
  `:free` model on one OpenRouter key is `openrouter.ai:free`, and a router prefix like `cx/` is one signed-in account.
  A model with no shared group is its own group.
- **Allowance**: what is known about one limit of one quota group: unit, window, used, limit, left, reset time, source and
  freshness. A group can have several allowances (for example requests per minute **and** tokens per day).
- **Source**: where the number comes from, in order of trust:
  1. `provider`: read from a provider balance or quota API (Codex quota, OpenRouter key endpoint).
  2. `headers`: read from the rate-limit headers of the latest response.
  3. `learned`: learned from a 429 (the limit and when it lifts).
  4. `counted`: our own ledger counted against a known or learned limit.
  5. `unknown`: we have nothing; we say so.
- **State**: `ok` (more than 20% left), `low` (20% or less), `blocked` (zero left, or blocked until `resets_at`),
  `unknown`, and `unlimited` (local models).

User-facing words: **"left"**, **"used"**, **"resets"**, **"about"** (for counted values, written with `~`), **"not reported"**
(for unknown). Never "quota group", "reserved" or "uncertain" in the main UI; those belong in tooltips and on the usage page.

## 5. Data model

### 5.1 New table `allowances` (server and device stores)

| Column | Type | Notes |
|---|---|---|
| `user_id` | String(36) | Owner. Every query is filtered by it. |
| `scope` | String(200) | Quota group name (`providers.quota_group(c)`) or `model:<connection id>` when there is no group. |
| `unit` | String(16) | `requests` · `tokens` · `input_tokens` · `output_tokens` · `percent` · `dollars` |
| `window` | String(32) | `minute` · `hour` · `5h` · `day` · `week` · `month` · `key` (lifetime of a key) · `unknown` |
| `used` | Float, null | |
| `limit` | Float, null | |
| `left` | Float, null | Stored when the source gives it directly; otherwise `limit - used`. |
| `resets_at` | Float, null | Unix time. |
| `source` | String(16) | `provider` · `headers` · `learned` · `counted` |
| `as_of` | Float | When it was observed. |
| `device_id` | String(36), null | Set when a leocode device reported it. |

Primary key: (`user_id`, `scope`, `unit`, `window`). The newest observation with the most trusted source wins (Section 7).

The existing `quotas` table stays. `note_quota` also writes a `learned` allowance, so old code keeps working during the
migration.

### 5.2 New table `usage_daily` (server)

One row per (`user_id`, `day` in UTC, `model`, `connection`, `origin`), where `origin` is `web` or `cli:<device id>`.
Columns: `calls`, `failed`, `input_tokens`, `output_tokens`, `cost`, `estimated`. It is filled when a call is recorded on the
server, and when `POST /api/cli/usage` receives entries (bucketed by their `at`). A one-off migration fills it from `calls`
and `cli_usage`.

This gives fast Today / 7 d / 30 d views and charts without scanning the ledger, and it is how web and leocode usage get
**merged per model** instead of shown in two separate tables.

## 6. Collecting the numbers

### 6.1 Rate-limit headers (new; the main fix for "we only learn after a 429")

Add `providers.read_limits(response, provider) -> list[Allowance]`, called for **every** response, successful or not, in
the same place `shared_reset` is used today. It stores only numbers, never header values that could contain anything else.

| Provider family | Headers read |
|---|---|
| OpenAI and OpenAI-compatible (Groq, Together, DeepSeek, …) | `x-ratelimit-limit-requests`, `x-ratelimit-remaining-requests`, `x-ratelimit-reset-requests`, and the same three for `-tokens`. Reset values are durations such as `1s` or `6m0s`. |
| Anthropic | `anthropic-ratelimit-requests-limit` / `-remaining` / `-reset`, and the same for `-tokens`, `-input-tokens` and `-output-tokens`. Reset values are RFC 3339 times. |
| IETF draft style (some gateways) | `ratelimit-limit`, `ratelimit-remaining`, `ratelimit-reset` |
| Google Gemini (OpenAI-compatible endpoint) | No remaining headers. On a 429, read the quota id from the error body (per day or per minute, per model) and record a `learned` allowance. |
| Local servers (Ollama, LM Studio, vLLM without a gateway) | None. Shown as `unlimited`. |

The window comes from the provider family: for OpenAI the request limit window is per minute (per day on some free tiers,
for example Groq), so the parser records the window that the provider documents. When the window cannot be known, store
`unknown` and show only "N left · resets in 40 s".

Headers are parsed in `backend/providers.py`, which leocode also runs for its direct connections. So both the server and
every device collect them without new code in `leo_cli`.

The relay (`/api/cli/relay/…` in `api.py`) passes responses through from the user's 9Router. It must also call
`read_limits` on the upstream response before it streams it on, because those calls never reach the server's
`providers.py`.

### 6.2 Provider balance APIs (new)

- **OpenRouter**: `GET /api/v1/key` with the user's key. Store `usage` and `limit` (dollars, window `key`) and, when it is a
  free-tier key, a `requests`/`day` allowance for `:free` models. The free-model daily limit depends on whether the account
  has bought credits; take it from the key response when present, otherwise from a constant that is easy to update, and
  mark it `counted`. Check OpenRouter's current documentation when implementing.
- **ChatGPT (Codex) via 9Router**: keep `NineRouter.codex_quota()`. Store each window as a `percent` allowance with source
  `provider`.
- Other providers with a balance endpoint can be added behind the same interface:
  `async def balance(connection) -> list[Allowance]`.

Balances are fetched at most every 5 minutes per key, when the allowances endpoint is read and the cached value is older
than that, and right after a 429. Never once per chat message.

### 6.3 Learned and counted (existing, reused)

- `note_quota` on a 429 also writes a `learned` allowance with `left = 0` and `resets_at`.
- When a limit is known (from any source) but the latest exact value is older than its window, `left` is
  `limit - requests_since(window start)` with source `counted`. The count now includes **all origins**: server calls plus
  leocode calls from `usage_daily` (Section 5.2), not only this device.

### 6.4 leocode devices

- A device's local store collects allowances from headers the same way (Section 6.1).
- `POST /api/cli/usage` gets an optional `allowances` list (same fields as the table, without `user_id`). The server keeps
  an observation only if it is newer than the one it has, and sets `device_id`.
- `GET /api/cli/sync` returns `allowances` (the server's merged view) in place of the Codex-only `codex_quota`. Keep
  `codex_quota` for one release so older devices still work.
- Uploads keep their current timing (pending usage is sent with sync). Also send right after a 429, so other devices learn
  about a block quickly.

## 7. Merging and states

For each (`scope`, `unit`, `window`):

1. Take the newest observation from the most trusted source that is still **fresh**. Fresh means `as_of` is after the start
   of the current window. If `resets_at` has passed, a `learned` block is dropped.
2. If nothing is fresh, fall back to `counted` against the last known limit.
3. Otherwise the state is `unknown`.

State per allowance: `blocked` if `left <= 0` or a `learned` block is in force; `low` if `left / limit <= 0.20`; otherwise
`ok`. The state of a **model** is the worst state of its allowances. That is the number the compact UI shows (one bar per
model), with the others available on hover or in a detail view.

`percent` allowances (Codex) use `left` as a percentage directly.

## 8. API

### 8.1 `GET /api/allowances`

Signed-in user (web session or device token). Response:

```json
{
  "as_of": 1765360000,
  "groups": [
    {
      "scope": "openrouter.ai:free",
      "label": "OpenRouter · free models",
      "models": ["laguna-s-2.1:free", "nemotron-3-ultra:free"],
      "state": "low",
      "allowances": [
        {"unit": "requests", "window": "day", "used": 41, "limit": 50, "left": 9,
         "resets_at": 1765411200, "source": "counted", "as_of": 1765359990}
      ]
    },
    {
      "scope": "9router:cx",
      "label": "ChatGPT (Codex)",
      "models": ["cx/gpt-5-codex"],
      "state": "ok",
      "allowances": [
        {"unit": "percent", "window": "5h", "left": 72, "resets_at": 1765371000, "source": "provider", "as_of": 1765359000},
        {"unit": "percent", "window": "week", "left": 40, "resets_at": 1765800000, "source": "provider", "as_of": 1765359000}
      ]
    },
    {"scope": "model:ollama-qwen", "label": "Ollama · qwen3", "models": ["qwen3"], "state": "unlimited", "allowances": []}
  ]
}
```

Groups are sorted with the most urgent first: `blocked`, `low`, `ok`, `unknown`, `unlimited`.

### 8.2 `GET /api/usage` additions

- `range=today|7d|30d|all` (default `30d`).
- `models[]` merges web and leocode usage per model, with `by_origin: {web: {...}, cli: {...}}`.
- `daily[]`: `{day, model, calls, failed, input_tokens, output_tokens, cost}` from `usage_daily`, for charts.
- The separate `cli` table stays as an "Origins" breakdown and is no longer the only place leocode usage appears.

### 8.3 Run events

| Event | When | Data |
|---|---|---|
| `quota` | A model is skipped or blocked by a limit, or falls to `low` during a run | `{scope, model, state, left, unit, window, resets_at, reason}` (reason: `limit_reached`, `rate_limited`, `low`) |
| `budget` | After each model call | `{calls: [used, max], tokens: [used, max], cost: [used, max], seconds: [used, max]}` |

The existing tree warning "About N requests are left today…" becomes a `quota` event plus the existing message, so both
apps can show it with the same component.

## 9. L.E.O web UI

All new components use the existing meter visuals (`.meter`, `.level-meter`) and the state colours `--lv-comfortable`,
`--lv-high` and `--lv-limit`, **plus** a word or glyph, so state never depends on colour alone.

### 9.1 Composer allowance chip

- Placed after the mode select. It shows the model Auto expects to use first, or "Auto" if no single model is likely, and a
  12 px ring filled to the share left.
- Tooltip and tap popover: "gemini-2.5-flash · 182 of 250 requests left today · resets 07:00 · from Google's 429 (about)".
- `low`: amber ring and the label "9 left". `blocked`: red ring and "Blocked until 07:00 · Auto will use another model".
- Hidden when every enabled model is `unlimited` or `unknown`.

### 9.2 Settings → Models

- Each provider card header gets its group allowances as bars:
  `████████░░  9 of 50 requests left today · resets 07:00 · about`.
- Each model row gets a small state dot with text (`ok`, `low`, `blocked until 07:00`, `not reported`).
- A "Refresh" action re-reads balances (it obeys the 5-minute cache unless forced).

### 9.3 Usage page

1. **New top section "Allowances"**: one card per group, most urgent first. Each card shows bars per allowance, reset time,
   source ("reported by OpenRouter", "from response headers", "about: counted by L.E.O."), and "as of 14:02".
2. **Range switch** (Today / 7 days / 30 days) above the existing tiles. Tiles, shares and tables follow the range.
3. **Daily chart**: stacked bars of tokens per day per model (top 5 models plus "other"), with a toggle for calls and cost.
   Use uPlot. The chart has a table alternative (the models table), and a text summary for screen readers.
4. The models table gets **Left** and **Origin** columns (web, leocode, both).

### 9.4 Chat and run panel

- While running: "Budget · 3 of 8 calls · 12K of 200K tokens · $0.01 of $0.50 · 0:42 of 10:00". Each figure turns amber at
  80% and red at 100%.
- A `quota` event adds one muted line to the run activity and a compact note under the answer:
  "Laguna S 2.1 skipped: daily limit reached, back at 07:00".
- The final answer metadata keeps "Auto → reviewed · coding · 4 calls", and adds "· 1 model skipped (limit)" when relevant.

### 9.5 Alerts

- A non-modal banner above the composer when a model the user picked, or the model Auto prefers, is `low` (once per reset
  window), or when a whole provider is `blocked`. It has "View allowances" and "Dismiss".
- No sound and no modal. Respect `prefers-reduced-motion`.

### 9.6 Accessibility

- Bars use `role="meter"` with `aria-valuenow`, `aria-valuemin`, `aria-valuemax` and an `aria-valuetext` such as
  "9 of 50 requests left today".
- State changes during a run are announced once through a `role="status"` node, not on every event.
- Text is at least 12 px. Contrast fixes from the review (W1, W2) apply.

## 10. L.E.O.C.O.D.E UI

### 10.1 Status bar

- While a task runs, show one chip for the root model's group, after the session list and before the mode:
  `◆ 41/50 req` (`tb.ok`), `◆ 9/50 req` (`tb.autorun`, low), `◆ blocked 07:00` (`tb.error`).
  Percent allowances show as `◆ 72% 5h`.
- When the bar is too narrow, `fit()` drops this chip first.
- With the `mono` theme it is plain text with `!` for low and `×` for blocked.

### 10.2 `/models`

- `ModelList.quota_lines()` becomes generic: it renders every allowance from the synced `allowances` with the existing
  `allowance()` bar, for every provider, not only "ChatGPT (Codex)" and "OpenRouter".
- Counted values are prefixed with `~`. Unknown shows "limits not reported". Local shows "local · no limit".
- The words "device estimate" go away, because the numbers now come from the server's merged view. When the device is
  offline, it falls back to its local allowances and says "offline · this device only".

### 10.3 `/usage`

- Default: account totals from the server (web plus all devices), per model, for `today`. `/usage 7d`, `/usage 30d`,
  `/usage device` (this device only, the current behaviour).
- Each model line gets its state and left: `gemini-2.5-flash  47.7K tok · 12 calls · ok 182 left`.

### 10.4 Before and during a tree

- Before the root delegates, if the models it may use have fewer requests left than a tree needs
  (`QUOTA_FOR_A_TREE`), print one line **before** starting:
  `! About 12 requests left today on free models; a tree needs about 15. Working alone.`
  This is the same decision as now, moved before the work and shown as a `quota` event.
- A tree box's numbers line can show its model's allowance when it is low:
  `1.1K · 3 calls · ! 4 req left`.
- A `quota` event during a run prints one muted line with the warn glyph:
  `! laguna-s-2.1 skipped: daily limit, back 07:00`.

### 10.5 Live budget

The footer that today appears after a run (`done · 14 calls · ~5.3K tokens · $0 · 33s`) also appears live in the status
bar's activity line while the run goes, using the `budget` event: `3/8 calls · 12K/200K tok · $0.01/$0.50`.

## 11. Copy guide

| Situation | Text |
|---|---|
| Exact | "182 of 250 requests left today · resets 07:00" |
| Counted | "about 9 of 50 left today" (with a `~` in compact places) |
| Percent window | "72% left in this 5-hour window · resets 15:30" |
| Blocked | "Limit reached · back at 07:00" |
| Unknown | "This provider does not report limits" |
| Local | "Runs on this computer · no limit" |
| Skipped | "Laguna S 2.1 skipped: daily limit reached, back at 07:00" |
| Paid key | "$3.10 of $10.00 used on this key" |

Times are shown in the user's local time zone. Windows that reset at UTC midnight say so in the tooltip
("resets at 00:00 UTC, 07:00 your time").

## 12. Routing (optional, behind a setting)

Off by default. When "Spread load across free models" is on, Auto's ordering adds a light penalty for `low` models and skips
`blocked` ones (it already skips blocked groups), so the last requests of a nearly empty model are kept for tasks that
need it. This is a separate change with its own tests and is not required for the monitoring work.

## 13. Privacy and security

- Only numbers and timestamps are stored. Raw headers are never stored or logged, and error bodies are already reduced to
  short hints (`providers.py`, "never echoes request headers or keys").
- Balance calls use the user's own key, from the server for server connections and never from the browser.
- Allowances are per user. Devices report only their user's allowances, and the server ignores scopes the user has no
  connection for.
- `usage_daily` contains model names and totals only, the same as `cli_usage` today. No prompts or code.

## 14. Testing

- **Unit (backend)**
  - `read_limits` for each header family, including duration (`6m0s`), RFC 3339 and epoch reset formats, and missing or
    garbage values.
  - Merging rules (Section 7): freshness, the order of trust, expiry of learned blocks, the counted fallback.
  - `usage_daily` bucketing at UTC midnight, and merging web with leocode entries.
  - `POST /api/cli/usage` with `allowances`: newer wins, older is ignored, unknown scopes are ignored.
- **Mock provider** (`tests/mock_provider.py`): options to send OpenAI-style and Anthropic-style headers, to count down, and
  to answer 429 with a reset time. Add an end-to-end test: a run that exhausts model A is routed to B, emits a `quota`
  event, and `GET /api/allowances` shows A as `blocked`.
- **Web**: Playwright checks of the usage page "Allowances" section, the composer chip states and the run budget line,
  plus `@axe-core/playwright` for the meters.
- **leocode**: snapshot tests (syrupy, `Console(record=True).export_text()`) of `/models`, `/usage`, the status-bar chip at
  several widths, and the pre-tree line, in the `dark` and `mono` themes.
- **Compatibility**: an old leocode (expects `codex_quota`) against a new server, and a new leocode against an old server
  (no `allowances`: falls back to the current behaviour).

## 15. Rollout

| Phase | Scope | Done when |
|---|---|---|
| 1. Collect | `read_limits` (server, devices, relay), `allowances` table, OpenRouter key balance, Codex as allowances, `GET /api/allowances` | API returns correct groups against the mock provider and real OpenRouter and Codex accounts |
| 2. Explain | `quota` and `budget` events; skipped-model notes in web and leocode; pre-tree line | A run that hits a limit tells the user which model was skipped and when it comes back, in both apps |
| 3. Show | Settings → Models bars, usage page "Allowances", composer chip, leocode `/models` and status-bar chip | A user can see "left" for every connected model without opening a terminal or the database |
| 4. One account | `usage_daily`, merged per-model usage, leocode `/usage` account totals, `allowances` in sync and upload | The web usage page and leocode `/usage today` show the same totals for the same model |
| 5. History | Range switch, daily chart (uPlot), Left and Origin columns | Today / 7 d / 30 d work on the web and in leocode |

Each phase can ship on its own. Phase 2 needs phase 1. Phases 3–5 can be done in parallel after phase 1.

## 16. Open questions

1. Should the composer chip show the expected model when Auto has not chosen yet, or only after the first run in a chat?
   Proposal: show "Auto" with the worst state among the likely candidates.
2. How long should a per-minute allowance stay visible after the minute passes? Proposal: hide minute windows unless they
   are `blocked` or were observed in the last 2 minutes.
3. Does 9Router expose remaining limits for other signed-in accounts (Copilot, Claude)? If it does, add them as `provider`
   allowances through the same interface.
4. Should devices that are offline for a long time keep their last allowances on the server? Proposal: drop device-reported
   observations after one window has passed.
