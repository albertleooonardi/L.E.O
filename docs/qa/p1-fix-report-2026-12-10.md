# P1 fixes: what was done and what was not — 2026-12-10

Follows [production-review-2026-12-10.md](production-review-2026-12-10.md), section 3. Nothing is committed yet: the
changes are in the working tree on `personal-install-extras`, together with the earlier uncommitted P0 work.

**Tests:** `uv run pytest` gives **733 passed, 46 skipped, 0 failed** (before: 695 passed). The 46 skips need a running
Docker daemon, which was off on this machine. `pip-audit` on the lock finds no vulnerabilities. `npm run build` in
`frontend/` passes. actionlint passes on the new workflow.

## Status at a glance

| # | Finding | Status |
|---|---|---|
| 3.1 | Forwarded headers trusted from anyone (Railway) | **Fixed**, with one thing to check on a real Railway deploy |
| 3.2 | sandboxd falls back to a public token | **Fixed** |
| 3.3 | Worker runs one run at a time | **Fixed** |
| 3.4 | SSRF through model connection URLs | **Fixed**, apart from DNS rebinding (P2 item 10) |
| 3.5 | `cryptography` pinned below the fixed versions | **Fixed** (went to 50, not 49) |
| 3.6 | No CI for the test suite | **Added**, but it has **not run on GitHub yet** |

## What was done

### 3.1 Forwarded headers
- `deploy/start.sh`: `--forwarded-allow-ips '*'` is gone. Forwarded headers are now trusted only from loopback, the
  private ranges (10/8, 172.16/12, 192.168/16, fc00::/7) and carrier-grade NAT (100.64/10). You can set an exact range
  with `LEO_FORWARDED_ALLOW_IPS`. uvicorn now takes the address the proxy saw, not the first one the client wrote.
- Login now has a second limit per account: 50 failures in 15 minutes across all addresses. Changing addresses no longer
  gets around the per-address limit of 10.
- Tests: rotating client addresses locks the account, and other accounts keep working. The start script's trust list
  rejects a direct client and takes the proxy's address from a spoofed `X-Forwarded-For`.

### 3.2 sandboxd token
- sandboxd refuses to start when the token is empty, shorter than 32 characters, or `leo-local-development`.
- `compose.yaml` now requires `LEO_SANDBOX_TOKEN`. Compose stops with "set LEO_SANDBOX_TOKEN in .env…" when it is
  missing. `.env.example` no longer ships a value.
- sandboxd now sits only on a new `sandbox-control` network, shared with the API and the worker. SearXNG, Postgres and
  egress can no longer reach it. It still has a route out for `git clone`/`push`.
- README, `docs/self-hosting.md`, and the test helpers have been updated. Tests cover the token check, the Compose
  requirement, and the network membership.

### 3.3 Worker concurrency
- One worker now runs up to `LEO_WORKER_CONCURRENCY` runs at once (default 4).
- One user may hold at most `LEO_WORKER_PER_USER` of them (default 2). This is counted across all workers through the
  database, so it still holds with `--scale worker=N`. Runs waiting for an approval do not count.
- When one run fails, the error is logged and the worker keeps going. When the worker stops, it cancels its runs, and
  another worker resumes them once their leases expire.
- New index `ix_runs_claim` on `runs(status, lease_until, created_at)`.
- A guard found in review: the worker never claims a run it is still working on, even if that run's lease expired.
- Tests: 7 in `tests/test_worker_concurrency.py`.

### 3.4 SSRF through model connections
- New `backend/model_urls.py`. Unless private addresses are allowed, a model URL must resolve only to public addresses.
  The user's own 9Router is always allowed.
- New setting `LEO_ALLOW_PRIVATE_MODELS`:
  - Unset: allowed when `LEO_API_TOKEN` is empty (loopback-only installs, so Ollama keeps working), refused when it is set.
  - `1` or `0` forces either way.
- The check runs in four places:
  - saving or editing in Settings;
  - **Test**;
  - **Discover**;
  - **Adopt with check**.
