# Model Strength Scores Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the name-only `light/standard/strong` guess with a 0–100 strength score that records its source, can be set per skill, and comes from (in priority order) an owner override, a measured benchmark, a public ranking, or the name guess, adjusted by live call results.

**Architecture:** A new pure module `backend/scoring.py` turns a connection's stored fields into one effective score and source. The existing `tier` field is kept and derived from the score, so code that reads `tier` keeps working. The router ranks first by tier (as today), then by effective score before priority. Scores live in the connection's JSON `config`, so the database needs no migration.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy Core, pydantic v2, pytest; Rich for the `leocode` CLI.

**Spec:** The design agreed in conversation on 2026-12-02 (no separate spec file). The decisions it fixed are repeated under Global Constraints.

## Roles

Every task goes through three gates, in this order. A task isn't done until all three pass.

1. **Agent create:** an implementer agent follows the task's steps (test first, implement, run, commit).
2. **Agent review:** a fresh reviewer agent that didn't write the code checks the task against its **Agent review** list and the Global Constraints. It reruns the listed tests itself and reads the diff. It either approves or returns concrete findings to the implementer. At most two fix rounds; after that it escalates to the human.
3. **Human review:** the owner checks the items under **Human review**. These are judgments an agent can't make: whether the numbers feel right on real models, whether the text reads well, whether quota spend is acceptable.

After the last task, Task 8 runs a whole-branch agent review and the final human sign-off.

## Global Constraints

- Score range: integers `0`–`100`. Anything outside that range is rejected at the API (422), never clamped silently.
- Tier from score: `score < 40` → `light`; `40 <= score < 70` → `standard`; `score >= 70` → `strong`.
- Name-guess scores: `light` = 30, `standard` = 55, `strong` = 75.
- Source priority: `override` > `measured` > `ranking` > `guess`.
- Live adjustment: applies only when a model has at least 5 finished calls (`completed` + `failed`), never to an `override`. `adj = round((ok / n - 0.85) * 60)`, clamped to `[-15, +5]`. Calls stopped by a rate or quota limit don't count.
- Source labels shown to users: `override`, `measured`, `ranking`, `guess`; with `+live` appended when the live adjustment is non-zero (e.g. `measured+live`).
- Measurement must not spend more than 6 model requests per model per run (free-tier accounts allow about 50 requests a day).
- No new third-party dependencies. No database schema migration: new fields go in `connections.config` JSON.
- Existing behavior stays the same for a connection with no new fields: its effective score is the guess for its stored `tier`, so routing order among today's connections stays the same apart from the new score tie-break.

## Review Focus

1. **A model is renamed or re-added after measuring.** Re-adopting the same model id through `/adopt` or `/api/cli/connections/rerank` must not wipe `score_measured`, `skill_scores` or `score_override`. Tested in Task 2 (`test_rerank_keeps_measured_and_override_scores`).
2. **Rate-limit failures punishing a good model.** A free model that hits the daily limit 20 times must not drop to `light`. Tested in Task 3 (`test_quota_failures_do_not_count_against_live_score`).
3. **A measurement run that errors halfway** (network down, limit hit) must not save a partial score as if it were complete. Tested in Task 6 (`test_measure_saves_nothing_when_a_call_errors`).
4. **The owner clears an override.** `/models score <name> auto` must return the model to its measured/guessed score, not leave a stale `0`. Tested in Task 5 (`test_score_auto_clears_the_override`).
5. **Skill asked for but not measured.** A model with only a `coding` skill score, routed a `design` task, uses its overall score, not 0. Tested in Task 1 (`test_unmeasured_skill_falls_back_to_overall`).

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/scoring.py` | Create | Pure functions: guess, tier from score, effective score, live adjustment, ranking lookup |
| `backend/model_rankings.json` | Create | Owner-maintained public-ranking scores by model id, starts empty |
| `backend/schemas.py` | Modify | New optional score fields on `Connection` and `DiscoveredModel` |
| `backend/discovery.py` | Modify | `profile()` also returns `score_guess` |
| `backend/store.py` | Modify | `model_usage()` adds `ok`/`failed` counts; `save_measurement()`; `rerank()` keeps score fields |
| `backend/orchestrator.py` | Modify | Mark rate/quota failures as status `limited` |
| `backend/router.py` | Modify | `rank()` uses effective score and tier from score |
| `backend/api.py` | Modify | Connection lists include `score`/`score_source`; CLI override endpoint |
| `benchmarks/calibrate.py` | Create | Measure a model on a small task set and save per-skill scores |
| `leo-cli/leo_cli/views.py` | Modify | `/models` shows `82 · measured` in the Strength column |
| `leo-cli/leo_cli/ui.py`, `app.py`, `account.py` | Modify | `/models score <search> <0-100|auto>` |
| `tests/test_scoring.py` | Create | Unit tests for `backend/scoring.py` |

---

### Task 1: Scoring core

**Files:**
- Create: `backend/scoring.py`, `backend/model_rankings.json` (content: `{}`)
- Test: `tests/test_scoring.py`

**Interfaces:**
- Produces:
  - `GUESS: dict[str, int] = {"light": 30, "standard": 55, "strong": 75}`
  - `tier_for(score: int) -> Literal["light", "standard", "strong"]`
  - `live_adjustment(ok: int, failed: int) -> int`
  - `ranking_score(model_id: str) -> int | None`: reads `backend/model_rankings.json` once (module-level cache); the key is the model id with any `[1m]`-style suffix removed.
  - `effective_score(c: dict, skill: str | None = None) -> tuple[int, str]`: returns `(score, source_label)`. Reads these optional keys of `c`: `score_override`, `score_measured`, `skill_scores` (dict skill → int), `tier`, `model`, `ok`, `failed`.

- [ ] **Step 1: Write the failing tests** in `tests/test_scoring.py`

```python
from backend.scoring import GUESS, effective_score, live_adjustment, tier_for

