# Personal install extras: built-in web search, agent browser, and suggested connectors

Status: built · 27 November 2026 ("As built" notes record where the build differs from the plan)

## Intent

A friend clones L.E.O., runs `./start.sh`, creates a local account, adds a model, and has everything else working:
web search in chat, a browser the agent can use, and a ready list of connectors. Today search needs a manual
SearXNG install plus typing its address into Settings, and connectors need a URL the user has to know.

## Goals

- `./start.sh` on a fresh clone gives working web search (results include Google through SearXNG) with no settings.
- The agent has a browser it can use to open, read, and act on pages, from chat and from `leocode`.
- Settings → Connectors shows a list of suggested services; one click adds one (and opens its sign-in when it has one).
- Every extra can be skipped, and a missing extra never stops the app from starting.

## Non-goals

- Google or GitHub *login to L.E.O.* (decided against: on a personal install it only replaces the local password and
  syncs nothing). The existing OAuth login code stays for server hosting; personal installs never show it.
- Searching Google by driving a browser, or anything that works around CAPTCHAs or bot detection.
- Native Windows (still WSL2), the Docker Compose deployment (it already has SearXNG; the bundled browser is
  personal-install only for now), and installing Node.js automatically. *As built (later):* see "Docker" under
  Design: search is on by default in Compose and the browser is opt-in there.
- Supervising SearXNG or the browser the way local routers are supervised; `start.sh` starts and stops them.

## Anti-goals (would make this a failure even if it works)

- The agent's browser can reach the user's own machine: L.E.O. on 127.0.0.1, its model router ports, or other
  local services and private-network addresses.
- One user's or one chat's browser session (cookies, open tabs) leaks into another's.
- A failed download of an extra blocks the app install or app start.
- SearXNG's AGPL code copied into this MIT repository.

## Constraints found in the code

- `start.sh` already runs SearXNG from `$LEO_DATA_DIR/searxng` (`venv/` + `src/`) or reuses one on port 8888, and
  `deploy/searxng/settings.yml` enables the JSON output L.E.O. reads. Nothing installs it.
- The search address is the `search_url` preference (`backend/schemas.py`), read from `store.preferences()` by the
  orchestrator, agent, and Test search; it defaults to empty, which turns search off.
- Connector tool calls each open a fresh MCP session (`Connectors.session`, `backend/connectors.py`). Playwright MCP
  gives every session its own browser context, so a page opened in one call is gone in the next.
- Connector URLs must be public HTTPS unless `LEO_MCP_ALLOW_PRIVATE` is set (`check_url`, `backend/mcp_client.py`).
- Connector tools default to the **ask** permission (`backend/chat_tools.py`).
- `backend/egress.py` is an HTTP(S) proxy that only connects to hosts whose every address is public, with a host
  allowlist. Playwright's own `--blocked-origins` is documented by Playwright as not a security boundary.
- `@playwright/mcp` 0.0.86 (Node ≥ 20) serves HTTP with `--port`/`--host`, supports `--headless`, `--isolated`,
  `--proxy-server`, `--proxy-bypass`, and `--browser` (defaults to the installed Chrome channel).
- Probe of remote MCP servers on 27 Nov 2026 (read-only, no registrations):
  - Open, no sign-in: Context7, DeepWiki, Microsoft Learn, Cloudflare Docs, Hugging Face, Exa.
  - Sign-in with automatic app registration advertised: Notion, Linear, Sentry, Atlassian, Vercel, Supabase,
    Stripe, Canva, Figma.
  - Sign-in without automatic registration (needs a pasted client ID): GitHub, Asana.

## Approaches considered

**Web search**
- *Chosen: install a pinned SearXNG at setup with uv and run it locally.* Free, no key, Google among its engines,
  queries stay on the machine. Costs a small download and a separate AGPL program.
- Public SearXNG servers: rejected; most refuse JSON output, rate-limit, and see every query.
- Paid search APIs (Serper, Brave, Tavily): rejected as the default because every friend needs a key; could be a
  later fallback.
- Driving Google in a headless browser: rejected; blocked quickly and against Google's terms.

**Agent browser** (user picked: install by default, skippable)
- *Chosen: Playwright MCP as a local connector, its traffic forced through L.E.O.'s egress proxy in a new
  "any public host" mode.* Real browser, standard MCP, and the safety boundary is code L.E.O. already owns.
