# Cover L.E.O.'s Real-World Weaknesses: Roadmap

> **For agentic workers:** this is a roadmap of independent parts, one session each. Each part names its branch, its
> files, and what done looks like. Before writing code in a part, use superpowers:writing-plans to turn it into a
> task-by-task plan (TDD), then superpowers:subagent-driven-development or superpowers:executing-plans to carry it out.

**Goal:** close the weaknesses found in the 2026-12-04 review of L.E.O. in real use, then prove the result with
repeated benchmark runs.

**Where things stand (2026-12-04):**
- Merged in `main`: one model per agent, prompt caching, a time limit that counts silence instead of length.
- Not merged: `model-strength-scores` (routes by measured strength within a tier), `leocode-tree-privacy` (self-review
  and fallback markers in the tree view; commands run without the owner's secrets).
- Already in the code, so do not rebuild it:
  - The reviewer is *sorted away* from the writer in `Orchestrator.candidates()` (`backend/orchestrator.py`, the
    `role in ("reviewer", "planner", "agent")` block). That is only a preference: the writer still reviews when it is
    the only model left or when it is assigned in Settings.
  - Quota: `requests_left()` estimates what a shared limit has left today; `hit_shared_limit()` and
    `store.blocked_quotas()` skip a whole account **after** a 429. Nothing steers away **before** it runs out.

## Global constraints

- One branch per part, cut from `main`, named as given. Never work on `main` directly.
- No database schema changes until Part 7 lands (README: migrations are not available).
- Tests from the repo root: `uv run pytest <path> -v`; `leo-cli` tests: `cd leo-cli && uv run pytest -v`.
- Live runs need real models. The OpenRouter free tier allows 50 requests a day across all free models (resets
  00:00 UTC, 07:00 WIB). The user's account routes `leocode` to `cx/gpt-5.6-sol` via the server on :8000. Check quota
  before a run. Claude never enters the user's keys; the user pastes them in Settings.
- Benchmark data stays in `.leo-bench/` (git-ignored); the scratchpad is wiped.

## Order and dependencies

| # | Part | Weakness it covers | Depends on | Can run in parallel with |
|---|---|---|---|---|
| 1 | Merge strength scores | Weak specialist outranks a stronger fallback | none | 2, 3, 7 |
| 2 | Reviewer is never the writer | Reviewer can review its own answer | none | 1, 3, 7 (all touch `orchestrator.py`; merge one at a time) |
| 3 | Steer away before a quota runs out | Free-tier limits stop work | none | 1, 2, 7 |
| 4 | Escalate on a failed check, self-check before answering | Quality capped by the model | 1 | 5 |
| 5 | Fast path for small tasks | Slower than Codex on small fixes | none | 4 |
| 6 | Repeated benchmarks: prove it | Thin evidence; tree vs flat unproven | 1–5 merged | none |
| 7 | Migrations and a lighter install | Heavy setup, upgrades can break data | none | 1, 2, 3 |

Parts 1, 2 and 3 all touch `backend/orchestrator.py`. Running them in parallel is fine on separate branches, but merge
them one at a time and rebase the next.

---

## Part 1: Merge `model-strength-scores`

**Branch:** `model-strength-scores` (exists; plan in `docs/superpowers/plans/2026-12-02-model-strength-scores.md`).

- [ ] Rebase on `main` (it now has one model per agent); fix conflicts in `backend/router.py` and
      `backend/orchestrator.py` so pinning still wins over strength when the pin is eligible.
- [ ] Full test suite passes, `leo-cli` tests included.
- [ ] Add a test reproducing the README defect: a light specialist with a low score and a strong fallback; the
      fallback must rank first for a standard-difficulty task.
- [ ] Open the PR; the user merges.

**Done when:** the defect test passes on the branch, and the README's "Not done" list no longer lists this defect.

## Part 2: The reviewer is never the writer

**Branch:** `reviewer-not-writer`. **Files:** `backend/orchestrator.py` (`candidates()`, the review step in
`execute()` near `reviewing_{attempt}`), `backend/tree.py` (`review_work`), their tests.

- [ ] Chat: in `candidates("reviewer")`, drop the model that wrote the answer (`state["last_generator"]`) instead of
      sorting it last, also when it is assigned in Settings.
- [ ] If no other model is eligible, skip the review, keep the answer, and record an event:
      `"Not reviewed: no model other than the writer is available."` The answer carries an "unreviewed" label in the UI.
- [ ] Tree: a parent must not review a child that ran on the same model. If they share a model, route the
      `review_work` call to a different eligible model, or mark the child `not_reviewed` with the same reason.
- [ ] Tests: one model connected → no review call, label present; two models → reviewer differs from writer; assigned
      reviewer equal to writer → the other model reviews.

**Done when:** the README's "a pinned reviewer can review its own answer" defect is gone, with a test for each case.

## Part 3: Steer away before a quota runs out

**Branch:** `quota-aware-routing`. **Files:** `backend/orchestrator.py` (`candidates()`, `requests_left()`),
`backend/providers.py` (`quota_group`), `backend/ninerouter.py` (`codex_quota`), `backend/tree.py` (`quota_line`).

- [ ] In `candidates()`, sort models whose group has few requests left (`requests_left()` under a threshold, e.g. the
      requests the current task still needs) after models with room. Unknown limits (`None`) rank as "has room".
- [ ] Feed the Codex quota (`NineRouter.codex_quota()`) into the same check, so `cx/` models are steered the same way.
- [ ] Count requests, not tokens: an agent with a pin keeps it unless its group would run out within this task; then
      move once and announce it (reuse the one-model-per-agent switch event).
- [ ] Tests with the mock provider: a group with 2 requests left loses first place to a group with room; a pinned
      agent moves once when its group nears zero; no move when the limit is unknown.

**Done when:** in a live free-team run, L.E.O. switches before the 429, and the usage page shows no blocked calls.

## Part 4: Escalate on a failed check; self-check before answering

**Branch:** `check-then-escalate`. **Depends on:** Part 1 (escalation should pick the strongest by score).
**Files:** `backend/orchestrator.py` (`execute()`: the Quick-mode static checks and the review loop),
`backend/chat_tools.py`, `backend/agent.py`.

- [ ] Chat code answers: run the existing static checks plus, when the request states rules or edge cases
      (`route["checkable"]`), run the code in the sandbox against examples the model writes from the request.
- [ ] Chat page answers: open the page in the built-in browser; check that it paints, has no broken links, and that
      buttons do something (reuse `benchmarks/compare_pages.py` checks where possible).
- [ ] If a check fails after the normal fix attempt, retry once on the strongest eligible model (reuse the tier-up
      path), and say so in an event.
- [ ] `leocode`: before the agent finishes, it must have run the project's tests if the project has any.
- [ ] Tests: a failing check triggers exactly one escalation; a passing one triggers none.

**Done when:** the IPv4 task in `benchmarks/qa.py` passes its hidden edge case through check-and-escalate, and the
coffee page stops scoring below 79% over 3 runs.

## Part 5: Fast path for small tasks

**Branch:** `fast-path`. **Files:** `backend/router.py` (`choose_mode`, `classify`), `backend/agent.py`,
`backend/tree.py`.

- [ ] Chat: route short, single-skill, non-checkable requests to Quick without a planning or review call.
- [ ] `leocode`: when the task names a single file or the repo is small, skip planning and use the flat agent; use the
      tree only when the task splits into independent parts. This matches the results so far (flat won `build` and
      `deck`; the tree won `long`).
- [ ] Tests on `choose_mode` and the flat/tree choice.

**Done when:** `fix` runs in under Codex's 44 s, or the gap is measured and explained in Part 6.

## Part 6: Repeated benchmarks (prove it)

**Branch:** `bench-repeats`. **Depends on:** Parts 1–5 merged. **Files:** `.leo-bench/qa-code/run.py`,
`benchmarks/qa.py`, `benchmarks/report.py`, `docs/benchmarks.md`, `README.md`.

- [ ] Add a `--repeat N` option to `.leo-bench/qa-code/run.py`; report the average and spread per task and arm.
- [ ] Run `fix`, `build`, `long` and `deck` on both arms (tree, flat) and Codex CLI, 3 times each, same model.
      Spread across days to fit quotas; alternate the arm order.
- [ ] Run the open question: a free-model tree against one strong model on `long` and `deck`, 3 times each.
- [ ] Re-run Chat QA round r8 (Gemini, ChatGPT, Claude.ai, L.E.O.) on the coffee page and the 4 coding tasks.
- [ ] Look at every `deck` and page screenshot: the checker passes visual bugs.
- [ ] Update README Benchmarks and `docs/benchmarks.md` with the new numbers, including the ones that got worse.
- [ ] Optional: schedule a smaller run in CI on the `ci-check` branch.

**Done when:** README states, with repeats, whether a free-model tree matches one strong model.

## Part 7: Migrations and a lighter install

**Branch:** `migrations-light-install`. **Files:** `backend/store.py` (`_migrate`), `pyproject.toml`, `install.sh`,
`install.ps1`, `start.sh`, `docs/configuration.md`.

- [ ] Replace the ad-hoc `_migrate()` calls with versioned migrations (Alembic, or a `schema_version` table with
      numbered SQL steps). The first migration matches today's schema so existing databases upgrade in place.
- [ ] Test: a copy of a current `leo.db` upgrades without data loss.
- [ ] Make SearXNG and the browser image optional at install; download them the first time search or the browser is
      used, and say so in Settings.
- [ ] Verify the install on a real Windows PC with WSL2 (needs the user), and the nine sign-in connectors with real
      accounts (the user signs in).

**Done when:** README drops "Database migrations are not available yet", and a fresh install without search or the
browser starts in under the current time.

---

## Session prompts (copy into a new session)

- **Part 1:** "Do Part 1 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md: rebase model-strength-scores on
  main, add the defect test, open the PR."
- **Part 2:** "Do Part 2 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md on a new branch
  reviewer-not-writer."
- **Part 3:** "Do Part 3 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md on a new branch
  quota-aware-routing."
- **Part 4:** "Do Part 4 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md. Part 1 is merged."
- **Part 5:** "Do Part 5 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md on a new branch fast-path."
- **Part 6:** "Do Part 6 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md. Parts 1–5 are merged; check
  quota first."
- **Part 7:** "Do Part 7 of docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md on a new branch
  migrations-light-install."
