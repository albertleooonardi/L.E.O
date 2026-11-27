# Personal install extras: built-in web search, agent browser, and suggested connectors

Status: ready for approval · 27 November 2026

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
  personal-install only for now), and installing Node.js automatically.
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
  runs `npm ci --ignore-scripts` there unless `LEO_BROWSER=0`. If Google Chrome is installed it is used; otherwise
  setup downloads Playwright's Chromium (headless shell where possible) into `deploy/browser/runtime/` via
  `PLAYWRIGHT_BROWSERS_PATH`. A failed download prints a warning and skips the browser.
- `backend/egress.py` gains a mode that allows any host while keeping the public-address check (for example
  `LEO_EGRESS_ALLOW=*`), bound to 127.0.0.1 on its own port.
- `start.sh` starts the egress proxy and Playwright MCP (`--headless --isolated --host 127.0.0.1 --port <port>
  --proxy-server http://127.0.0.1:<egress port>`, with loopback forced through the proxy), stops both on exit, and
  exports `LEO_BROWSER_URL=http://127.0.0.1:<port>/mcp`. `--isolated` is required: without it Playwright keeps one
  on-disk profile that every session shares.
- **Must be proven by a test:** with the browser running, asking it to open `http://127.0.0.1:<L.E.O. port>`,
  a router port, `http://localhost`, a private-network address, a `file://` URL, and a public page that redirects to
  127.0.0.1 all fail, while a normal public page loads.
- Built-in connector: when `LEO_BROWSER_URL` is set, every user's Settings → Connectors shows "Browser" as built-in:
  on by default, can be switched off, cannot be deleted. `check_url` accepts exactly that configured URL even without
  `LEO_MCP_ALLOW_PRIVATE`.
- Sessions: the browser keeps its state for the length of one chat run, and for one `leocode` session, and nowhere
  else. Connector calls within a run reuse one MCP session for the browser (closed when the run ends); the CLI passes
  its session ID so its calls share one MCP session, closed when the CLI session ends or after an idle timeout.
  Different runs, sessions, and users never share a browser context.
- Permissions: tools that only look (navigate, snapshot, screenshot, tabs, back, wait, console) start at **allow**;
  tools that change pages or the machine (click, type, fill form, select, drag, upload file, run JavaScript,
  handle dialogs) start at **ask**. Users can change either in Settings → Connectors as today.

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