- Playwright MCP with `--blocked-origins` only: rejected; not a security boundary and does not cover redirects.
- A browser tool built into L.E.O.'s Python engine: rejected; duplicates Playwright MCP and would not reach the CLI
  through the existing connector path.

**Connectors** (user picked: suggested one-click list as well as the browser)
- *Chosen: a static catalog in the backend, shown in Settings → Connectors, that creates a normal connector.* Reuses
  the existing add, sign-in, permissions, and CLI relay paths.

## Design

### 1. Web search

- `setup.sh` installs SearXNG unless `LEO_SEARCH=0`: fetch one pinned commit of
  `github.com/searxng/searxng` into `deploy/searxng/runtime/src`, create `deploy/searxng/runtime/venv` with
  `uv venv --python 3.12`, and `uv pip install` its `requirements.txt`. `runtime/` is git- and docker-ignored.
  A failure prints a warning and the install continues with search off.
- `start.sh` looks for that runtime first, then the existing `$SEARXNG_DIR` location, then a SearXNG already
  answering on the port. The port comes from `LEO_SEARCH_PORT` (default 8888). It exports
  `LEO_DEFAULT_SEARCH_URL=http://127.0.0.1:<port>` only when it started or found SearXNG.
- `Config.default_search_url` reads that variable. `Store.preferences()` returns it as `search_url` when the saved
  value is empty, so every reader gets it without changes. A user-entered address always wins. Settings → Web search
  shows the effective address and says when it is the built-in one.
- `THIRD_PARTY.md` notes that SearXNG (AGPL-3.0) is downloaded at setup and run as a separate program.

### 2. Agent browser

- New `deploy/browser/package.json` + lockfile pinning `@playwright/mcp` (0.0.86 at time of writing). `setup.sh`
  runs `npm ci --ignore-scripts` there unless `LEO_BROWSER=0`, then always downloads Playwright's pinned headless
  Chromium shell (`playwright install chromium --only-shell`, about 101 MiB) into `deploy/browser/runtime/` via
  `PLAYWRIGHT_BROWSERS_PATH`. The user's own Google Chrome is never used: managed-Chrome policies can override
  `--proxy-server`, and Chrome's auto-updates had already broken a flag during the build. A failed download prints a
  warning and skips the browser.
- `backend/egress.py` gains a mode that allows any host while keeping the public-address check (for example
  `LEO_EGRESS_ALLOW=*`), bound to 127.0.0.1 on its own port.
- `start.sh` starts the egress proxy (`LEO_EGRESS_ALLOW='*'`, `LEO_EGRESS_HOST=127.0.0.1`, port
  `LEO_BROWSER_PROXY_PORT`, default 8932) and the browser (port `LEO_BROWSER_PORT`, default 8931), stops both on exit,
  and exports `LEO_BROWSER_URL` only once the endpoint answers. Every session gets its own browser context, so no
  on-disk profile is shared.
- *As built:* Playwright MCP runs behind a small Node front, `deploy/browser/server.js`, which uses `@playwright/mcp`'s
  `createConnection` instead of its own HTTP server. The endpoint is `http://127.0.0.1:<port>/<secret>/mcp`, with a
  64-hex-character secret that `start.sh` generates each launch (`random_hex` in `deploy/lib.sh`: `openssl`, else
  `/dev/urandom`; with neither, the browser stays off and the app starts anyway) and passes only through environment
  variables. The app never stores it: the built-in connector's row holds the redacted address
  (`http://127.0.0.1:<port>/…/mcp`), which is all that Settings, `GET /api/connectors` and CLI sync show, and every
  call resolves the address from `LEO_BROWSER_URL` at call time, so a tab or a `leocode` left open across a restart
  keeps working. Other
  paths get 404; requests with an `Origin` header or a non-loopback `Host` are refused. Chromium sends all traffic,
  loopback included (`<-loopback>`), through the proxy, with QUIC off and WebRTC limited to proxied connections.
  Browser files live in `$LEO_DATA_DIR/browser` (0700, emptied each launch); `PLAYWRIGHT_*`/`PW_*` variables are
  dropped from its environment.
