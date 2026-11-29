<div align="center">

# L.E.O.

**LLM Efficiency Orchestrator**

### Your models. One place to think, build, and code.

Connect your accounts, API providers, and local models.
Let L.E.O. route the work, search the web, browse safely, and track every call.

![Status: experimental](https://img.shields.io/badge/status-experimental-D99A38)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![Astro 7](https://img.shields.io/badge/Astro-7-BC52EE)
![Local first](https://img.shields.io/badge/local-first-525252)
![macOS · Linux · Windows (WSL2) · Docker](https://img.shields.io/badge/runs%20on-macOS%20·%20Linux%20·%20Windows%20·%20Docker-525252)
[![MIT License](https://img.shields.io/badge/license-MIT-4B8B60)](LICENSE)

[What's inside](#whats-inside) · [Get started](#get-started) · [Windows](docs/windows.md) · [Connect models](#connect-models) · [CLI](#leocode) · [How it works](#how-it-works) · [Docs](#documentation)

![L.E.O. Chat with a generated landing page in the live preview](docs/screenshots/hero.jpg)

<sub>Chat, route across models, and preview what you build. Captured from a real QA run.</sub>

</div>

L.E.O. brings your available models into one workspace. Use **Chat** for questions, research, and page previews;
use **L.E.O.C.O.D.E** for coding in your terminal. Both share routing, fallback, budgets, and a per-call usage ledger.
[9Router](https://github.com/decolua/9router) manages supported provider connections; L.E.O. handles task orchestration.

> [!NOTE]
> **Experimental software.** The core paths have live verification, with known routing defects tracked below.
> Model quality, free-tier availability, and cost savings depend on your providers and workload. Database migrations
> are not available yet.

## What's inside

<table>
<tr>
<td width="50%" valign="top">

**Chat that routes for you.** HEAD reads each request, picks a pipeline (Quick, Reviewed, or Deep), and ranks your
models by fit and cost. Failed calls fall back to the next model.

</td>
<td width="50%" valign="top">

**A coding agent in your terminal.** `leocode` plans, delegates to a tree of agents, edits files, runs tests, and asks
before each change.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/chat-reviewed.jpg" alt="A coding request answered in Reviewed mode"></td>
<td valign="top"><img src="docs/screenshots/cli-live-tree.png" alt="The live leocode tree: the root plans while two workers run"></td>
</tr>
<tr>
<td valign="top">

**Web search, built in.** A pinned SearXNG runs next to the app. Chat searches only when a request needs current
information, then cites the pages it read. Nothing to configure.

</td>
<td valign="top">

**A browser the agent can use, safely.** A headless Chromium opens public pages for Chat and `leocode`, behind a proxy
that refuses your computer and private networks. Looking is allowed; clicking and typing ask first.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/settings-search.jpg" alt="Settings → Web search using the built-in search"></td>
<td valign="top"><img src="docs/screenshots/settings-browser.jpg" alt="The built-in Browser connector with its tools set to Allow or Ask"></td>
</tr>
<tr>
<td valign="top">

**Connectors in one click.** Add remote MCP servers from a suggested list: documentation sources need no account;
apps such as Notion and Linear sign in with your own account.

</td>
<td valign="top">

**Every call accounted for.** Tokens, outcomes, and estimated cost per model, role, and chat, from Chat and the CLI.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/settings-connectors.jpg" alt="Settings → Connectors with the Suggested list"></td>
<td valign="top"><img src="docs/screenshots/usage-page.jpg" alt="The usage page with tokens by model, role, and outcome"></td>
</tr>
</table>

More in the [screenshot gallery](docs/gallery.md).

## Get started

| You are on | Use | Guide |
| --- | --- | --- |
| macOS or Linux, for yourself | one `curl` command | [Personal use](#personal-use--one-command) below |
| Windows, for yourself | one PowerShell command (sets up WSL2) | [Personal use](#personal-use--one-command) below · [Windows guide](docs/windows.md) |
| A server, for several people | Docker Compose | [Docker Compose](#docker-compose--host-on-your-server) below |

### Personal use — one command

**macOS, Linux, or WSL2** — in a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.sh | bash
```

**Windows** — in PowerShell (a normal window, not as administrator):

```powershell
irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
```

The installer detects your system (macOS on Apple silicon or Intel, Linux on x64 or arm64, Windows) and installs
only what is missing, all on your computer: it clones L.E.O. into `~/L.E.O`, adds
[uv](https://docs.astral.sh/uv/) and [Node.js 24](https://nodejs.org/) into `~/L.E.O/.tools` when you have no
suitable version (it leaves your own Node.js and uv alone), runs `./setup.sh`, and offers to start L.E.O. On Linux and
WSL2 it also offers to install the agent browser's system libraries (this needs `sudo`). On Windows it first installs
WSL2 with Ubuntu if needed; after the restart and choosing a Linux username, run the same command again. Already
cloned? Run `./install.sh` from the checkout. Run it again at any time; it skips what is done. Options:
`./install.sh --help`.

After that, `./start.sh` in `~/L.E.O` starts L.E.O.

<details>
<summary>Or install by hand</summary>

Install [Node.js 24 LTS](https://nodejs.org/) and [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```bash
git clone https://github.com/albertleooonardi/L.E.O.git
cd L.E.O
./start.sh
```

On Linux and WSL2, install the agent browser's system libraries once after setup (the command is in the
[Windows guide](docs/windows.md#3-get-leo-and-run-it)); without them the built-in **Browser** connector's tools fail.

</details>

The first launch runs `./setup.sh`: it installs the Python environment, builds the app, installs a pinned local
9Router runtime, and installs the `leocode` command. No Docker or separate database service is required.
Open **[127.0.0.1:8000](http://127.0.0.1:8000)**, create your account, and connect a model under **Settings → Models**.
Your password and login belong to this local installation. Google/GitHub login is optional and needs your own OAuth setup.

Setup also downloads two optional extras, and `./start.sh` runs them next to the app:

| Extra | What you get | Turn it off |
| --- | --- | --- |
| **Web search** | A pinned [SearXNG](https://github.com/searxng/searxng) (AGPL-3.0, downloaded, not part of this repository) on `127.0.0.1:8888`. Chat uses it until you enter your own search address. | `LEO_SEARCH=0` · port: `LEO_SEARCH_PORT` |
| **Agent browser** | A headless Chromium (Playwright MCP, about 100 MB) the agent can use from Chat and `leocode`. It appears as the built-in **Browser** connector and opens only public addresses. | `LEO_BROWSER=0` · ports: `LEO_BROWSER_PORT`, `LEO_BROWSER_PROXY_PORT` |

If a download fails, setup prints a warning and the app still starts without that extra.

Keep the app terminal open. In another terminal:

```bash
cd /path/to/your-project
leocode
```

Approve the CLI device on your local L.E.O. website. If `leocode` is not on PATH, run
`/path/to/L.E.O/leocode` instead, or use `uv tool update-shell` and reopen your terminal.
**Ctrl+C** stops the app, worker, and its local model routers; start it again to resume using your saved data.

| Local data | Location |
| --- | --- |
| Accounts, password hashes, chats, settings, model connections, and app usage | `.leo/leo.db` (SQLite) |
| Encryption key for saved L.E.O. credentials | `.leo/secret.key` |
| Each user's provider accounts, router database, and router logs | `.leo/routers/<user-id>/` |
| The agent browser's working files (private, wiped at each start) | `.leo/browser/` |
| CLI sessions, synced models, and CLI usage | `~/.config/leo-cli/` (`LEO_CLI_HOME` overrides it) |
| CLI device token and encryption key | OS keychain, with an owner-only local file fallback |

Back up the entire `.leo/` directory with L.E.O. stopped; keep it private. It is excluded from Git.
Use `./start.sh /path/to/private-data` to choose another app data directory.
If port 8000 is busy, use `LEO_PORT=8001 ./start.sh` and `leocode --server http://localhost:8001`.
Data stays on the machine running L.E.O.; prompts still go to the model providers and external tools you choose.
Use a local model endpoint for local inference. Internet access is needed for initial dependency downloads and hosted providers.

To update, run the install command again (or `git pull`, then `./setup.sh`), then `./start.sh`.

### Docker Compose — host on your server

The Docker version is for self-hosting, multiple accounts, and optional server sandboxes.
You need Docker with Compose. From a checkout:

```bash
cp .env.example .env
# Edit .env and replace LEO_DB_PASSWORD with a strong password.
docker compose up --build -d
```

Open **[localhost:8000](http://localhost:8000)** on that machine, create your L.E.O. account, then connect a provider in
**Settings → Models**. You choose your L.E.O. password during account creation; there is no shared login password.
The database password in `.env` is separate.

```bash
docker compose ps                    # inspect service status
docker compose logs --tail=100 api worker sandboxd
docker compose down                  # stop the stack
```

Compose provides the API, background worker, PostgreSQL, SearXNG, and sandbox service. Web search works with no
setup: Chat uses the bundled SearXNG until you enter another address. Suggested connectors work here too.
Each user's 9Router is created on demand.

**Agent browser on a server (optional).** It runs in its own container with no direct internet access; its only way
out is a proxy that opens public addresses only, and it shares no network with the API or worker, which reach it
through a relay. Turn it on in `.env`:

```dotenv
COMPOSE_FILE=compose.yaml:compose.browser.yaml
# The output of: openssl rand -hex 32 (32 to 128 letters, digits, "-" or "_")
LEO_BROWSER_SECRET=
```

Paste the secret after `=` on its own line; a comment after it would become part of the value. Then run
`docker compose up --build -d` again. Every user's agent browses from the server's IP address, and the
browser image is about 1.3 GB; memory and CPU limits are set with `LEO_BROWSER_MEMORY` and `LEO_BROWSER_CPUS`. See [server hosting](docs/self-hosting.md) for limits and known gaps.

Persistent data uses Docker volumes; see [configuration and backups](docs/configuration.md).
The default ports bind to loopback. For a public domain, configure the exact host/origin, `LEO_API_TOKEN`,
`LEO_PUBLIC_URL`, and an HTTPS reverse proxy using the [server hosting guide](docs/self-hosting.md).
Accounts and databases stay on your server; the local and Docker setups use separate stores by default.

## Connect models

**Settings → Models → Connect provider** is the starting point for all connections.

| Connection | What you do | Where requests go |
| --- | --- | --- |
| **Sign in** | Choose a supported account and complete browser or device-code sign-in. | Your user's 9Router → provider |
| **API key** | Choose a provider, enter its key, then choose models from the catalog. | Your user's 9Router → provider |
| **Local or custom server** | Enter the endpoint and model ID; add a key if required. | Directly to that endpoint |

After connecting, use **Choose models** to enable the models L.E.O. may use. OpenRouter starts with **Free only**
selected. Use **Edit** to adjust a model's tier, skills, or price. Paid models also require
**Settings → Routing → Allow paid API usage**.

Supported account options include ChatGPT (Codex), GitHub Copilot, Kiro, Kimi, Kilo Code, Qoder, Grok CLI, and
Z.ai GLM Coding. API-key options include OpenRouter, Gemini, OpenAI, Anthropic, DeepSeek, Groq, Mistral, xAI, and Cohere.
Account availability and provider restrictions apply; see the [connection reference](docs/configuration.md#configuration-reference).

### Where is 9Router running?

**Personal install:** L.E.O. starts one loopback-only Node process per user on a saved available port. Its database is
under `.leo/routers/<user-id>/db/`, its address is recorded in `endpoint.json`, and diagnostics go to `router.log`.
The app restores these processes on restart. There is no separate router password to enter in the normal connection flow.

In the managed Compose setup, **each user has a separate Docker container**, named `leo-router-<user-id>`.
It listens on port **20128 inside Docker**, on the `leo-routers` network. Its port is not published to your computer,
so `http://localhost:20128/dashboard` is not the managed router's dashboard URL.

```bash
docker ps --filter name=leo-router --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
# Replace USER_ID with the ID from the container name shown above:
docker logs --tail=100 leo-router-USER_ID
```

In Models settings, **Refresh** checks connectivity. Then send a short message and inspect **Usage** to verify that a
model request completed. A healthy router can still encounter an upstream rate limit or an expired provider sign-in.
If the router is unavailable, check the local `router.log`, or Docker and `sandboxd` logs for a hosted install.

Existing direct providers can use **Move to 9Router** while preserving model settings and usage history. Local and
custom endpoints remain available. See [provider setup and credentials](docs/configuration.md).

## Search, browser, and connectors

**Web search.** Chat searches your SearXNG only when a request needs current information (or when you turn on 🌐
**Search** for one message), reads the top pages, and cites them as [n]. The search itself costs no model tokens; the
pages it reads do. To use your own SearXNG, enter its address under **Settings → Web search**.

**The agent browser.** The built-in **Browser** connector gives models a real headless Chromium. Each chat run, and
each `leocode` process, gets its own private browser session: a chat's closes when its run ends (it survives waiting
for your approval), and a `leocode` one after 15 minutes without use.

| Tools | Starts at |
| --- | --- |
| Look: open a page, go back, snapshot, screenshot, tabs, wait, console and network logs | **Allow** |
| Act: click, type, fill forms, select, drag, press keys, run JavaScript in the page | **Ask** |
| Running code on your computer, uploading your files, drag-and-drop of files | **Blocked** (not offered at all) |

Its traffic goes through L.E.O.'s egress proxy, which opens public addresses only: it refuses `localhost`, this
computer's own addresses, private networks, and link-local addresses. The browser's endpoint needs a secret:
`./start.sh` makes a new one at every start, and Docker uses the fixed `LEO_BROWSER_SECRET` from `.env`. Known gaps (a
LAN device reached through the router's public address, routed subnets on another /64, a cloud server's own public IP)
are listed in [configuration](docs/configuration.md#personal-installation).

**Connectors.** Any remote MCP server can be added by URL. **Suggested** lists five that need no account (Context7,
DeepWiki, Microsoft Learn, Cloudflare Docs, Hugging Face) and nine that sign in with your account (Notion, Linear,
Sentry, Atlassian, Vercel, Supabase, Stripe, Canva, Figma), marked **not tested yet** until verified with a real account.

## L.E.O.C.O.D.E

The same engine, working in your project folder. Sign in to your L.E.O. server, sync models, and describe a task.

```bash
# ./start.sh installs this command on first use; ./setup.sh installs it separately.
cd my-project
leocode
```

Or install the npm launcher with `npm install -g leo-orchestrator`.

```bash
leocode -p "Fix the failing tests"    # one task
leocode --worktree                   # a separate Git worktree
leocode resume                       # continue the last session
```

![The compact L.E.O.C.O.D.E welcome screen](docs/screenshots/cli-welcome.png)

| Command | Purpose |
| --- | --- |
| `/models` · `/models add` | Inspect or connect models; filter with `/models <search>`. |
| `/tree` | Inspect delegation, roles, and task status. |
| `/usage` · `/cost` | See model usage and session cost. |
| `/context` | Inspect context usage. |
| `/theme` | Choose a theme, including terminal colors and monochrome. |
| `/help` | Find commands and keyboard controls. |

The CLI asks before edits and commands by default. It works with your local permissions; it is not a sandbox.
For 9Router models, requests pass through L.E.O. using the CLI device token, while upstream keys stay on the server.
Local/custom models and older direct connections use their configured endpoints. Transcripts stay on your computer;
usage totals sync to the server. Chat connectors, including the built-in Browser, are available to `leocode` too.

**[Read the CLI guide →](leo-cli/README.md)** for sign-in, approvals, `@file` attachments, skills, MCP, and shortcuts.

## How it works

### Route → execute → check

```mermaid
flowchart LR
    Task["Your request"] --> Head["HEAD<br/>rules: skill + difficulty"]
    Head --> Mode{"Pipeline"}
    Mode --> Quick["Quick<br/>generate + static checks"]
    Mode --> Reviewed["Reviewed<br/>generate + review + repair"]
    Mode --> Deep["Deep<br/>plan + dependent tasks + synthesis"]
    Quick & Reviewed & Deep --> Calls["Guarded model calls<br/>budgets · fallback · checkpoints"]
    Calls --> Router["9Router<br/>managed providers"]
    Calls --> Direct["Local / custom endpoints"]
```

HEAD classifies requests without spending model tokens. The engine ranks eligible models using saved capabilities,
tier, skill, cost, and preferences, then tries alternatives when a request fails. You can inspect the route and usage.

**Deep mode** accepts one to three tasks with dependencies only on earlier tasks, forming a bounded directed acyclic
graph (DAG). Task classification and ranking are deterministic for a given configuration. Model-generated plans,
answers, and reviews are not. Model tiers are editable metadata heuristics, not benchmarked intelligence scores.

### TSATM — a tree for coding tasks

The CLI's tree-structural agentic task management separates coordination from execution:

```mermaid
flowchart TB
    Root["Root · strong<br/>plan and review"] --> Manager["Manager · standard<br/>delegate and review"]
    Manager --> Worker["Worker · light<br/>edit files and run tests"]
    Worker -. "results + recorded evidence" .-> Manager
    Manager -. "reviewed result" .-> Root
```

Available model tiers determine tree depth; a single-tier setup can work alone. In a multi-level tree, parent roles
read, delegate, and review, while workers edit and run commands. Shared budgets, bounded retries, execution evidence,
and checkpoints constrain the run. The optional server/web agent uses a flat lead-and-subagent structure.

### Tools around the models

```mermaid
flowchart LR
    Models["Your models"] --> Search["Web search<br/>SearXNG"]
    Models --> Browser["Agent browser<br/>headless Chromium"]
    Models --> MCP["Connectors<br/>remote MCP servers"]
    Browser --> Proxy["Egress proxy<br/>public addresses only"]
    Proxy --> Web["The public web"]
```

**[Explore the architecture and algorithms →](docs/architecture.md)**

## Verification

Latest recorded audit: **11 November 2026**; search, browser, and connectors checked **27–29 November 2026**.

| Area | Observed result |
| --- | --- |
| Automated suite | **652 passed**, 45 optional tests skipped (live Docker sandbox, live browser, and live Docker browser checks). |
| Agent browser safety | Opt-in live test: **26 passed** on macOS. It opens public pages and refuses this computer, its other addresses, private networks, local files, and redirects to them. |
| Agent browser in Docker | Opt-in live test: **10 passed** on Docker Desktop (macOS); Linux Docker Engine is not verified yet. Public pages load; the Docker host, other containers, `127.0.0.1`, cloud metadata, and private ranges are refused; the browser's container cannot connect to the API or the worker (the gateway check only proves anything on Linux, where something listens there); blocked tools are absent; a wrong secret gets 404; the secret stays out of the logs. |
| Fresh clone | Setup installed search and the browser; Test search returned results; the Browser opened example.com and was refused `127.0.0.1:8000`. |
| Live 9Router calls | Native tool calls passed for Codex, Grok, and three OpenRouter models. |
| Live TSATM | Root → manager → worker completed across three tiers; all 8 structural checks passed. |
| Generated code | 6 worker tests and 2 independent acceptance tests passed. |
| Failure cascade | Gemma was rate-limited; Nemotron took over and returned `QA_OK`. |
| Budget resume | Completed on call 15 after one extension, with no repeated worker calls. |

**Two policy defects remain:** a pinned reviewer can review its own answer, and an insufficient light specialist can
outrank a stronger fallback model. The audit reproduces both. The live tree used 92,389 tokens for a small task;
efficiency against a single strong model remains unproven. The Windows guide and the nine sign-in connectors have not
been verified on real hardware or accounts yet.

[Full QA report](docs/qa/algorithm-verification-2026-11-11.md) ·
[Personal-install verification](docs/qa/personal-install-2026-11-11.md) ·
[Search, browser, and connectors check](docs/qa/personal-install-extras-2026-11-27.md) ·
[Machine-readable evidence](docs/qa/algorithm-verification-2026-11-11.json) ·
[Historical benchmarks](docs/benchmarks.md)

## Project status

L.E.O. is under active development. Chat, the CLI, managed model connections, research, the agent browser, usage
tracking, and checkpoint recovery have test coverage. Live verification is a sample of those flows, not a guarantee for
every provider or task.

Current priorities:

- Enforce reviewer independence and correct insufficient-tier fallback ranking.
- Reconcile saved model profiles with discovery metadata and verified tool support.
- Benchmark TSATM against a flat agent and reduce coordination overhead.
- Add database migrations before shared deployments.

## Development

```bash
make install                         # personal setup: dependencies, router, search, browser, app build, and CLI
make check                           # backend/CLI tests + frontend type check
make build                           # frontend production build
```

```bash
# Optional live checks (they download or contact public sites):
LEO_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_live.py -v
# The agent browser in Docker (builds the images; needs a running Docker):
LEO_DOCKER_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_docker.py -v
# Reproduce the routing policy audit; currently exits 1 for the two known defects.
uv run python -m benchmarks.algorithm_qa --output /tmp/leo-policy-qa
```

Regular tests use mocks and do not call live model providers. Optional network checks consume provider quota;
see the [QA reproduction guide](docs/qa/algorithm-verification-2026-11-11.md#reproduction-and-artifacts).
API documentation is available at `/api/docs` while the server is running.

## Documentation

| Guide | Contents |
| --- | --- |
| [Windows guide](docs/windows.md) | WSL2 setup from a fresh PC, `leocode` in Ubuntu or PowerShell, and troubleshooting. |
| [CLI handbook](leo-cli/README.md) | Installation, sign-in, commands, approvals, skills, and MCP. |
| [Configuration and operations](docs/configuration.md) | Accounts, providers, search, the agent browser, connectors, limits, MCP, security, and backups. |
| [Server hosting](docs/self-hosting.md) | Docker setup, the optional agent browser, HTTPS, persistent volumes, backups, and updates. |
| [Architecture and algorithms](docs/architecture.md) | HEAD, ranking, dependency plans, TSATM, durability, stack, and source map. |
| [Algorithm QA](docs/qa/algorithm-verification-2026-11-11.md) | Live evidence, known defects, scope, and reproduction. |
| [Historical benchmarks](docs/benchmarks.md) | Previous comparisons, methodology, and benchmark commands. |
| [Screenshot gallery](docs/gallery.md) | Chat, settings, connectors, usage, and terminal examples with context. |
| [Product requirements](spec-driven.md) | Product scope and requirements. |

**Using L.E.O. with another agent?** The stdio MCP server provides `leo_ask`, `leo_route`, `leo_usage`, and `leo_models`.
See [MCP setup](docs/configuration.md#configuration-reference).

---

**License:** [MIT](LICENSE). You may use, modify, and redistribute L.E.O., including commercially, under that license.
Dependencies and connected providers retain their own licenses and terms; see [third-party notices](THIRD_PARTY.md).
