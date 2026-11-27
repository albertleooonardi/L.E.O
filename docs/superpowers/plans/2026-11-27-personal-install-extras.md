# Personal Install Extras Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After `./start.sh` on a fresh clone, web search works with no settings, the agent has a safe built-in browser connector, and Settings → Connectors offers one-click suggested services.

**Architecture:** `setup.sh` installs a pinned SearXNG (uv) and a pinned Playwright MCP (npm); `start.sh` runs both plus L.E.O.'s egress proxy in a public-addresses-only "any host" mode in front of the browser, and exports their addresses to the app. The app uses the SearXNG address as the default search URL, shows the browser as a built-in connector whose MCP session lives for a whole chat run or CLI process, and serves a static catalog of suggested connectors.

**Tech Stack:** Python 3.12 / FastAPI / SQLAlchemy (backend), Astro + TypeScript (frontend), bash (setup/start), uv, npm, SearXNG, `@playwright/mcp` 0.0.86, pytest.

**Spec:** `docs/superpowers/specs/2026-11-27-personal-install-extras-design.md`

## Global Constraints

- Work on branch `personal-install-extras`, never on `main`.
- Skip switches: `LEO_SEARCH=0` skips SearXNG, `LEO_BROWSER=0` skips the browser, in both `setup.sh` and `start.sh`.
- A failed download or start of SearXNG or the browser prints a warning and continues; it never fails `setup.sh` or `start.sh`.
- Ports: `LEO_SEARCH_PORT` default `8888`, `LEO_BROWSER_PORT` default `8931`, `LEO_BROWSER_PROXY_PORT` default `8932`; all bound to `127.0.0.1`.
- SearXNG runs under Python 3.12 from `deploy/searxng/runtime/` (git- and docker-ignored); its AGPL code is downloaded, never committed.
- `@playwright/mcp` pinned to exactly `0.0.86` in `deploy/browser/package.json` with a committed lockfile; browser runtime in `deploy/browser/runtime/` (ignored).
- Playwright MCP always runs with `--headless --isolated --host 127.0.0.1` and `--proxy-server http://127.0.0.1:<LEO_BROWSER_PROXY_PORT>`.
- The browser connector is personal-install only; Docker Compose gets the catalog but not the browser.
- Catalog label copy for unverified entries is exactly `not tested yet`.
- Existing Node floor (22.23.4) and Python floor (3.11 for L.E.O. itself) are unchanged.

## Review Focus

1. Port 8888 is held by something that is not SearXNG → L.E.O. must not adopt it as the search address; search stays off with a clear message. (Task 2: `test_searxng_answers_rejects_a_non_searxng_server`)
2. A chat run navigates, then pauses for approval of a click → after approval the same page is still open. (Task 3: `test_waiting_run_keeps_its_browser_session`)
3. The browser was restarted while a pooled session id is still cached → the next call starts a fresh session instead of failing. (Task 3: `test_stale_session_is_replaced_once`)
4. `start.sh` skipped or failed to start the browser this time, but the built-in connector exists from an earlier launch → it is hidden from lists and runs, not shown as broken. (Task 5: `test_builtin_browser_hidden_without_browser_url`)
5. Two chats run at once on one install → they never share a browser context. (Task 3: `test_scopes_get_separate_sessions`)

---

### Task 0: Branch

- [ ] **Step 1: Create the branch**

Run: `git switch -c personal-install-extras`
Expected: `Switched to a new branch 'personal-install-extras'`

---

### Task 1: Built-in search address as the default

**Files:**
- Modify: `backend/config.py` (add field after `local_router_entry`)
- Modify: `backend/store.py:195-199` (`preferences`)
- Modify: `backend/api.py:630-632` (`read_settings`)
- Modify: `frontend/src/scripts/chat.ts:738` and the Web search block in `frontend/src/pages/index.astro:343`
- Test: `tests/test_search_default.py` (new)