- *As built:* `browser_run_code_unsafe` (runs code in the Node process, outside the proxy), `browser_file_upload` and
  `browser_drop` (hand local files to a page) are blocked twice: `server.js` leaves them out of `tools/list` and
  refuses them in `tools/call`, and the app's `BROWSER_BLOCK` (`backend/connectors.py`) removes them from the built-in
  connector's tool list, the model's tool specs, CLI sync, and the CLI relay, whatever a stored permission says.
- *As built:* the egress proxy's `"*"` mode connects only to addresses it checked (no second DNS lookup). It also
  refuses every address bound to this computer, a connection whose two ends share an address, and an IPv6 peer in the
  same /64 as the local address, and it carries one request per plain-HTTP client connection. Known gaps: a LAN device
  reached through the router's public IP (NAT hairpin), routed home subnets on another /64, the machine's own public
  IPv4 on 1:1-NAT clouds (AWS Elastic IP, GCP external IP), and Azure's 168.63.129.16.
- **Must be proven by a test:** with the browser running, asking it to open `http://127.0.0.1:<L.E.O. port>`,
  a router port, `http://localhost`, a private-network address, a `file://` URL, and a public page that redirects to
  127.0.0.1 all fail, while a normal public page loads.
- Built-in connector: when `LEO_BROWSER_URL` is set, every user's Settings → Connectors shows "Browser" as built-in:
  on by default, can be switched off, cannot be deleted. `check_url` accepts exactly that configured URL even without
  `LEO_MCP_ALLOW_PRIVATE`. *As built:* `Connectors.check` returns the address to connect to: for the built-in, always
  `LEO_BROWSER_URL` (never a stored URL, and refused while it is unset); every other connector goes through
  `check_url` at its own URL, so a user's connector at the same address is still refused.
- Sessions: the browser keeps its state for the length of one chat run, and for one `leocode` session, and nowhere
  else. Connector calls within a run reuse one MCP session for the browser (closed when the run ends); the CLI passes
  its session ID so its calls share one MCP session, closed when the CLI session ends or after an idle timeout.
  *As built:* the API sweeps idle CLI sessions every 60 s (15 minutes idle), never run sessions, and closes every
  open session when it stops.
  Different runs, sessions, and users never share a browser context.
- Permissions: tools that only look (navigate, snapshot, screenshot, tabs, back, wait, console) start at **allow**;
  tools that change pages or the machine (click, type, fill form, select, drag, upload file, run JavaScript,
  handle dialogs) start at **ask**. Users can change either in Settings → Connectors as today. *As built:* upload
  file and running code in the server are blocked (see above), not **ask**; running JavaScript in the page
  (`browser_evaluate`) stays at **ask**.

### 3. Suggested connectors

- `backend/connector_catalog.py`: name, URL, auth (`none` or `oauth`), one-line description, and a `verified` flag
  for each entry. Initial list:
  - Open: Context7 (library docs), DeepWiki (GitHub repo docs), Microsoft Learn, Cloudflare Docs, Hugging Face.
  - Sign-in: Notion, Linear, Sentry, Atlassian, Vercel, Supabase, Stripe, Canva, Figma.
  - Left out: GitHub and Asana (no automatic registration), Exa (search overlaps SearXNG).
- `GET /api/connectors/catalog` returns the list with whether the user has each one already.
  Settings → Connectors shows it as "Suggested" with an **Add** button that calls the existing add endpoint and, for
  sign-in services, goes straight to the existing sign-in.
- The catalog works on Docker-hosted servers too (all entries are public HTTPS).

### 4. Docker (as built, 29 November 2026)

- *Search:* `compose.yaml` gives the API and worker `LEO_DEFAULT_SEARCH_URL=http://searxng:8080`, so web search works
  with no setting, and pins the image to `searxng/searxng:2026.11.26-b5605b8f2@sha256:462d8dbe…` (the commit
  `deploy/searxng/install.sh` installs).