def test_tier_boundaries():
    assert [tier_for(s) for s in (0, 39, 40, 69, 70, 100)] == ["light", "light", "standard", "standard", "strong", "strong"]

def test_source_priority():
    base = {"model": "m", "tier": "standard"}
    assert effective_score(base) == (55, "guess")
    assert effective_score({**base, "score_measured": 62}) == (62, "measured")
    assert effective_score({**base, "score_measured": 62, "score_override": 90}) == (90, "override")

def test_skill_score_wins_over_overall_for_that_skill():
    c = {"model": "m", "tier": "strong", "score_measured": 80, "skill_scores": {"design": 45}}
    assert effective_score(c, "design") == (45, "measured")
    assert effective_score(c, "coding") == (80, "measured")

def test_unmeasured_skill_falls_back_to_overall():
    c = {"model": "m", "tier": "standard", "skill_scores": {"coding": 70}}
    assert effective_score(c, "design") == (55, "guess")

def test_live_adjustment_needs_five_calls_and_is_clamped():
    assert live_adjustment(4, 0) == 0
    assert live_adjustment(10, 0) == 5
    assert live_adjustment(5, 5) == -15
    assert live_adjustment(17, 3) == 0  # 0.85 success is neutral

def test_live_never_moves_an_override():
    c = {"model": "m", "tier": "standard", "score_override": 50, "ok": 0, "failed": 20}
    assert effective_score(c) == (50, "override")

def test_live_label_and_bounds():
    c = {"model": "m", "tier": "light", "ok": 0, "failed": 10}
    assert effective_score(c) == (15, "guess+live")
    c = {"model": "m", "tier": "strong", "score_measured": 98, "ok": 10, "failed": 0}
    assert effective_score(c) == (100, "measured+live")
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_scoring.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.scoring'`

- [ ] **Step 3: Implement `backend/scoring.py`** with the interfaces above. `effective_score` picks the base by the source priority (for a skill, `skill_scores[skill]` stands in for `score_measured` when present), adds `live_adjustment(c.get("ok", 0), c.get("failed", 0))` unless the source is `override`, clamps the result to `0..100`, and appends `+live` when the adjustment is non-zero. The `ranking` source sits between `measured` and `guess`, via `ranking_score(c["model"])`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `pytest tests/test_scoring.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add backend/scoring.py backend/model_rankings.json tests/test_scoring.py
git commit -m "Scoring: 0-100 model strength with source and live adjustment"
```

**Agent review:**
- [ ] Every value in Global Constraints (guesses 30/55/75, boundaries 40/70, 5-call minimum, 0.85 neutral point, ×60, clamp −15/+5) appears exactly once in `scoring.py` as a named constant.
- [ ] `scoring.py` has no imports from `store`, `api` or `orchestrator` (it stays pure).
- [ ] A missing or malformed `model_rankings.json` makes `ranking_score` return `None`, not raise.

**Human review:**
- [ ] Do 30/55/75 and the 40/70 cut-offs match your sense of today's light/standard/strong models?

