# L.E.O. code review

Reviewed the December 12, 2026 worktree at baseline `1e3609b`, including local changes and new source files. The review prioritized run recovery, agent tools, account and CLI sync, usage and allowance reporting, and the frontend and deployment paths that support them.

| Severity | Findings | Criteria |
| --- | ---: | --- |
| High | 2 | Cross-account disclosure or unintended external side effects |
| Medium | 3 | Persistent reporting errors, stalled reporting, or degraded availability |
| Low | 2 | Operational maintenance or misleading UI feedback |

## High

### H1. Pending CLI usage can be uploaded to a different account after sign-in

The CLI stores runs under one fixed local user. Signing out removes synced connections and the device token, while queued usage stays in the local database. A later sign-in installs a new token, and subsequent reporting selects outstanding calls for the same local user. The server attributes those entries to the account associated with the new token. If the previous account had queued calls during an outage, the next account can receive its session identifiers, model names, timestamps, token counts, and costs.

Bind the upload queue and cursor to the server origin and stable remote account ID. Keep unbound or legacy records local until their ownership can be established. Add a regression test that queues calls offline, switches accounts, and verifies that each account receives only its own records.

[Local user](../../leo-cli/leo_cli/account.py#L160) · [Sign-in](../../leo-cli/leo_cli/account.py#L213) · [Sign-out](../../leo-cli/leo_cli/account.py#L407) · [Queue selection](../../leo-cli/leo_cli/account.py#L437) · [Server attribution](../../backend/api.py#L1173)

### H2. Recovery can repeat a tool call whose side effect already happened

The agent executes the tool before saving its result to the transcript. If a worker stops after an external service applies a write but before the transcript checkpoint, recovery finds a tool call without a result and executes it again. This can duplicate a non-idempotent connector action. A transport interruption can leave the same ambiguity if the remote service already acted.

Persist a tool execution record before dispatch. Use a stable idempotency key where the downstream service supports one. For writes with an uncertain outcome and no reliable deduplication, pause for reconciliation before retrying. Cover the interruption window with a fake connector that records a write before its response is lost.

[Recovery loop](../../backend/agent.py#L155) · [Tool dispatch and result checkpoint](../../backend/agent.py#L237) · [Expired lease recovery](../../backend/store.py#L1062)

## Medium

### M1. An abandoned CLI run can indefinitely block newer usage uploads

The CLI caps each upload at the timestamp of the oldest call in `started` status across the shared local database. An interrupted process can leave such a call behind. Lease recovery marks the call interrupted when a worker reclaims that specific run, while CLI sessions claim only the run they are driving. If the user leaves the old session untouched, completed calls from later sessions can remain outside the upload window.

Track acknowledgements by call ID on servers that support receipts so pending calls can settle and upload independently. Preserve replay protection and cover the case where the old session is never reopened.

[CLI queue cutoff](../../leo-cli/leo_cli/account.py#L437) · [Run-specific claim](../../leo-cli/leo_cli/sessions.py#L199) · [Interrupted-call recovery](../../backend/store.py#L1083)

### M2. Gemini allowance counts can drop when conversation history is deleted

Gemini daily allowances use a Pacific-time window. The fallback counter uses daily rollups only for UTC-midnight windows, so Gemini falls through to counting detailed web call rows. Deleting a conversation removes those call records while preserving account rollups. Once the estimate uses this fallback, deleting conversations can therefore increase the displayed requests remaining without any provider reset.

Persist per-scope request totals keyed to the provider's quota day and use them for fallback estimates. Verify that deleting a conversation leaves the current quota-day count intact and that midnight in Los Angeles starts a new window.

[Gemini quota-day calculation](../../backend/providers.py#L76) · [Fallback counter](../../backend/store.py#L560) · [Conversation deletion](../../backend/store.py#L988)

### M3. Synchronous database waits can stall every active run on a worker

The worker's async claim and heartbeat paths call the synchronous store directly. SQLite can wait up to 30 seconds for its write lock, which is also the lease duration. During an inline wait, the event loop cannot stream tokens, process cancellation, or renew other leases. A second worker can then recover an expired run while the original worker is still catching up.

Move blocking store operations off the worker event loop with bounded database execution and leave headroom between database timeouts and lease expiry. Validate that a blocked store operation leaves other tasks responsive and that a worker stops dispatching work once it loses ownership.

[Worker heartbeat](../../backend/worker.py#L30) · [Worker claim loop](../../backend/worker.py#L93) · [SQLite timeout](../../backend/store.py#L184) · [Lease duration](../../backend/store.py#L1083)

## Low

### L1. CLI upload receipts grow beyond usage retention

The server stores a deduplication receipt per uploaded call. History maintenance prunes raw usage and daily summaries, while receipt rows accumulate with no expiry. Busy deployments retain one row and primary-key entry per uploaded call indefinitely.

Define a retry horizon and align receipt expiry with an ingestion cutoff or durable cursor. Confirm that pruning keeps storage bounded and that an old replay cannot recreate already-accounted usage.

[Receipt schema](../../backend/store.py#L97) · [Receipt insertion](../../backend/store.py#L609) · [History maintenance](../../backend/store.py#L316)

### L2. An older dashboard request can display an error over fresh data

The usage page checks the request ID before rendering successful data. The error path updates the toast without that check. A failed fetch or response-body read from a superseded request can therefore show an error after the new range has loaded.

Apply the same request-ID check before updating the error toast. Cover two overlapping requests where the newer one succeeds first.

[Usage refresh](../../frontend/src/scripts/usage.ts#L113)

## Verification

The seven findings are from source inspection. The existing suites provide regression coverage for related paths and do not independently reproduce each finding.

- `.venv/bin/python -m pytest -q --tb=short` passed with 776 tests and 47 skips. The initial restricted run hit local socket and subprocess permission errors. The rerun with those permissions passed.
- The focused allowance, worker concurrency, and store concurrency tests passed all 28 tests.
- `npm run check --prefix frontend` reported zero errors and two hints.
- `npm run build --prefix frontend` built all six pages and reported a chunk-size warning.
- `PW_CHANNEL=chrome npm run test:e2e --prefix frontend` passed all 14 Playwright tests. The installed Chrome replaced the missing bundled Chromium for this run.
