# Host L.E.O. on your server

[← README](../README.md) · [Configuration reference](configuration.md)

Personal installs use `./start.sh`, SQLite, and local 9Router processes. For a shared or remote installation,
Docker Compose runs the app, background worker, PostgreSQL, model routers, search, and optional sandbox services, but
not the personal install's agent browser.
No hosted L.E.O. account or external managed database is required.

## Start the Docker version

```bash
git clone https://github.com/albertleooonardi/L.E.O.git
cd L.E.O
cp .env.example .env
```

Edit `.env`: replace the development values for `LEO_DB_PASSWORD`, `LEO_SANDBOX_TOKEN`, and `SEARXNG_SECRET`.
For the initial loopback-only bootstrap, leave `LEO_API_TOKEN` empty and retain the default loopback host settings. Then:

```bash
docker compose up --build -d
docker compose ps
curl --fail http://127.0.0.1:8000/api/health
```

Create the first account on the loopback website before enabling the public hostname. On a remote server, use an
SSH tunnel (`ssh -L 8000:127.0.0.1:8000 user@your-server`) and open `http://localhost:8000` on your computer.
Registration is restricted by default; the first user is the administrator.
`LEO_ALLOW_REGISTRATION=true` enables public registration if you choose it. The app account password is selected on
the website; it is separate from the PostgreSQL password and internal router passwords.

## Use a public domain

Compose intentionally binds HTTP to `127.0.0.1:8000`. Put an HTTPS reverse proxy on the same host in front of it.
For example, set these variables for your own domain:

```dotenv
LEO_PUBLIC_URL=https://leo.example.com
LEO_ALLOWED_HOSTS=leo.example.com,localhost,127.0.0.1
LEO_ALLOWED_ORIGINS=https://leo.example.com
```

After creating the owner account, set `LEO_API_TOKEN` to a separate strong admin token and restart Compose.
Keep it set when using non-loopback hostnames. A Caddy configuration on the host can proxy to L.E.O.:

```caddyfile
leo.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Configure DNS for your server and allow the proxy to obtain its TLS certificate. A proxy running in another container
needs access to the app's Docker network rather than its own `127.0.0.1`. Preserve streaming responses for chat events.
The built-in ChatGPT/Codex browser callback uses `localhost:1455`, so that sign-in flow requires a local installation
or an SSH tunnel from the browser machine to the server. Device-code providers use the displayed verification link.

The CLI connects with `leocode login --server https://leo.example.com`. App accounts, chats, provider credentials,
and the database remain on your server. CLI transcripts remain on each CLI user's own computer; usage totals sync back.

## Persistent storage and backups

| Store | Docker location |
| --- | --- |
| Accounts, chats, settings, usage, and model connections | PostgreSQL volume `postgres-data` |
| L.E.O. encryption key | `leo-data` volume mounted at `/app/.leo` |
| Provider accounts and router databases | Per-user volumes named `leo-router-<user-id>` |

Volume names for Compose services usually include the project prefix. Inspect actual names with `docker volume ls`.
Back up PostgreSQL using its backup tools, the encryption key, and **all** per-user router volumes as one recoverable set.
For a consistent filesystem snapshot, stop the services and router containers before copying their data.
Keep `.env` private and retain any configured `LEO_ENCRYPTION_KEY`. Do not publish backups or commit them to Git.
An existing personal `.leo/` database is not automatically imported into PostgreSQL.

`docker compose down` preserves named volumes. `docker compose down -v` removes Compose-managed volumes and is a data-reset
operation; per-user router containers and volumes are created separately by `sandboxd`.

## Updates and diagnostics

```bash
git pull --ff-only
docker compose up --build -d
docker compose logs --tail=100 api worker sandboxd
```

Back up before updating: schema migrations are not available yet. The personal launcher and Compose should not both
use port 8000 on the same host. Web search works with no setting: Compose runs SearXNG (pinned to one release) and the
API and worker use `http://searxng:8080` while **Settings → Web search** is empty; an address saved there wins. Host
Ollama is available through `http://host.docker.internal:11434/v1` where Docker provides that host mapping.

**Settings → Connectors → Suggested** works on a server too: every suggested service is a public HTTPS address.

## Agent browser in Docker (optional)

The built-in **Browser** connector (a headless Chromium the agent can drive through Playwright MCP) is off in Compose
until you turn it on. Add two lines to `.env`:

```bash
COMPOSE_FILE=compose.yaml:compose.browser.yaml
LEO_BROWSER_SECRET=   # paste the output of: openssl rand -hex 32
```

then run `docker compose up --build -d`. Every user then sees **Browser** in Settings → Connectors. To turn it off again,
remove the `COMPOSE_FILE` line and run `docker compose up -d --remove-orphans`. With `COMPOSE_FILE` set and no secret,
Compose stops with `set LEO_BROWSER_SECRET in .env to enable the agent browser`.

`compose.browser.yaml` adds two services and one network:

- `browser`: Playwright MCP 0.0.86 and Playwright's pinned headless Chromium shell, as a non-root user on a read-only
  image. Its only network is the internal `browser` network, which has no route out. Snapshots, screenshots and
  temporary browser profiles live in memory (tmpfs) and are gone at every restart. No host ports.
- `browser-egress`: L.E.O.'s egress proxy in any-host mode, on the browser network and the default one. It is the
  browser's only way out and connects only to public addresses: loopback, private ranges (including Docker's own
  `172.16.0.0/12` networks and the other containers), link-local and cloud metadata (`169.254.169.254`), shared
  address space and `host.docker.internal` are refused, after its own DNS lookup. Chromium resolves no name itself.
- The API and worker join the browser network and reach the browser at `http://browser:8931/<LEO_BROWSER_SECRET>/mcp`.
  The secret keeps other containers on that network (only api, worker and browser-egress are there) from driving the
  browser; Settings and `leocode` never show it. Requests from web pages, other paths and other host names are refused.

**Resources.** The browser image is about 1.3 GB (Chromium and its system libraries); its first build downloads Chromium (about
100 MB) and those libraries. The container is limited to `LEO_BROWSER_MEMORY` (default `2g`) and `LEO_BROWSER_CPUS` (default `2`); every
open chat run or `leocode` session holds one browser context.

**What it does not cover.**

- Anything reachable at this server's own public IP address stays reachable: that address is public, so the proxy lets
  it through. Bind services you do not want the browser to reach to loopback or a private address, or firewall them;
  Compose's own ports are on `127.0.0.1` by default. On clouds with 1:1 NAT (AWS Elastic IP, GCP external IP) the same
  holds for the instance's public IP, and Azure's `168.63.129.16` is public too.
- The browser browses from this server's IP address for every user, so sites see one address for all of them and
  rate limits or blocks apply to all of them together.

Server-side code execution remains optional (`LEO_SERVER_AGENT=1`) and uses Docker sandboxes. Local coding is handled
by L.E.O.C.O.D.E, which runs with the CLI user's own permissions and approval controls.