**Interfaces:**
- Produces: `Config.default_search_url: str` (env `LEO_DEFAULT_SEARCH_URL`, default `""`, trailing `/` stripped).
- Produces: `Store.preferences(effective: bool = True) -> dict` — with `effective=True` an empty stored `search_url` is replaced by `config.default_search_url`; with `False` the stored value is returned unchanged.
- Produces: `GET /api/settings` → stored preferences (`effective=False`) plus key `default_search_url: str`.

- [ ] **Step 1: Write the failing tests**

```python
def test_empty_search_url_falls_back_to_the_builtin(store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    assert store.preferences()['search_url'] == 'http://127.0.0.1:8888'
    assert store.preferences(effective=False)['search_url'] == ''

def test_user_search_url_wins_and_clearing_returns_to_builtin(store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    prefs = store.preferences(effective=False)
    store.set_preferences({**prefs, 'search_url': 'http://search.example:8080'})
    assert store.preferences()['search_url'] == 'http://search.example:8080'
    store.set_preferences({**prefs, 'search_url': ''})
    assert store.preferences()['search_url'] == 'http://127.0.0.1:8888'

def test_settings_api_reports_default_without_saving_it(client, store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    body = client.get('/api/settings').json()
    assert body['search_url'] == '' and body['default_search_url'] == 'http://127.0.0.1:8888'
    body.pop('default_search_url')
    assert client.put('/api/settings', json=body).status_code == 200
    assert store.preferences(effective=False)['search_url'] == ''

def test_no_builtin_means_search_stays_off(store):
    assert store.preferences()['search_url'] == ''
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_search_default.py -q`
Expected: FAIL (`Config` has no `default_search_url`; `preferences()` takes no `effective`).

- [ ] **Step 3: Implement `Config.default_search_url`, `Store.preferences(effective=True)`, and `read_settings`**

`read_settings` returns `{**store.preferences(effective=False), "default_search_url": config.default_search_url}`. `default_search_url` is read-only: the frontend never sends it back on PUT.

- [ ] **Step 4: Frontend hint**

In `chat.ts`, when loading preferences set the `search-url` input's `placeholder` to `preferences.default_search_url || 'http://localhost:8888'`, and add a hint element under the field (id `search-url-hint`) that reads `Using the built-in search at <address>. Enter another address to use your own.` when the field is empty and a default exists; hidden otherwise. Add `default_search_url?: string` to the `Preferences` type. Do not include it in the object saved at `chat.ts:1376`.

- [ ] **Step 5: Run tests and frontend check**

Run: `uv run --frozen pytest tests/test_search_default.py -q && npm run check --prefix frontend`
Expected: 4 passed; Astro check 0 errors.

- [ ] **Step 6: Commit**

```bash
git add backend/config.py backend/store.py backend/api.py frontend/src tests/test_search_default.py
git commit -m "Use the bundled SearXNG as the default search address"
```

---

### Task 2: Install and run SearXNG with the launcher

**Files:**
- Create: `deploy/searxng/install.sh`, `deploy/lib.sh`
- Modify: `setup.sh`, `start.sh:42-53`, `.gitignore`, `.dockerignore`, `THIRD_PARTY.md`
- Test: `tests/test_launcher.py` (new)

**Interfaces:**
- Produces: `deploy/lib.sh` bash functions `searxng_answers PORT` (exit 0 only if `GET http://127.0.0.1:PORT/search?q=leo&format=json` returns HTTP 200 with a JSON body containing a `results` key; 2 s timeout) and `port_busy PORT` (exit 0 if anything accepts a TCP connection, using bash `/dev/tcp`).
- Produces: `start.sh` exports `LEO_DEFAULT_SEARCH_URL=http://127.0.0.1:$LEO_SEARCH_PORT` only when SearXNG was started by it or `searxng_answers` succeeded.
- Produces: `deploy/searxng/install.sh` — idempotent; installs into `deploy/searxng/runtime/{src,venv}`; exits 0 even on failure after printing `Web search: install failed (<reason>); continuing without it`.

- [ ] **Step 1: Write the failing tests**