---

### Task 2: Store and schema carry the score fields

**Files:**
- Modify: `backend/schemas.py` (`Connection`, `DiscoveredModel`), `backend/discovery.py:48` (`profile`), `backend/store.py:507` (`model_usage`), `backend/store.py:605` (`rerank`), `backend/api.py:1047` (`cli_rerank_connections`)
- Test: `tests/test_discovery.py`, `tests/test_routing.py`

**Interfaces:**
- Consumes: `GUESS`, `tier_for` from Task 1.
- Produces:
  - On `Connection` and `DiscoveredModel`: `score_override: int | None = Field(default=None, ge=0, le=100)`, `score_measured: int | None = Field(default=None, ge=0, le=100)`, `skill_scores: dict[str, int] = {}` (each value checked to be 0–100 by a validator), `measured_at: float | None = None`.
  - `profile(...)` result gains `"score_guess": GUESS[tier]`.
  - `Store.model_usage()` per model gains `"ok": int` (completed calls) and `"failed": int` (status `failed`; status `limited` isn't counted).
  - `Store.save_measurement(connection_id: str, overall: int, skill_scores: dict[str, int], measured_at: float) -> None`: writes `score_measured`, `skill_scores`, `measured_at` and sets `tier = tier_for(overall)` unless `score_override` is set.
  - `Store.rerank(connection_id, **values)` never removes `score_override`, `score_measured`, `skill_scores` or `measured_at` (it already merges; add the test that proves it).

- [ ] **Step 1: Write the failing tests**
  - `tests/test_discovery.py::test_profile_reports_a_score_guess`: `profile("gpt-5.6-sol")["score_guess"] == 75`, `profile("lfm3-1.7b")["score_guess"] == 30`.
  - `tests/test_routing.py::test_rerank_keeps_measured_and_override_scores`: save a connection, `store.save_measurement(id, 64, {"coding": 70}, 1.0)`, `store.rerank(id, tier="strong")`, then `get_connection(id)` still has `score_measured == 64` and `skill_scores == {"coding": 70}`.
  - `tests/test_routing.py::test_model_usage_counts_ok_and_failed_but_not_limited`: add three calls for model `m` with statuses `completed`, `failed`, `limited`; `store.model_usage()["m"]` has `ok == 1` and `failed == 1`.
  - `tests/test_api.py::test_connection_rejects_out_of_range_scores`: `PUT /api/connections/{id}` with `score_override: 101` returns 422.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_discovery.py tests/test_routing.py tests/test_api.py tests/test_cli_server.py -k "score or ok_and_failed" -v`
Expected: 5 FAIL

- [ ] **Step 3: Implement** the fields, `score_guess`, the extra counts in `model_usage` (one grouped query with `func.sum(case(...))`), and `save_measurement`. In `cli_rerank_connections`, skip any connection that has `score_override` or `score_measured`: its tier comes from that score, not from the name rules. Add `tests/test_cli_server.py::test_cli_rerank_skips_scored_models` (a measured connection whose name rules say `strong` but whose score is 35 keeps `tier == "light"` after `POST /api/cli/connections/rerank`). Leave `model_usage`'s existing average-token figures computed over completed calls only, as they are today.

- [ ] **Step 4: Run them to see them pass**, then the full backend suite

Run: `pytest tests -q -x --ignore=tests/test_browser_live.py --ignore=tests/test_browser_docker.py --ignore=tests/test_sandbox_docker.py`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add backend/schemas.py backend/discovery.py backend/store.py backend/api.py tests/test_discovery.py tests/test_routing.py tests/test_api.py
git commit -m "Store model scores in connection config and count call outcomes"
```

**Agent review:**
- [ ] `list_connections`/`get_connection` defaults don't add the new fields to rows that lack them, so old rows still score as `guess`.
- [ ] Average-token figures are unchanged for a model that has `failed` calls (compare before/after on the test fixture).
- [ ] No `ALTER TABLE` or new table was added.

**Human review:**
- [ ] After `/models rerank` on your real account, `/models` still lists the same 28 models with the same tiers as before this task.

---

### Task 3: Rate and quota failures are recorded as `limited`

**Files:**
- Modify: `backend/orchestrator.py:375-376`
- Test: `tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `Store.model_usage()` counts from Task 2.
- Produces: call rows with `status="limited"` when the provider error is a rate or quota limit.

- [ ] **Step 1: Write the failing test** `tests/test_orchestrator.py::test_quota_failures_do_not_count_against_live_score`: a mock provider answers 429 with a shared-limit body (reuse the 429 fixture other tests in this file use for shared limits). After the run, `store.model_usage()[model]` has `failed == 0`, and the call row's status is `limited`.

- [ ] **Step 2: Run it to see it fail**

Run: `pytest tests/test_orchestrator.py::test_quota_failures_do_not_count_against_live_score -v`
Expected: FAIL, `failed == 1`

- [ ] **Step 3: Implement** in the `except (providers.ProviderError, TimeoutError)` branch: status is `"limited"` when `isinstance(exc, providers.ProviderError) and (exc.shared_seconds or exc.retry_after)`, otherwise `"failed"`. Check every place that filters calls by `status == "failed"` (grep `"failed"` in `backend/`) and include `"limited"` wherever the meaning is "the call didn't complete" (for example usage totals and the CLI usage view).

- [ ] **Step 4: Run it and the orchestrator suite**

Run: `pytest tests/test_orchestrator.py tests/test_cli_server.py -q`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add backend/orchestrator.py tests/test_orchestrator.py
git commit -m "Record rate-limited calls apart from failures"
```

**Agent review:**
- [ ] Every reader of `calls.status` was checked; list each one in the review with "kept" or "changed".
- [ ] A plain timeout (`TimeoutError`) is still `failed`.

**Human review:**
- [ ] None beyond the final sign-off. (Approve once the agent review passes.)

---

### Task 4: The router uses the score

**Files:**
- Modify: `backend/router.py:150-198` (`rank`), `backend/api.py` (wherever connections are passed to `rank` with `with_usage`, and the `/api/connections` and CLI connection lists)
- Test: `tests/test_routing.py`

**Interfaces:**
- Consumes: `effective_score`, `tier_for` from Task 1; `ok`/`failed` from `Store.with_usage()` (Task 2).
- Produces: in `rank()`, the tier used is `tier_for(effective_score(c, skill)[0])`. The sort key gets `-score` immediately before `c["priority"]`. The reason text names the score: `"strong tier (score 82, measured) fits strong work"`. Connection lists returned by the API include `"score": int` and `"score_source": str`.

- [ ] **Step 1: Write the failing tests** in `tests/test_routing.py`
  - `test_rank_prefers_higher_score_within_a_tier`: two free `strong` connections, `a` with `score_measured: 72`, `b` with `score_measured: 91`, same priority; `rank([a, b], "coding", "strong", prefs)[0][0]["id"] == "b"`.
  - `test_measured_score_moves_a_model_across_tiers`: a connection with stored `tier: "strong"` and `score_measured: 35` loses to a `standard` one on `standard` work, and the reason text contains `"score 35"`.
  - `test_existing_connections_rank_as_before`: rerun the inputs of `test_rank_prefers_capable_specialist_then_cheapest_tier` with no score fields and assert the same order.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_routing.py -k "score or as_before" -v`
Expected: the first two FAIL, the third PASSES (it pins existing behavior)

- [ ] **Step 3: Implement** the changes to `rank()` and add `score`/`score_source` to the connection list responses.

- [ ] **Step 4: Run the routing and API suites**

Run: `pytest tests/test_routing.py tests/test_api.py tests/test_orchestrator.py -q`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add backend/router.py backend/api.py tests/test_routing.py
git commit -m "Route by strength score within each tier"
```

**Agent review:**
- [ ] `pinned`, `not enough`, skill match and cost still come before score in the sort key, in the same order as before.
- [ ] `test_existing_connections_rank_as_before` passes without any change to its expected order.

**Human review:**
- [ ] Send the banana prompt again. Does the route reason now name a score, and is the chosen model the one you'd pick?

---

### Task 5: Owner override from `leocode`

**Files:**
- Modify: `backend/api.py` (new `POST /api/cli/connections/score`), `leo-cli/leo_cli/account.py:320` (next to `rerank_models`), `leo-cli/leo_cli/ui.py:796` (`SUBCOMMANDS`) and `ui.py:1453` (handler), `leo-cli/leo_cli/app.py:93` (non-interactive form)
- Test: `tests/test_cli_server.py`, `leo-cli/tests/test_app.py`

**Interfaces:**
- Consumes: `Connection.score_override` (Task 2), `tier_for` (Task 1).
- Produces:
  - `POST /api/cli/connections/score` with body `{"search": str, "score": int | null}`: finds the caller's connections whose model id or name contains `search` (case-insensitive). With exactly one match, it sets `score_override` (or removes it for `null`) and sets `tier` to `tier_for(score)`, or back to the tier `effective_score` gives without an override. Returns `{"model": str, "score": int, "score_source": str}`. No match: 404 `"No model matches '<search>'"`. More than one: 409 listing up to 5 names.
  - `Account.score_model(search: str, score: int | None) -> dict`
  - CLI: `/models score <search> <0-100|auto>`. It prints `gpt-5.6-sol → 85 · override` (or the API's error text) and then re-syncs the model list, the same way `rerank` does.

- [ ] **Step 1: Write the failing tests**
  - `tests/test_cli_server.py::test_score_override_sets_and_reports`: score `"sol"` → 85 returns `{"score": 85, "score_source": "override"}` and the stored tier is `strong`.
  - `tests/test_cli_server.py::test_score_auto_clears_the_override`: after an override of 20, `score: null` returns `score_source` `"guess"` and the guessed score.
  - `tests/test_cli_server.py::test_score_needs_exactly_one_match`: `"gpt"` with two matches → 409; `"nope"` → 404.
  - `leo-cli/tests/test_app.py::test_models_score_calls_the_server_then_syncs`: modelled on `test_models_rerank_asks_the_server_then_syncs`.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_cli_server.py -k score -v && (cd leo-cli && pytest tests/test_app.py -k score -v)`
Expected: 4 FAIL

- [ ] **Step 3: Implement** the endpoint, `Account.score_model`, the subcommand hint (`("score", "set a model's strength 0–100, or auto")`) and the handler. A value that isn't `auto` or a whole number 0–100 prints `Use a number from 0 to 100, or auto.` without calling the server.

- [ ] **Step 4: Run both suites**

Run: `pytest tests/test_cli_server.py -q && (cd leo-cli && pytest -q)`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add backend/api.py tests/test_cli_server.py leo-cli/leo_cli/account.py leo-cli/leo_cli/ui.py leo-cli/leo_cli/app.py leo-cli/tests/test_app.py
git commit -m "leocode: /models score sets or clears a model's strength"
```

**Agent review:**
- [ ] The endpoint only touches the caller's own connections (`user_id` filter).
- [ ] `/models score` appears in `/help` and in tab completion, matching how `rerank` appears.

**Human review:**
- [ ] Run `/models score sol 85`, then `/models score sol auto`. Does the output read clearly? Is the wording right?

---

### Task 6: Measured scores

**Files:**
- Create: `benchmarks/calibrate.py`
- Modify: `benchmarks/tasks.py` (only if a task below lacks a field it needs)
- Test: `tests/test_benchmark.py`

**Interfaces:**
- Consumes: `single`, `acceptance`, `extract_page`, `page_rubric`, `find_connection` from `benchmarks/run.py`; `TASKS` from `benchmarks/tasks.py`; `Store.save_measurement` (Task 2).
- Produces:
  - `CALIBRATION = {"coding": ["roman", "intervals", "ipv4"], "frontend": ["website", "landing"]}`: 5 tasks, within the 6-request limit (`single(..., retries=0)`).
  - `def grade(task: dict, output: str) -> int`: code tasks score 100 if `acceptance(output, task)[0]` else 0; page tasks score `round(page_rubric(extract_page(output) or "")[0] * 100)`.
  - `async def measure(store, connection: dict, prefs: dict) -> dict | None`: runs each task once. If any `single()` result has `status != "completed"`, it returns `None` and saves nothing. Otherwise it returns `{"overall": int, "skills": {"coding": int, "frontend": int}}`, where each skill score is the mean of its tasks and `overall` is the mean of the skills. It calls `store.save_measurement(...)` with `time.time()`.
  - CLI: `python -m benchmarks.calibrate <model-search>` prints one line per task, then `gpt-5.6-sol: 78 (coding 87, frontend 69) saved`.

- [ ] **Step 1: Write the failing tests** in `tests/test_benchmark.py`, with `single` monkeypatched to return canned outputs (no network):
  - `test_grade_scores_code_and_pages`: the known-good `merge_intervals` answer from the existing test grades 100; a bad one grades 0; the `full` page from `test_page_rubric_scores_structure_content_and_behavior` grades between 50 and 100.
  - `test_measure_averages_skills_and_saves`: canned outputs give coding 100/100/0 and frontend 80/60. Result is `{"overall": 68, "skills": {"coding": 67, "frontend": 70}}` (`overall` is the rounded mean of the unrounded skill means, 66.67 and 70), and the stored connection has `score_measured == 68`.
  - `test_measure_saves_nothing_when_a_call_errors`: the third `single` returns `{"status": "error", ...}`. The result is `None` and the connection has no `score_measured`.
  - `test_measure_uses_at_most_six_requests`: count the `single` calls; the count is ≤ 6.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_benchmark.py -k "grade or measure" -v`
Expected: 4 FAIL

- [ ] **Step 3: Implement `benchmarks/calibrate.py`.**

- [ ] **Step 4: Run them to see them pass**

Run: `pytest tests/test_benchmark.py -v`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add benchmarks/calibrate.py tests/test_benchmark.py
git commit -m "Benchmarks: measure a model's strength and save it"
```

**Agent review:**
- [ ] No test makes a real network call.
- [ ] `measure` doesn't save when any task errors, including an exception raised from inside `single`.
- [ ] The design skill isn't scored. Say so in the module docstring: `page_rubric` checks structure, not visual quality, so a "design" score from it would be misleading.

**Human review (spends real requests):**
- [ ] Run `python -m benchmarks.calibrate gpt-5.6-sol` and the same for one free OpenRouter model. That's 10 requests, so check your daily allowance first.
- [ ] Do the two scores rank the models the way your experience does? If the free model beats GPT, look at the per-task lines before you trust it.

---

### Task 7: Public rankings and `/models` display

**Files:**
- Modify: `backend/model_rankings.json` (left `{}` by the agent; the human fills it), `leo-cli/leo_cli/views.py:32-48`
- Test: `tests/test_scoring.py`, `leo-cli/tests/test_app.py`

**Interfaces:**
- Consumes: `ranking_score` (Task 1); `score`/`score_source` on synced connections (Task 4).
- Produces:
  - The Strength column shows `f"{score} · {source}"` (e.g. `82 · measured`). The narrow layout shows the same text in place of the tier. When a connection has no `score` (an older server), it falls back to the tier word.
  - The JSON format, documented in a `_comment` key the loader ignores: `{"<model id>": <0-100>}`.

- [ ] **Step 1: Write the failing tests**
  - `tests/test_scoring.py::test_ranking_sits_between_measured_and_guess`: monkeypatch the cache to `{"gpt-5.6-sol": 81}`. `effective_score({"model": "gpt-5.6-sol[1m]", "tier": "strong"}) == (81, "ranking")`, and with `score_measured: 70` the result is `(70, "measured")`.
  - `leo-cli/tests/test_app.py::test_models_shows_score_and_source`: a synced model with `score: 82, score_source: "measured"` renders `82 · measured`; one without `score` renders its tier.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_scoring.py -k ranking -v && (cd leo-cli && pytest tests/test_app.py -k score_and_source -v)`
Expected: FAIL (the display test; the ranking test fails only if Task 1 left out the `[1m]` stripping)

- [ ] **Step 3: Implement** the display change and the `_comment` handling.

- [ ] **Step 4: Run both suites**

Run: `pytest tests/test_scoring.py -q && (cd leo-cli && pytest -q)`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add backend/model_rankings.json backend/scoring.py tests/test_scoring.py leo-cli/leo_cli/views.py leo-cli/tests/test_app.py
git commit -m "Show strength score and its source in /models"
```

**Agent review:**
- [ ] The agent didn't put any numbers in `model_rankings.json` (the human owns that data).
- [ ] The Strength column fits in 80 columns with `100 · measured+live`, the longest value.

**Human review:**
- [ ] Fill `model_rankings.json` with the models you use and a public figure for each, from a leaderboard you trust. Write down which leaderboard and date in `_comment`.
- [ ] Check `/models` on your real account: does every row show a score, and does the source make sense?

---

### Task 8: Whole-branch review and sign-off

- [x] **Agent review (fresh reviewer, most capable model):** read the whole diff against this plan and its Global Constraints. Run the full backend and `leo-cli` suites. Check that the Review Focus items each have a passing test. Report findings ranked by severity; the implementer fixes them and the reviewer re-checks.
- [ ] **Human review:**
  - [ ] Run the banana prompt in `leocode` again. Note which model was picked and why (the route reason), and compare with the earlier run.
  - [ ] Leave live adjustment on for a few days of normal use, then check `/models` for any model whose `+live` label moved it across a tier boundary unexpectedly.
  - [ ] Decide whether to merge `personal-install-extras` first or to put this work on its own branch from `main`.