- *Browser, opt-in:* a second file, `compose.browser.yaml`, enabled with `COMPOSE_FILE=compose.yaml:compose.browser.yaml`
  and `LEO_BROWSER_SECRET` in `.env`; with the file and no secret, `${LEO_BROWSER_SECRET:?…}` stops Compose with a
  message. Without the file nothing changes and `LEO_BROWSER_URL` is unset, so the Browser connector stays hidden.
  - `browser` (Dockerfile stage `browser`: `node:24-slim`, `npm ci --ignore-scripts` from the lockfile, the lockfile's
    `playwright install --with-deps chromium --only-shell`, user `node`) runs `run.sh 8931 http://browser-egress:3128
    /state/browser`, so it gets the same state wiping and `PLAYWRIGHT_*` scrubbing as `./start.sh`. It is only on the
    internal network `browser`, read-only, with `/state` and `/tmp` on tmpfs, `cap_drop: ALL`, no-new-privileges,
    `LEO_BROWSER_MEMORY` (2g) / `LEO_BROWSER_CPUS` (2) limits and no host ports.
  - `browser-egress` is the app image running `backend.egress` with `LEO_EGRESS_ALLOW='*'` on port 3128, on the
    browser and default networks, listening only at its browser-network address (the `browser-egress-listener` alias),
    so it is no open proxy for the default network. Its existing public-address check refuses Docker's networks,
    `host.docker.internal` (Docker Desktop: a ULA / 192.168.65.x; Linux: the 172.17.0.1 gateway), other containers and
    metadata addresses.
  - api and worker are not on the browser network (review, 29 November 2026: Chromium runs with `--no-sandbox`, so a
    renderer exploit would otherwise share a network with api:8000). They join the internal `browser-control` network
    and get `LEO_BROWSER_URL=http://browser-relay:8931/<secret>/mcp`. `browser-relay` (Dockerfile stage
    `browser-relay`, `deploy/browser/relay.js`, read-only, non-root, `cap_drop: ALL`) relays TCP from its
    browser-control address (the `browser-relay-listener` alias; nothing listens on its browser-network side) to
    `browser:8931`, so the browser's only neighbours are the proxy and the relay. The browser accepts the Host
    `browser-relay:8931`, which the relay passes on unchanged.
  - The worker keeps `httpx`/`httpcore` request lines (which carry the secret URL) out of its INFO logs.
  - `server.js` options, removed from the environment by `./start.sh`: `LEO_BROWSER_BIND` (default `127.0.0.1`), `LEO_BROWSER_ALLOWED_HOSTS`
    (extra `Host` headers, default none) and a proxy given as `http://HOST:PORT` instead of a port. With an address,
    Chromium also gets `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE HOST`, so it resolves no name but the proxy's;
    the internal network has no outside DNS either.
  - Known gap, as on 1:1-NAT clouds: services reachable at the server's own public IP stay reachable. The browser
    browses from the server's IP for every user.
  - Tests: `tests/test_compose_config.py` (`docker compose config`, no daemon needed), `tests/test_browser_server.py`
    (server.js options, no Chromium), and the opt-in live `LEO_DOCKER_BROWSER_TEST=1 tests/test_browser_docker.py`.

## Decided by the owner

- The nine sign-in services appear in the Suggested list labelled **"not tested yet"** until someone signs in with a
  real account and one tool call succeeds; then their `verified` flag is set and the label goes. The five open
  services are verified by the builder without any account and ship unlabelled.

## Left to the builder

- The exact SearXNG commit and Playwright MCP version to pin, after checking they run on macOS and Linux.
- How the egress proxy's any-host mode is configured, and how loopback is forced through the proxy in Chromium.
- How run-scoped MCP sessions are kept and closed in `Connectors`, and how the CLI passes its session ID.
- The exact tool-name lists for the allow and ask permission groups, from the pinned Playwright MCP's tool list.
- Copy and layout of the Suggested list and the built-in labels in Settings.

## Testing

- Unit: default `search_url` fallback and override; catalog endpoint; built-in connector visibility and that it
  cannot be deleted; `check_url` exception only for the configured browser URL; egress any-host mode still refuses
  private addresses; run-scoped session reuse and cleanup.
- Integration: the browser safety test listed above, against a real Playwright MCP behind the egress proxy.
- Fresh-clone run of `./setup.sh` + `./start.sh` on macOS (and Linux if available): search answers through Test
  search, the browser opens a public page from chat and from `leocode`, and `LEO_SEARCH=0` / `LEO_BROWSER=0` skip
  cleanly.
- Sign-in services: each catalog entry marked `verified` only after a real sign-in and one tool call succeed; until
  then Settings shows it as "not tested yet".