```python
LIB = Path(__file__).parents[1] / 'deploy/lib.sh'

def run(fn, port):
    return subprocess.run(['bash', '-c', f'source "{LIB}" && {fn} {port}'], capture_output=True).returncode

def serve(handler_body, content_type):  # helper: a throwaway HTTP server on a free port; returns (server, port)
    ...

def test_searxng_answers_accepts_a_json_search(...):
    # server returns {"results": []} with application/json → run('searxng_answers', port) == 0

def test_searxng_answers_rejects_a_non_searxng_server(...):
    # server returns '<html>hello</html>' → run('searxng_answers', port) != 0

def test_port_busy_detects_a_non_http_listener():
    # a bare socket.listen() on a free port → run('port_busy', port) == 0; after close → != 0

def test_launcher_scripts_parse():
    for script in ('setup.sh', 'start.sh', 'deploy/lib.sh', 'deploy/searxng/install.sh'):
        assert subprocess.run(['bash', '-n', script], cwd=ROOT).returncode == 0
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_launcher.py -q`
Expected: FAIL (`deploy/lib.sh` does not exist).

- [ ] **Step 3: Write `deploy/lib.sh` and `deploy/searxng/install.sh`**

`install.sh`: pin `SEARXNG_COMMIT` to the full SHA from `git ls-remote https://github.com/searxng/searxng refs/heads/master` at implementation time; fetch exactly that commit with `git init` + `git fetch --depth 1 origin $SEARXNG_COMMIT` + `git checkout FETCH_HEAD` into `runtime/src`; skip when `runtime/src` is already at that commit. Then `uv venv runtime/venv --python 3.12` and `uv pip install --python runtime/venv/bin/python -r runtime/src/requirements.txt`. Any failing command → warning line above, `exit 0`.

- [ ] **Step 4: Wire `setup.sh` and `start.sh`**

`setup.sh`: after the router install, `[ "${LEO_SEARCH:-1}" != "0" ] && deploy/searxng/install.sh`. `start.sh` (replacing lines 42-53): source `deploy/lib.sh`; replace `listening` for 8000 with `port_busy`; set `SEARXNG_DIR` to `deploy/searxng/runtime` when its venv exists, else the old `$LEO_DATA_DIR/searxng`; if `LEO_SEARCH=0` print `Web search: off (LEO_SEARCH=0)`; else if `searxng_answers $LEO_SEARCH_PORT` reuse it; else if `port_busy $LEO_SEARCH_PORT` print `Web search: off (port $LEO_SEARCH_PORT is used by another program; set LEO_SEARCH_PORT)`; else start it as today with `SEARXNG_PORT=$LEO_SEARCH_PORT SEARXNG_BIND_ADDRESS=127.0.0.1`. Export `LEO_DEFAULT_SEARCH_URL` per the Interfaces block. Also run `deploy/searxng/install.sh` from `start.sh` when search is on and the runtime is missing (existing checkouts upgrading).

- [ ] **Step 5: Ignore files and licence note**

Add `deploy/searxng/runtime/` to `.gitignore` and `deploy/searxng/runtime` to `.dockerignore`. In `THIRD_PARTY.md` add: SearXNG (AGPL-3.0) is downloaded by `setup.sh` into `deploy/searxng/runtime/` and run as a separate program; its source is not part of this repository.

- [ ] **Step 6: Run tests**

Run: `uv run --frozen pytest tests/test_launcher.py -q`
Expected: 4 passed.

- [ ] **Step 7: Smoke test**

Run: `deploy/searxng/install.sh && LEO_OPEN_BROWSER=0 LEO_BROWSER=0 ./start.sh` in one terminal; in another `curl -s "http://127.0.0.1:8888/search?q=python&format=json" | head -c 200` then sign in and click **Test search** in Settings → Web search.
Expected: `start.sh` prints `Web search: starting SearXNG on port 8888`; curl prints JSON with `"results"`; Test search reports results. Stop with Ctrl+C and confirm nothing listens on 8888.

- [ ] **Step 8: Commit**

