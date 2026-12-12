# Configuration and operations

[← Back to README](../README.md) · [CLI guide](../leo-cli/README.md)

Start with the README for installation and the connection flow. This guide covers deployment settings,
accounts, providers, tools, limits, and data protection.

## Security

- **Accounts and access.** Registration is off by default: only the first local user, or an admin, can create accounts
  (`LEO_ALLOW_REGISTRATION`). `LEO_ALLOWED_EMAILS` limits OAuth sign-in. `LEO_API_TOKEN` is an admin token for scripts.
  The API refuses to start when `LEO_ALLOWED_HOSTS` names a non-loopback host and no token is set. For remote access,
  set exact `LEO_ALLOWED_ORIGINS` and `LEO_ALLOWED_HOSTS` and put HTTPS in front.
- **Keys.** Saved model credentials, connector tokens, and managed router passwords are encrypted at rest (Fernet).
  Managed providers' upstream keys stay in 9Router; CLI requests use a device token. Direct-provider keys can sync to
  an authenticated CLI, which stores its encryption key in the OS keychain. Back up the database **and**
  `.leo/secret.key` (or `LEO_ENCRYPTION_KEY`) together. Preserve managed router volumes for their provider credentials.
- **Untrusted content.** Web pages, search results, photo titles, MCP results, and model output are passed to models as
  untrusted data in prompts. Pages are fetched only from public addresses, including after redirects.
- **Generated code.** In Chat the server only parses Python and JSON. A generated page runs in a sandboxed frame without
  same-origin access, with a content security policy that blocks network requests. Messages render model output as
  text, never as HTML.
- **Agent sandboxes (server).** One container per workspace, non-root, every capability dropped, `no-new-privileges`,
  CPU, memory, and process limits, on an internal network whose only exit is an egress proxy for package registries.
  Git tokens stay outside the sandbox, and a push needs your approval. Set `LEO_SANDBOX_RUNTIME=runsc` for gVisor.
