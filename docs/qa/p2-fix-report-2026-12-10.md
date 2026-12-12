# L.E.O. production P2 follow-up

Source [Production QA and code review dated 2026-12-10](production-review-2026-12-10.md).

## Fixes

| Finding | Result |
|---|---|
| **9 — Frame protection** | Added CSP `frame-ancestors 'none'`, `object-src 'none'`, and `base-uri 'self'`, plus `X-Frame-Options: DENY` and HSTS on HTTPS responses. |
| **10 — DNS rebinding** | Public web fetches, MCP requests and server-side MCP OAuth calls, and public model requests connect to a resolved and validated numeric address while retaining the original HTTP Host and TLS server name. Web redirects are validated at each hop. Existing administrator-configured private access and managed local services keep their dedicated paths. |
| **11 — Legacy session cookie** | The legacy endpoint issues an expiring random session backed by a stored digest. Logout revokes it, and rotating the admin token invalidates it. Bearer authentication still works for scripts. Users with an old cookie need to sign in again. |
| **12 — Session and device lifecycle** | Password updates revoke other sessions in the same transaction. A selectable option signs out CLI devices and is enabled by default. Devices renew a 90-day inactivity window on successful authentication. Settings shows last use. |
| **13 — SSE polling** | Moved database reads to the thread pool. Status reads are at most once a second per stream. Idle event polling backs off to one second and terminal streams drain pending events before closing. |
| **14 — Workspace archives** | Uploads enforce the byte limit while reading the request. Upload, download, and clone use temporary files with chunked transfer and entry-by-entry copying. Sandboxd streams the Docker export response. |
| **15 — Data retention** | Added opt-in retention for streamed events, raw usage, terminal runs, and labelled stopped workspace volumes. The worker also clears expired pending CLI sign-ins. See the [retention settings](../configuration.md#data-retention-and-schema-upgrades). |
| **16 — Schema revisions** | Replaced unversioned startup schema edits with transactional SQLAlchemy revisions tracked in `leo_schema_version`. SQLite serializes writers and PostgreSQL uses a transaction-scoped advisory lock. |
| **17 — Run credentials** | Run snapshots retain connection IDs and routing metadata. The worker loads the current key from the connection before calling it and skips connections whose endpoint, protocol, or model changed. A revision removes encrypted key copies from existing run records. |
| **18 — Usage aggregates** | Cached per-model counts and averages for 60 seconds per process and indexed calls by status and model. |
| **Dependency advisory in section 5** | The existing lock and installed environment both have `opentelemetry-api 1.46.1`, above the source review's fixed version of 1.45.2. No dependency change was needed for this item. |

## Review

Reviewed session issuance, revocation, and token lifetimes. Traced the outbound request paths
from URL policy through HTTP transport and TLS identity. Checked the SSE terminal-event ordering,
the archive flow across API, sandboxd, and Docker, and the database upgrade and retention paths.

The schema upgrades use the shared Store so that server and CLI databases follow the same
version sequence. Retention defaults to zero because deleting existing user history or workspace
files requires an explicit operator policy.

## Tests

- The full suite with localhost access recorded **737 passed, 46 skipped, 4 failed**.
  Three CLI account tests encountered an allowance reporting method that was absent when
  the run started. The fourth tested a shared quota using an unscoped lookup while a
  separate change was making quota lookups per account.
- A later targeted run against the updated workspace recorded **137 passed, 1 failed**.
  The three CLI account failures cleared. The remaining failure is
  [`test_an_account_limit_comes_back_at_its_time`](../../leo-cli/tests/test_tree.py),
  which calls `blocked_quotas()` without an account ID after the separate quota change
  began storing limits by account. All eight new P2 tests passed in this run.
- The Docker tests were skipped because the Docker daemon socket was unavailable.
- Focused regression run passed 37 tests, including eight new P2 tests and the existing
  workspace lifecycle, sandbox, and routing-usage tests.
- The Astro build produced all six pages. `astro check` reported zero errors, zero warnings,
  and two hints in existing code.
- Compose configuration validation, Python bytecode compilation, and `git diff --check` passed.

## Remaining work and reasons

- **Strict app-wide `default-src 'self'` and live browser verification.** The P2 clickjacking
  control is present. The wider resource policy requires validating Astro's inline scripts and
  the sandboxed canvas. The automated header check covers the framing directives and HSTS.
- **PostgreSQL SSE load probe and push notifications.** The polling changes have regression
  coverage for ordered replay and terminal events. A live PostgreSQL migration test and load test remain open because a PostgreSQL server was unavailable.
  Polling remains the transport, so there is no `LISTEN/NOTIFY` infrastructure to operate.
- **Archive streaming and Docker verification.** Browser ZIP downloads begin after conversion
  to a temporary file, so very large workspaces still need temporary disk capacity. No peak-memory benchmark was run. The git-push
  bundle uses a separate path outside the upload/export/clone change.
- **Retention rollout.** Existing deployments must choose retention days. The workspace cleanup
  targets volumes attached to labelled stopped containers. Detached volumes need an operator
  decision because their last workspace activity cannot be inferred reliably from Docker alone.
- **Credential retirement.** The migration removes live row copies. It cannot erase existing
  backups, WAL or database remnants, or provider keys already copied to a CLI. Production
  token and provider-key rotation require control of those credentials.
- **CLI quota assertion.** The latest failing assertion belongs to the separate allowance
  changes in the shared workspace. The P2 patch leaves the quota behavior and its tests as
  they were found on the final rerun.
- **Deployment and backlog.** No production deployment or GitHub CI run was requested. The
  earlier P0/P1 follow-up and the source review's P3 backlog are outside this patch. The P2
  dependency was verified against the lock and installed version. A fresh repository-wide
  vulnerability audit was outside this follow-up.