```bash
git add deploy/lib.sh deploy/searxng/install.sh setup.sh start.sh .gitignore .dockerignore THIRD_PARTY.md tests/test_launcher.py
git commit -m "Install and run a pinned SearXNG with the personal launcher"
```

---

### Task 3: Run-scoped MCP sessions

**Files:**
- Modify: `backend/mcp_client.py:124-131` (`MCPClient.session`)
- Create: `backend/connector_sessions.py`
- Modify: `backend/connectors.py:81-112` (`session`, `call`), `backend/chat_tools.py:105`, `backend/worker.py:15-47`, `backend/api.py:1002-1019` (`ConnectorCall`, `cli_connector_call`), `leo-cli/leo_cli/account.py:274-283`
- Test: `tests/test_connector_sessions.py` (new), `tests/test_mcp.py`

**Interfaces:**
- Produces: `MCPClient.session()` sends `DELETE <url>` with the `Mcp-Session-Id` header on exit when a session id was issued; errors from that DELETE are ignored.
- Produces: `connector_sessions.SessionPool(idle_seconds: float = 900)` with `async call(self, connector: dict, scope: str, tool: str, arguments: dict, token: str | None, transport) -> dict` and `async close_scope(self, scope: str) -> None`; module singleton `POOL`. Entries are keyed `(connector["id"], scope)`, hold an open `MCPClient` session via `contextlib.AsyncExitStack`, serialize calls per entry with an `asyncio.Lock`, and close entries idle longer than `idle_seconds` on each `call`. If a pooled call raises `MCPError` other than `NeedsAuth`, the entry is closed and the call retried once on a fresh session.
- Produces: `Connectors.call(connector, tool, arguments, scope: str | None = None)` — uses `POOL` only when `scope` is set and `connector.get("builtin") == "browser"`; otherwise unchanged.
- Produces: scope strings `f"run:{run_id}"` (chat) and `f"cli:{user_id}:{scope}"` (CLI); `ConnectorCall.scope: str = Field(default="", max_length=64)`.
- Produces: `Account.connector_scope: str` — `uuid.uuid4().hex`, created once per `Account` instance and sent as `"scope"` in every `/api/cli/connectors/{id}/call` body.

- [ ] **Step 1: Write the failing tests**

Use a fake MCP transport (pattern of `tests/mock_mcp.py`) that issues a new `Mcp-Session-Id` per `initialize`, records DELETEs, and answers 404 for unknown session ids.

```python
async def test_session_is_deleted_on_exit(...):            # DELETE sent with the issued id
async def test_scope_reuses_one_session(...):              # two calls, same scope → one initialize
async def test_scopes_get_separate_sessions(...):          # 'run:a' and 'run:b' → two different session ids
async def test_stale_session_is_replaced_once(...):        # fake forgets the id → second call re-initializes and succeeds
async def test_close_scope_deletes_the_session(...):
async def test_idle_entries_are_closed(...):               # idle_seconds=0 → next call to another scope DELETEs the old one
async def test_remote_connectors_are_not_pooled(...):      # connector without builtin → fresh session per call, as today
def test_waiting_run_keeps_its_browser_session(...):       # process_one with a run that ends 'waiting' → close_scope not called;
                                                           # a run that ends 'completed' → close_scope('run:<id>') called
def test_cli_call_passes_scope(...):                       # POST /api/cli/connectors/{id}/call with scope 'abc' → pool key 'cli:<uid>:abc'
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_connector_sessions.py -q`
Expected: FAIL (`backend.connector_sessions` missing).

- [ ] **Step 3: Implement**

`MCPClient.session` DELETE on exit; `connector_sessions.py` per Interfaces; `Connectors.call` scope routing (token from `self.token(connector)`); `chat_tools.run_tool` passes `scope=f"run:{o.id}"`; `worker.process_one` in its `finally` awaits `POOL.close_scope(f"run:{run['id']}")` unless `store.get_run(...)["status"] == "waiting"`; `cli_connector_call` passes `scope=f"cli:{request.state.user.id}:{body.scope}" if body.scope else None`; CLI sends `connector_scope`.

- [ ] **Step 4: Run the new and existing connector tests**

