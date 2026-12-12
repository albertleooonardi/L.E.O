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

Edit `.env`: replace the development values for `LEO_DB_PASSWORD` and `SEARXNG_SECRET`, and set `LEO_SANDBOX_TOKEN`
to the output of `openssl rand -hex 32`. Compose stops with "set LEO_SANDBOX_TOKEN in .env" until it is set, and
sandboxd refuses a value shorter than 32 characters or the old default `leo-local-development`: sandboxd holds the
Docker socket, so its token guards root on the host.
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

Compose does not install the `leocode` command: each CLI user installs it on their own computer with
[uv](https://docs.astral.sh/uv/getting-started/installation/) and Git, using
`uv tool install "git+https://github.com/albertleooonardi/L.E.O#subdirectory=leo-cli"` (then `uv tool update-shell`
and a new terminal if `leocode` is not found). On Windows, see [the Windows guide](windows.md#prefer-leocode-in-powershell).
The CLI connects with `leocode login --server https://leo.example.com`; on the server machine itself it uses
`http://localhost:8000` by default. App accounts, chats, provider credentials,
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
until you turn it on. Add these lines to `.env`:

```bash
COMPOSE_FILE=compose.yaml:compose.browser.yaml
# The output of: openssl rand -hex 32 (32 to 128 letters, digits, "-" or "_")
LEO_BROWSER_SECRET=
```

Paste the secret right after `LEO_BROWSER_SECRET=`, with nothing else on that line: Compose reads a comment after the
value as part of it. Then run `docker compose up --build -d`. Every user then sees **Browser** in Settings →
Connectors. To turn it off again, remove the `COMPOSE_FILE` line and run `docker compose up -d --remove-orphans`.

- With `COMPOSE_FILE` set and no secret, every Compose command (`up`, but also `ps`, `logs` and `down`) stops with
  `set LEO_BROWSER_SECRET in .env to enable the agent browser`.
- A secret that is set but not 32 to 128 letters, digits, `-` or `_` passes Compose; the `browser` container then
  exits and restarts, and `docker compose logs browser` shows `LEO_BROWSER_SECRET must be 32 to 128 letters, digits,
  "-" or "_"`.
- The **Browser** connector is shown whenever the browser file is on, even while the `browser` container is down or
  restarting; its tools then fail with a connection error. `docker compose ps browser` and `docker compose logs browser`
  show why.

`compose.browser.yaml` adds three services and two internal networks:

- `browser`: Playwright MCP 0.0.86 and Playwright's pinned headless Chromium shell, as a non-root user on a read-only
  image. Its only network is the internal `browser` network, which has no route out. Snapshots, screenshots and
  temporary browser profiles live in memory (tmpfs) and are gone at every restart. No host ports. Chromium runs
  without its own sandbox, so the container is the boundary: its network holds only the proxy and the relay below,
  and neither the API nor the worker.
- `browser-egress`: L.E.O.'s egress proxy in any-host mode, on the browser network and the default one, listening only
  on the browser network. It is the browser's only way out and connects only to public addresses: loopback, private
  ranges (including Docker's own `172.16.0.0/12` networks and the other containers), link-local and cloud metadata
  (`169.254.169.254`), shared address space and `host.docker.internal` are refused, after its own DNS lookup. Chromium
  resolves no name itself.
- `browser-relay`: a plain TCP relay, the only way from the API and worker to the browser. The API and worker join the
  internal `browser-control` network (only they and the relay are on it) and reach the browser at
  `http://browser-relay:8931/<LEO_BROWSER_SECRET>/mcp`. The relay listens only on `browser-control`, so the browser
  cannot reach it, and it reads no secret. The endpoint refuses requests from web pages, other paths and other host
  names.

**The secret.** It keeps anything that can reach the endpoint but is not L.E.O. (another container on these networks)
from driving the browser. Settings and `leocode` show the address as `http://browser-relay:8931/…/mcp`, and the app
writes it to no log. It is not hidden from whoever runs Docker on this server: it is in `.env`, in
`docker compose config`, in `docker inspect` of the `browser`, `api` and `worker` containers (their environment), and
in those containers' process environment. To change it, edit `.env` and run `docker compose up -d`.

**Docker's address pools.** The refusals rely on every container address being private. If you set custom
`default-address-pools` in Docker's `daemon.json`, keep them inside private ranges (`10.0.0.0/8`, `172.16.0.0/12`,
`192.168.0.0/16`); a pool in public address space would make the other containers look public to the proxy.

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