- Every run checks the address again before each model call. That also blocks private addresses saved before this
  change.
- The CLI's `/api/cli/connections` deliberately does not check at save time: the CLI calls those models from the user's
  own computer. The server still checks before it calls one itself.
- Tests: 18, covering the internal hosts from the review (sandboxd, postgres, 127.0.0.1, `[fd00:ec2::254]`, decimal IP,
  a DNS name pointing inside, IPv4-mapped IPv6), the router exception, the defaults, the API, and runs.

### 3.5 Dependencies
- `cryptography>=50,<51`, now locked at **50.0.2**. The review suggested `<50`. But with 49.0.0, `pip-audit` reported a
  newer advisory, PYSEC-2026-3552, that is fixed only in 50.0.0. So the bound is 50.
- `opentelemetry-api` goes from 1.45.1 to 1.46.1. It brings one harmless deprecation warning from FastAPI.

### 3.6 CI
- New `.github/workflows/ci.yml` with four jobs:
  - pytest on Ubuntu and macOS;
  - the frontend build;
  - `pip-audit` plus `npm audit --omit=dev --audit-level=high` for frontend, local-router, and browser;
  - a Docker job that starts sandboxd with a generated token and runs the sandbox and agent-browser Docker tests.

## What is still not done, and why

1. **The CI workflow has not run on GitHub.** Nothing was committed or pushed. A commit or push needs your go-ahead.
   - What I checked locally: actionlint, the audit commands, the frontend build, and pytest.
   - What I could not check: the macOS runner and the Docker job.
   - The Docker job is the most likely to need a fix on its first run: it builds images and reaches the internet.
2. **The 46 Docker tests were not run here.** The Docker daemon was off on this machine, so the compose network change and
   the token check were tested only through `docker compose config` and unit tests.
   - Risk: sandboxd now lives on its own network.
   - What to check: when the Docker job (or `docker compose up`) first runs, confirm that the API reaches
     `http://sandboxd:8100` and that per-user routers start.
3. **Railway's proxy address is not documented.** Railway publishes no source range for its edge. Forum answers say
   100.64.0.0/10 is what people observe, but that it is not a guarantee.
   - If the edge ever connects from outside the trusted list, nothing becomes spoofable. But every visitor then looks
     like the proxy:
     - the per-address login limit becomes a per-username limit for everyone;
     - `request.url.scheme` reads `http`, so session cookies lose `Secure` and OAuth callbacks are built as `http`
       unless `LEO_PUBLIC_URL` is set.
   - What to check after the next Railway deploy: one sign-in, and the client address in the logs. If it looks wrong,
     set `LEO_FORWARDED_ALLOW_IPS`.
4. **DNS rebinding is still possible for model URLs.** The check resolves the name, then httpx resolves it again when it
   connects. A hostile DNS server can answer differently the second time. This is review item 10 (P2): the fix is to
   connect to the checked IP and keep the Host header and SNI. That changes the provider HTTP client, which is beyond a
   P1 fix. IP literals and stable names are fully covered.
5. **The account lockout can be used to lock someone out.** Anyone can block an account's password sign-in for 15
   minutes with 50 wrong guesses. This is the trade-off the review asked for: rotating addresses must not give
   unlimited guesses. OAuth sign-in is not affected. Storing failures in the database with a cap is review item 20 (P3).
6. **Existing Compose installs need one manual step.** Anyone whose `.env` still has `leo-local-development` or no
   `LEO_SANDBOX_TOKEN` must set one before the next `docker compose up`. Compose (or sandboxd) now stops with a clear
   message. This is intended, but it changes behaviour.
7. **Worker database calls still block the event loop.** With 4 runs in one process, the store's synchronous calls take
   turns on one event loop. Each call is short, so this only matters at a much larger scale. Moving them to threads
   belongs with the SSE threadpool work (P2, section 4.2).
8. **The review's npm findings are P3.** There are 4 moderate (frontend) and 1 low (local-router), all below the CI
   threshold of high. They were not changed.