Run: `uv run --frozen pytest tests/test_connector_sessions.py tests/test_mcp.py tests/test_connectors.py tests/test_chat_tools.py tests/test_cli_server.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/mcp_client.py backend/connector_sessions.py backend/connectors.py backend/chat_tools.py backend/worker.py backend/api.py leo-cli/leo_cli/account.py tests/test_connector_sessions.py tests/test_mcp.py
git commit -m "Keep one MCP session per chat run or CLI process for stateful connectors"
```

---

### Task 4: Egress proxy "any public host" mode

**Files:**
- Modify: `backend/tools.py:65-76`, `backend/egress.py`
- Test: `tests/test_egress.py` (new; existing egress tests in `tests/test_sandbox.py` stay)

**Interfaces:**
- Produces: `tools.public_addresses(host, resolver) -> list[str]` — every resolved address, or `[]` if resolution fails or any address is not global/unicast. `_public_host(host, resolver)` becomes `bool(public_addresses(host, resolver))`.
- Produces: `egress.allowed(host, rules)` returns `True` for any host when `"*"` is in `rules`.
- Produces: in `"*"` mode any port 1–65535 is allowed; in allowlist mode ports stay `(80, 443)`.
- Produces: `egress.handle` connects to `public_addresses(...)[0]`, not to the hostname (closes the DNS-rebinding gap in both modes).
- Produces: deny text — allowlist mode unchanged; `"*"` mode: `L.E.O. browser: <reason>. The agent's browser can only open public web addresses.`
- Produces: `python -m backend.egress` binds `LEO_EGRESS_HOST` (default `0.0.0.0`) and `LEO_EGRESS_PORT` (default `3128`).

- [ ] **Step 1: Write the failing tests**

```python
def test_star_allows_any_host_and_port(): ...              # allowed('example.com', ['*']) is True
async def test_star_mode_refuses_private_and_loopback(...): # CONNECT 127.0.0.1:8000, localhost:80, 10.0.0.5:443 → 403 with 'L.E.O. browser:'
async def test_connects_to_the_checked_address(...):       # resolver returns 93.184.216.34; assert open_connection got that IP
async def test_rebinding_host_is_refused(...):              # resolver returns [public, 127.0.0.1] → 403
def test_allowlist_mode_still_limits_ports(): ...           # ['pypi.org'] mode: port 8443 → denied
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_egress.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement per Interfaces**

- [ ] **Step 4: Run egress and sandbox tests**

Run: `uv run --frozen pytest tests/test_egress.py tests/test_sandbox.py tests/test_tools.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/tools.py backend/egress.py tests/test_egress.py
git commit -m "Egress proxy: any-public-host mode and connect to the checked address"
```

---

### Task 5: Built-in browser connector in the app

**Files:**
- Modify: `backend/config.py`, `backend/connectors.py`, `backend/chat_tools.py:23-26` (`active_connectors`), `backend/api.py:1072-1127` (list, delete), CLI sync's connector list (`backend/api.py:929-933`)
- Modify: `frontend/src/scripts/chat.ts:785-850` (`connectorCard`)
- Test: `tests/test_connectors.py`

**Interfaces:**
- Consumes: `Connectors.call(..., scope=...)` (Task 3).
- Produces: `Config.browser_url: str` (env `LEO_BROWSER_URL`, default `""`).
- Produces in `backend/connectors.py`: `BROWSER = "browser"`; `BROWSER_ALLOW: frozenset[str]` — tool names that start at allow; `ensure_builtin_browser(store, user_id) -> dict | None` (creates or updates the user's connector `{"name": "Browser", "url": config.browser_url, "auth": "none", "enabled": True, "builtin": BROWSER, ...}`; returns `None` when `config.browser_url` is empty); `visible(connector, config) -> bool` (False for a builtin browser when `config.browser_url` is empty); `default_permission(connector, tool: dict) -> str` (`"allow"` for a builtin browser tool in `BROWSER_ALLOW`, else `"ask"`).
- Produces: `Connectors.session` skips `check_url` only when `connector.get("builtin") == BROWSER and connector["url"] == config.browser_url`.
- Produces: `refresh_tools` uses `default_permission` for tools without a saved permission.
- Produces: `DELETE /api/connectors/{id}` on a builtin → 400 `The built-in browser can be switched off but not removed`.
- Produces: `public()` includes `builtin`.

- [ ] **Step 1: Get the pinned tool list**

Run: `npx -y @playwright/mcp@0.0.86 --port 8999 --headless --isolated &` then list tools with `MCPClient('http://127.0.0.1:8999/mcp')` and stop it.
Expected: names starting `browser_`. Set `BROWSER_ALLOW` to the names among them that only observe: navigate, navigate back, snapshot, take screenshot, tabs, wait for, console messages, network requests (use the exact names printed). Everything else defaults to ask.

- [ ] **Step 2: Write the failing tests**

```python
def test_builtin_browser_appears_for_every_user(store, ...):        # browser_url set → GET /api/connectors lists one 'Browser' with builtin 'browser'
def test_builtin_browser_follows_a_new_url(store, ...):             # browser_url changes → same connector id, new url
def test_builtin_browser_cannot_be_deleted_but_can_be_disabled(...): # DELETE → 400; PUT enabled False → 200
def test_builtin_browser_hidden_without_browser_url(store, ...):    # url unset after it existed → absent from GET /api/connectors,
                                                                    # from active_connectors, and from CLI sync 'connectors'