- **Agent browser (personal installs).** A headless Chromium whose traffic all goes through L.E.O.'s egress proxy,
  which opens public addresses only. Its MCP endpoint answers only at a secret address that changes each launch, and
  it never offers running code on your computer or handing your files to a page. See
  [Personal installation](#personal-installation).
- **L.E.O.C.O.D.E (your machine).** There is no sandbox: the agent works as you. Paths are confined to the project,
  edits and commands ask first, and `sudo`, `rm -rf /` or `~`, `curl | sh`, `git push`, and skill installs always ask,
  even with `--autorun`.

## Configuration reference

<details>
<summary><b>Accounts and sign-in</b></summary>

The sign-in page offers **Continue with Google**, **GitHub**, or any OpenID Connect provider (Keycloak, Authentik,
Microsoft Entra, Auth0, ...), plus username and password. A provider's button appears once its client ID and secret are
in `.env` (see `.env.example`). Register this callback URL with each provider:
`<LEO_PUBLIC_URL>/api/auth/oauth/<google|github|oidc>/callback`.

- **Who may join:** `LEO_ALLOWED_EMAILS` lists exact emails and `@domain` entries, checked on every OAuth sign-in. Left
  empty, OAuth signs in existing accounts and creates only the very first one.
- **Same person, several providers:** a verified email that matches an existing account lands on that account.
- **Settings → Account:** link or unlink providers, set or change a password, manage model accounts, and sign out lost
  CLI devices. You cannot unlink your last way to sign in.

</details>

<details>
<summary><b>Connect models</b></summary>

**Sign in with an account (personal or Docker install).** **Settings → Models → Connect provider → Sign in** offers account sign-in: ChatGPT (Codex),
GitHub Copilot, Kiro, Kimi, Kilo Code, Qoder, Grok CLI, and Z.ai GLM Coding. Behind it, each user gets their own
[9Router](https://github.com/decolua/9router): a loopback-only Node process in personal installs, or a private container
in Docker. It keeps and refreshes tokens and serves the models. Routers are per user because a 9Router key reaches every account signed in on that router.
9Router warns that ChatGPT (Codex), GitHub Copilot, and Kiro do not license subscription sign-in for router use and may
restrict such accounts; L.E.O. asks you to accept that first. Claude subscription sign-in is not offered (Anthropic
only allows those tokens in its own apps), so use a Claude API key.

**Or use an API key:** **Connect provider → API key**, choose your provider, and paste the key.
9Router validates and stores the upstream credential; L.E.O. uses a separate router key for model calls. Choose models
from the searchable catalog; OpenRouter starts with **Free only** selected. Providers appear once, with their enabled
models inside. **Refresh** checks router connectivity; it does not make a generation request. Existing direct providers
can use **Move to 9Router**, preserving their model settings and usage history. Connections using different keys for
the same provider stay direct until connected individually. **Local or custom server** keeps manual setup available.
Use a model's **Edit** action to adjust its routing profile or prices. Paid models also need **Routing → Allow paid API usage**.

| Provider | Preset / protocol | Suggested profile |
| --- | --- | --- |
| Ollama | `http://localhost:11434/v1`, Chat Completions | General · light |
| vLLM / LM Studio | Your server URL (LM Studio is usually port 1234) | General · standard |
| 9Router | Managed per user: a saved loopback port locally, or private port 20128 in Docker | Set per model |
| OpenRouter | `https://openrouter.ai/api/v1` | Set per model |
| OpenAI / GPT | `https://api.openai.com/v1`; Responses | Coding, Backend, Reasoning · strong |
| Anthropic / Claude | `https://api.anthropic.com/v1`; Anthropic Messages | Coding, Backend, Frontend, Reasoning · strong |
| Qwen / Alibaba Cloud | DashScope OpenAI-compatible API | Coding, General · standard |
| OpenCode | OpenCode inference API | Coding · standard |
| Google Gemini (AI Studio) | Gemini OpenAI-compatible API | Frontend, Design, General · standard |

A ChatGPT or Claude chat subscription is not API access; an API key uses API billing. **No API charge** means you have
verified the endpoint is free for this usage.

</details>

<details>
<summary><b>Discover models</b></summary>

**Add models** reads a provider's whole catalog and suggests a profile for each chat model: OpenRouter's free models,
Gemini's text chat models, Claude 4.5 and later, or whatever an OpenAI-compatible `/models` lists. Strength comes from
size and family (550B, Pro, Opus → strong; Mini, Haiku, small sizes → light). Thinking comes from what the provider
reports, and coding skills only from models the provider describes as coding models. **Check access first** sends one
tiny request per model and skips those your key cannot use, with the reason.

</details>

<details>
<summary><b>Skills</b></summary>

**Settings → Skills** manages what HEAD matches on. Each skill has a name, a description (shown to the Deep-mode
planner), keywords (whole words), instructions added to the prompt whenever a model works on it, and a switch. Seven
starter skills are created on first start: General, Frontend, Backend, Coding, Design, Research, and Reasoning. Edit,
disable, or delete them, or add your own, such as "Data analysis" with `pandas, dataframe, chart`. A model with no skills is a **generalist**: it
can take any task but loses ties to a specialist. Turn off **Match tasks to skills** to go back to fixed roles.

</details>

<details>
<summary><b>Web research and photos</b></summary>

- **Simple research:** L.E.O. searches your SearXNG with your words, reads the top pages (3 by default, about 8,000
  characters each), and one model answers citing them as [n]. The search costs no model tokens.
- **Deep runs:** the planner can give a task its own search with up to three queries; only that task gets the text.
- **The 🌐 Search toggle** forces research for one message.
- **Photos for pages:** for a page build, L.E.O. searches Wikimedia Commons for the page's topic. It keeps JPEG photos
  at least 1,000 px wide, landscape, under a CC or public-domain licence, from Wikimedia's own host, that load when
  checked. Up to four go to the model with their author and licence; it must credit what it uses and may not invent
  other image URLs.

**Personal installs need no setup.** `./setup.sh` downloads a pinned SearXNG into `deploy/searxng/runtime/`, and
`./start.sh` runs it on `127.0.0.1:8888` (`LEO_SEARCH_PORT`). While **Settings → Web search** is empty, L.E.O. uses
that built-in search and says so under the field; **Test search** checks it. `LEO_SEARCH=0` skips the download and
the start. If a SearXNG already answers on the port, `./start.sh` uses it instead of starting its own.

**Your own SearXNG:** enter its address in **Settings → Web search**; a saved address always wins over the built-in
one. It needs JSON output enabled, as in `deploy/searxng/settings.yml`. With Docker, Compose runs SearXNG for you and
L.E.O. uses it (`http://searxng:8080`) with no setting.

</details>

<details>
<summary><b>Limits and defaults</b></summary>

| Setting | Chat runs | Agent runs |
| --- | --- | --- |
| Model calls | 8 | 200 |
| Tokens | 200,000 | 4,000,000 |
| Estimated cost | $0.10 | $1.00 |
| Time | 10 min | 2 h (from the last approval) |
| Repairs | 1 | — |
| Steps | — | 80 (lead), 40 (sub-agent) |
| Sub-agents at once | — | 3 |

Every call counts, including planning, review, repair, and failed attempts. Context is capped at 64,000 tokens and
output at 8,192 per call by default (Settings → Limits). Agent runs that reach a limit ask for another allowance of the
same size instead of failing.

</details>

<details>
<summary><b>Canvas, usage, and context</b></summary>

- **Canvas:** an HTML answer streams into the canvas while it is written, then runs as a live preview with **Preview /
  Code**, **Desktop width** (1,400 px), **Run again**, **Open in a new tab**, and **Download**.
- **Context meter** next to the message box, e.g. `Comfortable · 3% · 3.8K/128K`. Levels: Comfortable under 50%,
  Moderate 50–69%, High 70–89%, Near limit 90% and above (older turns are being trimmed).
- **Per-chat Usage panel** and the **Usage page** (`/usage/`): tokens, success rate, cost, and shares by model, role,
  and outcome, with every call and its model.

</details>

<details>
<summary><b>Use L.E.O. from Claude Code (MCP)</b></summary>

```bash
claude mcp add leo -- uv run --directory /path/to/L.E.O python -m backend.mcp_server
```

| Tool | What it does |
| --- | --- |
| `leo_ask` | Send a request (mode `auto` by default); returns the answer, the route, the models per stage, usage, and a `conversation_id` to continue |
| `leo_route` | Preview the routing decision without calling a model |
| `leo_usage` | Tokens, calls, cost, and context per model, overall or for one conversation |
| `leo_models` | List connections with their skills, tier, and reasoning flag |

Set `LEO_API_URL` if the API is not at `http://127.0.0.1:8000`, and `LEO_API_TOKEN` when the server requires a token.

</details>

<details>
<summary><b>Connectors (remote MCP servers in Chat)</b></summary>

1. **Settings → Connectors:** add an MCP server by URL (Streamable HTTP), then sign in (OAuth with automatic client
   registration) or paste a token.
2. **Per chat:** the composer's **Connectors** menu chooses which ones a chat may use.
3. **Who calls tools:** only the sub-agent writing the answer, or in Deep mode the tasks the planner assigned a connector
   to. Planner and reviewer never call tools.
4. **Permissions:** every tool starts at **Ask** (Allow once, Always allow, Deny), except the built-in Browser's
   look-only tools, which start at **Allow** (see **Browser** below). Completed tool results are reused on resume; provider requests interrupted mid-call can be retried.
5. **Addresses** must be public HTTPS unless `LEO_MCP_ALLOW_PRIVATE=1`.

**Suggested.** The **Suggested** list adds a well-known server in one click, on personal and Docker installs alike.
Context7, DeepWiki, Microsoft Learn, Cloudflare Docs, and Hugging Face need no account and were checked by listing
their tools. Notion, Linear, Sentry, Atlassian, Vercel, Supabase, Stripe, Canva, and Figma go straight to their sign-in
after **Add**; they show **not tested yet** because nobody has yet signed in and called a tool from L.E.O. GitHub and
Asana are left out because they need a client ID you register yourself; add them by URL.

**Browser (personal installs).** When `./start.sh` started the agent browser, every account sees a built-in
**Browser** connector. It can be switched off but not removed, and it is hidden when the browser is not running.
Its 22 tools split in two. The ones that only go to a page or look at it (navigate, back, snapshot, screenshot, tabs,
wait, console messages, network requests) start at **Allow**. The rest, which act on a page (click, type, fill forms,
select, drag, hover, key presses, dialogs, running JavaScript in the page, resize, close, among others), start at **Ask**. `browser_run_code_unsafe`, `browser_file_upload`, and `browser_drop` are never offered, whatever the
permissions say. Each chat run, and each `leocode` process, gets its own browser session: the open page survives
pauses for approval, and cookies and tabs do not carry over to another chat or user. A `leocode` session left unused
for 15 minutes is closed.

</details>

<details>
<summary><b>Agent mode on the server</b></summary>

Agent work has moved to L.E.O.C.O.D.E, so the web app hides it unless the server sets `LEO_SERVER_AGENT=1` (with
Docker Compose). Then **Agent** in the composer gives the chat a Linux sandbox: start empty, upload a `.zip`, or clone a
repository. Browse files in the **Files** panel, download a `.zip`, and approve every `git_push`. The server's agent is
flat (a lead agent with sub-agents); the tree is used by L.E.O.C.O.D.E.

</details>

<details>
<summary><b>Run the processes separately, and Docker</b></summary>

```bash
uv run uvicorn backend.api:create_app --factory --host 127.0.0.1 --port 8000
uv run python -m backend.worker      # in another terminal, after the API has created the database
```

Both must use the same database and encryption key. Compose runs the API, the worker, PostgreSQL, SearXNG, `sandboxd`,
and the egress proxy, with ports bound to loopback (8000 for L.E.O., 8888 for SearXNG, 1455 for the ChatGPT sign-in
redirect). Web search is on with no setting: the API and worker get `LEO_DEFAULT_SEARCH_URL=http://searxng:8080`.
Reach host Ollama at `http://host.docker.internal:11434/v1`. Every setting is documented in
[`.env.example`](../.env.example).

| Variable | Default | Meaning |
| --- | --- | --- |
| `LEO_ALLOW_PRIVATE_MODELS` | on without `LEO_API_TOKEN`, off with it | Whether model connections may use private addresses (Ollama, LM Studio, anything on the server's network). Off, the server calls models only at public addresses, plus each user's own 9Router, so a model URL cannot reach sandboxd, the database, or the metadata service. Set `1` on a server you alone use to keep a local model. |
| `LEO_WORKER_CONCURRENCY` | `4` | Runs one worker works on at once. More workers are safe too: `docker compose up -d --scale worker=3`. |
| `LEO_WORKER_PER_USER` | `2` | Of those, how many one user may hold (counted over every worker), so one user's long agent runs cannot block everyone else's chats. |
| `LEO_FORWARDED_ALLOW_IPS` | private and CGNAT ranges | One-container mode (`deploy/start.sh`, Railway): the proxy addresses whose `X-Forwarded-For` and `X-Forwarded-Proto` are believed. Never `*`: any client could then choose its own address. |

The agent browser is optional in Compose ([server guide](self-hosting.md#agent-browser-in-docker-optional)):

| Variable (in `.env`) | Default | Meaning |
| --- | --- | --- |
| `COMPOSE_FILE` | `compose.yaml` | `compose.yaml:compose.browser.yaml` adds the `browser`, `browser-relay` and `browser-egress` services. Setting `COMPOSE_FILE` turns off the automatic loading of `compose.override.yaml`: list it too if you use one. |
| `LEO_BROWSER_SECRET` | none | Required with the browser file: the secret path of its MCP endpoint (`openssl rand -hex 32`; 32 to 128 letters, digits, `-` or `_`), alone on its line. |
| `LEO_BROWSER_MEMORY` | `2g` | Memory limit of the `browser` container. |
| `LEO_BROWSER_CPUS` | `2` | CPU limit of the `browser` container. |

Compose sets `LEO_BROWSER_URL=http://browser-relay:8931/<secret>/mcp` for the API and worker; Settings and `leocode`
show it as `http://browser-relay:8931/…/mcp`, and the app writes it to no log. Anyone who can run Docker on the server
can read it (`.env`, `docker compose config`, `docker inspect` of the browser, API and worker containers).

</details>

## Personal installation

`./start.sh` runs `./setup.sh` on a fresh checkout. Setup uses the lockfiles to install Python and frontend
dependencies, downloads the pinned local 9Router package, builds the app, and installs the CLI from this checkout.
Node.js 22.23.4+ and uv must be on PATH (Node 24 LTS recommended). Use WSL2 for the launcher on Windows.

The app listens only on `127.0.0.1:8000`. Accounts, hashed passwords, chats, settings, model connection keys, and
usage live in `.leo/leo.db`. Each user's router uses `.leo/routers/<user-id>/db/data.sqlite`; its saved port is in
`endpoint.json` and its diagnostics are in `router.log`. App shutdown stops these child processes while preserving
their data. They are restored before queued work starts on the next launch. Provider OAuth sessions are saved by
9Router; a sign-in interrupted before completion may need to be started again.

The CLI's local state defaults to `~/.config/leo-cli/` on Unix-like systems and `%APPDATA%\leo-cli\` on Windows.
`LEO_CLI_HOME` selects another directory. A secret key and device token go to the OS keychain, or a private local
file when no keychain is available. No L.E.O. cloud service is involved; hosted model calls still reach your providers.

Run `./start.sh /path/to/private-data` for another app store. Stop L.E.O. and back up that entire directory, including
its encryption key and per-user routers. The PostgreSQL Docker deployment uses separate volumes; see
[server hosting](self-hosting.md) for backups and public access.

To skip the managed router runtime and use only local/custom endpoints, run `LEO_LOCAL_ROUTER=0 ./setup.sh` and
`LEO_LOCAL_ROUTER=0 ./start.sh`. To run the processes separately with local routers, set `LEO_LOCAL_ROUTER_ENTRY` to
the absolute path of `deploy/local-router/node_modules/9router/app/server.js` for the API process. Use only one API
process for this personal runtime. Docker deployments keep using sandboxd and do not set this variable.

### Built-in search and agent browser

Setup downloads both extras, and `./start.sh` starts them before the app and stops them on **Ctrl+C**. A failed
download or start prints one line (`Web search: off (...)`, `Agent browser: off (...)`) and the app starts without it.
If an extra is missing at start, `./start.sh` tries its install once more.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LEO_SEARCH` | `1` | `0` skips installing and starting SearXNG. |
| `LEO_SEARCH_PORT` | `8888` | SearXNG's port on 127.0.0.1. A SearXNG already answering there is reused. |
| `LEO_BROWSER` | `1` | `0` skips installing and starting the agent browser. |
| `LEO_BROWSER_PORT` | `8931` | The browser's MCP endpoint on 127.0.0.1. |
| `LEO_BROWSER_PROXY_PORT` | `8932` | The egress proxy the browser's traffic goes through, on 127.0.0.1. |

Set them in the shell, for example `LEO_SEARCH=0 LEO_BROWSER=0 ./start.sh`; `./setup.sh` reads `LEO_SEARCH` and
`LEO_BROWSER` too. `./start.sh` sets two more variables for the app, which you do not set yourself:
`LEO_DEFAULT_SEARCH_URL` (the built-in search, used while Settings → Web search is empty) and `LEO_BROWSER_URL` (the
browser's endpoint, including its secret). The app reads the browser's address from `LEO_BROWSER_URL` at every call and
never saves or shows the secret: Settings → Connectors and `leocode` show it as `http://127.0.0.1:<port>/…/mcp`.
If neither `openssl` nor `/dev/urandom` can supply a secret, `./start.sh` prints
`Agent browser: off (could not create a secret)` (or the same for web search) and starts without it.

**Search.** SearXNG (AGPL-3.0) is downloaded from its own repository at a pinned commit into
`deploy/searxng/runtime/` (about 120 MB with its Python environment) and runs as a separate program; its code is not
copied into L.E.O. Setup needs `git`, and `uv` provides its Python 3.12. Its log is `deploy/searxng/runtime/searxng.log`.

**Browser.** Playwright MCP 0.0.86 runs Playwright's pinned headless Chromium shell from `deploy/browser/runtime/`
(about 100 MB to download), never your own Chrome. A small Node front (`deploy/browser/server.js`) serves it at
`http://127.0.0.1:<LEO_BROWSER_PORT>/<secret>/mcp`, with a new secret each launch; requests from web pages and other
paths are refused. The secret lives only in the launcher's and the app's environment, never in the database, a log
(the app keeps its HTTP client's request lines out of its logs), or a command line. `LEO_PORT`, `LEO_SEARCH_PORT`,
`LEO_BROWSER_PORT` and `LEO_BROWSER_PROXY_PORT` must all differ, or the browser stays off. Its working files are in `<workspace>/browser/` (owner-only, emptied at each start) and its logs
are `<workspace>/browser.log` and `<workspace>/browser-proxy.log`. Docker Compose runs it only when you add
`compose.browser.yaml` (see above).

All of the browser's traffic, including requests for `localhost`, goes through a copy of L.E.O.'s egress proxy started
with `LEO_EGRESS_ALLOW='*'` and `LEO_EGRESS_HOST=127.0.0.1`: any host and port, but public addresses only, checked on
every request and redirect. It refuses loopback, private, link-local and cloud metadata addresses, every address of
this computer, and IPv6 neighbours in this computer's /64. A plain-HTTP connection carries one request. QUIC is off and
WebRTC may use only proxied connections. Known gaps: a device on your network reached through your router's public
address (NAT hairpin); routed home subnets on a different /64; on 1:1-NAT clouds (AWS Elastic IP, GCP external IP) the
machine's own public IPv4; and Azure's `168.63.129.16`, which counts as public.

`./setup.sh` can be rerun after `git pull`; it updates dependencies and the frontend. `./leocode` runs the checkout's
CLI when the installed command is not on PATH, preserving the project directory from which it is invoked.

## Data retention and schema upgrades

Retention is opt-in. Set a number of days in the worker environment or in the Compose
`.env`. Zero keeps the corresponding data indefinitely.

| Setting | What expires |
|---|---|
| `LEO_EVENT_RETENTION_DAYS` | Old streamed events from completed, failed, or cancelled runs |
| `LEO_USAGE_RETENTION_DAYS` | Old per-call web records from terminal runs and raw CLI usage records |
| `LEO_RUN_RETENTION_DAYS` | Old terminal runs and their associated event and call records. Chat messages remain available. |
| `LEO_SANDBOX_VOLUME_RETENTION_DAYS` | A labelled sandbox workspace volume once its container has been stopped for the configured period. Reopening the workspace creates an empty volume. |

The worker checks once a minute and removes database records in batches. The sandbox service
uses Docker's recorded stop time, so restarting sandboxd does not reset the expiration clock.
Run retention also removes the run's request ID, so that ID can be used again after expiration.

On upgrade, stop the old API and worker before starting the new version, especially for a
shared database. Back up the database and its encryption key first. The new processes take a
database lock at startup and apply pending revisions transactionally. The current revision
is recorded in `leo_schema_version`. The credential cleanup removes copies from live run
records. Existing backups and database storage remnants require their own handling.

Changing an account password signs out its other browser sessions. **Sign out CLI devices**
is selected by default. A CLI device also expires after 90 days without a successful
authenticated request. Run `leocode login` to sign in again.