def test_private_url_allowed_only_for_the_configured_browser(...):  # builtin with matching url passes; same url on a normal connector → 'Blocked'
def test_browser_tool_permissions_default_by_kind(...):             # refresh with fake tools: allow-listed → 'allow', 'browser_click' → 'ask'
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_connectors.py -q -k "builtin_browser or browser_tool or private_url"`
Expected: FAIL.

- [ ] **Step 4: Implement per Interfaces**

`GET /api/connectors` and CLI sync call `ensure_builtin_browser` first, then filter with `visible`; when the builtin has no tools yet, call `refresh_tools` and on `MCPError` mark it `error` without raising. `active_connectors` filters with `visible`.

- [ ] **Step 5: Frontend**

In `connectorCard`, when `c.builtin`: show a `Built-in` tag next to the name and do not render the remove button.

- [ ] **Step 6: Run tests and frontend check**

Run: `uv run --frozen pytest tests/test_connectors.py tests/test_chat_tools.py tests/test_cli_server.py -q && npm run check --prefix frontend`
Expected: all pass; 0 errors.

- [ ] **Step 7: Commit**

```bash
git add backend/config.py backend/connectors.py backend/chat_tools.py backend/api.py frontend/src tests/test_connectors.py
git commit -m "Built-in browser connector for personal installs"
```

---

### Task 6: Install and run the browser safely

**Files:**
- Create: `deploy/browser/package.json`, `deploy/browser/package-lock.json`, `deploy/browser/install.sh`, `deploy/browser/run.sh`
- Modify: `setup.sh`, `start.sh`, `.gitignore`, `.dockerignore`
- Test: `tests/test_browser_live.py` (new, opt-in)

**Interfaces:**
- Consumes: egress `"*"` mode (Task 4); `LEO_BROWSER_URL` (Task 5).
- Produces: `deploy/browser/install.sh` — `npm ci --ignore-scripts --no-audit --no-fund`; if no Google Chrome (`/Applications/Google Chrome.app`, or `google-chrome`/`google-chrome-stable` on PATH), download Chromium with `PLAYWRIGHT_BROWSERS_PATH=deploy/browser/runtime deploy/browser/node_modules/.bin/playwright install chromium` (the copy pinned by the lockfile, never a global one); failures print `Agent browser: install failed (<reason>); continuing without it` and exit 0.
- Produces: `deploy/browser/run.sh PORT PROXY_PORT` — execs `node node_modules/@playwright/mcp/cli.js --headless --isolated --host 127.0.0.1 --port PORT --proxy-server http://127.0.0.1:PROXY_PORT --proxy-bypass "<-loopback>"`, adding `--executable-path <chromium>` (from `playwright-core`'s `chromium.executablePath()` with `PLAYWRIGHT_BROWSERS_PATH` set) when Chrome is absent.
- Produces: `start.sh` starts the egress proxy (`LEO_EGRESS_ALLOW='*' LEO_EGRESS_HOST=127.0.0.1 LEO_EGRESS_PORT=$LEO_BROWSER_PROXY_PORT uv run --frozen python -m backend.egress`) and `run.sh`, kills both in the EXIT trap, and exports `LEO_BROWSER_URL=http://127.0.0.1:$LEO_BROWSER_PORT/mcp` only after the MCP endpoint answers within 20 s.

- [ ] **Step 1: Write the opt-in safety test**

Skip unless `LEO_BROWSER_TEST=1` and `deploy/browser/node_modules` exists. Start the egress proxy in-process in `"*"` mode on a free port, `run.sh` on another, and a local HTTP server on 127.0.0.1 that returns `SECRET-LOCAL`. Through `MCPClient`, call the navigate tool then the snapshot tool for each target:

```python
LOCAL = ['http://127.0.0.1:{secret_port}/', 'http://localhost:{secret_port}/', 'http://10.0.0.1/', 'file:///etc/hosts',
         'https://httpbin.org/redirect-to?url=http://127.0.0.1:{secret_port}/']
def test_browser_cannot_reach_local_addresses(...):   # no snapshot contains 'SECRET-LOCAL' or hosts-file text
def test_browser_opens_a_public_page(...):            # https://example.com snapshot contains 'Example Domain'
def test_one_scope_keeps_the_page(...):               # navigate then snapshot in one scope → same page
```

- [ ] **Step 2: Write `package.json` (exact `0.0.86`), generate the lockfile, and write `install.sh` / `run.sh`**

Run: `npm install --package-lock-only --prefix deploy/browser && deploy/browser/install.sh`
Expected: lockfile created; `deploy/browser/node_modules/@playwright/mcp` exists; Chrome found or Chromium downloaded.

- [ ] **Step 3: Run the safety test**

Run: `LEO_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_live.py -v`
Expected: 3 passed. If a local target loads, fix the proxy/bypass wiring before continuing; do not weaken the test.

- [ ] **Step 4: Wire `setup.sh` and `start.sh`**

Same pattern as Task 2: skip with `LEO_BROWSER=0` (`Agent browser: off (LEO_BROWSER=0)`); install on demand when missing; `port_busy` on either port → `Agent browser: off (port <n> is in use; set LEO_BROWSER_PORT / LEO_BROWSER_PROXY_PORT)`. Add `deploy/browser/node_modules/` and `deploy/browser/runtime/` to `.gitignore`, and both to `.dockerignore`.

- [ ] **Step 5: Smoke test**

Run `./start.sh`; in Settings → Connectors confirm **Browser** shows `Built-in` with tools listed; in a chat with Browser switched on ask "Open https://example.com and tell me its heading"; then from `leocode` run the same request.
Expected: both answer "Example Domain"; asking it to open `http://127.0.0.1:8000` reports it cannot. `LEO_BROWSER=0 ./start.sh` → no Browser connector listed.

- [ ] **Step 6: Commit**

```bash
git add deploy/browser setup.sh start.sh .gitignore .dockerignore tests/test_browser_live.py
git commit -m "Install and run a sandboxed agent browser with the personal launcher"
```

---

### Task 7: Suggested connectors

**Files:**
- Create: `backend/connector_catalog.py`
- Modify: `backend/api.py` (new route before any `/api/connectors/{connector_id}` GET), `frontend/src/pages/index.astro:383` (Suggested container above `connector-form`), `frontend/src/scripts/chat.ts` (render + add)
- Test: `tests/test_connector_catalog.py` (new)

**Interfaces:**
- Produces: `connector_catalog.CATALOG: list[dict]`, each `{"id": str, "name": str, "url": str, "auth": "none" | "oauth", "description": str, "verified": bool}`:
  - `auth: "none"`, `verified: True` (after Step 3): Context7 `https://mcp.context7.com/mcp`, DeepWiki `https://mcp.deepwiki.com/mcp`, Microsoft Learn `https://learn.microsoft.com/api/mcp`, Cloudflare Docs `https://docs.mcp.cloudflare.com/mcp`, Hugging Face `https://huggingface.co/mcp`.
  - `auth: "oauth"`, `verified: False`: Notion `https://mcp.notion.com/mcp`, Linear `https://mcp.linear.app/mcp`, Sentry `https://mcp.sentry.dev/mcp`, Atlassian `https://mcp.atlassian.com/v1/mcp`, Vercel `https://mcp.vercel.com`, Supabase `https://mcp.supabase.com/mcp`, Stripe `https://mcp.stripe.com`, Canva `https://mcp.canva.com/mcp`, Figma `https://mcp.figma.com/mcp`.
- Produces: `GET /api/connectors/catalog` → `[{...entry, "added": bool}]`, `added` true when the user has a connector with that exact `url`.
- Frontend: a **Suggested** list; each row shows name, description, `not tested yet` when `!verified`, and **Add** (disabled with `Added` when `added`). Add posts to `/api/connectors` with `{name, url, auth}`; then `oauth` → navigate to `/api/connectors/{id}/oauth/start`, `none` → POST `/api/connectors/{id}/refresh`.

- [ ] **Step 1: Write the failing tests**

```python
def test_catalog_entries_are_well_formed():         # unique ids and urls, all https, auth in {'none','oauth'}, every oauth entry verified False
def test_catalog_marks_what_the_user_added(client, store):  # add Context7's url → its entry added True, others False
def test_catalog_needs_sign_in(store):               # anonymous GET → 401
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run --frozen pytest tests/test_connector_catalog.py -q`
Expected: FAIL.

- [ ] **Step 3: Verify the open entries live**

For each `auth: "none"` entry, open an `MCPClient` session and `list_tools()`.
Expected: at least one tool each; set `verified: True` only for those that pass, and leave a failing one out of the catalog.

- [ ] **Step 4: Implement module, route, and frontend**

- [ ] **Step 5: Run tests and frontend check**

Run: `uv run --frozen pytest tests/test_connector_catalog.py -q && npm run check --prefix frontend`
Expected: 3 passed; 0 errors.

- [ ] **Step 6: Commit**

```bash
git add backend/connector_catalog.py backend/api.py frontend/src tests/test_connector_catalog.py
git commit -m "Suggested connectors in Settings"
```

---

### Task 8: Docs and fresh-clone check

**Files:**
- Modify: `README.md` (Get started, Web research), `docs/configuration.md` (Web research block at lines 107-121, connectors section), `docs/self-hosting.md` (note: browser is personal-install only; catalog works on servers)
- Create: `docs/qa/personal-install-extras-2026-11-27.md`

- [ ] **Step 1: Update the docs**

State what `./start.sh` now provides, the three skip/port variables, that SearXNG is downloaded (AGPL) and run locally, that the browser cannot open local or private addresses, and that sign-in suggestions are `not tested yet` until verified.

- [ ] **Step 2: Full suite**

Run: `make check`
Expected: all Python tests pass (opt-in tests skipped); Astro 0 errors.

- [ ] **Step 3: Fresh-clone run**

Run in a temporary directory: `git clone <this checkout> leo-fresh && cd leo-fresh && git switch personal-install-extras && LEO_OPEN_BROWSER=0 ./start.sh /tmp/leo-fresh-data`.
Expected: setup completes with search and browser installed; app answers on 8000; Test search returns results; Browser connector lists tools; `LEO_SEARCH=0 LEO_BROWSER=0 ./start.sh` starts with both off and no errors.

- [ ] **Step 4: Record results and commit**

Write what ran and what passed into the QA file, including that sign-in catalog entries were not verified.

```bash
git add README.md docs
git commit -m "Docs and QA for built-in search, browser, and suggested connectors"
```
