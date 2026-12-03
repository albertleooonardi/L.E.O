# One Model per Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each agent in a L.E.O.C.O.D.E run (the flat agent, the tree's root, every child) keeps the model it started with for its whole task, so models work together like a software house (one role per model, handoffs between them) instead of swapping the model mid-task, and providers can cache the agent's growing transcript.

**Architecture:** `Orchestrator.call` gains a `pin` (a connection ID) that `candidates()` puts first when it is still eligible. `AgentRun` remembers, per agent name, the connection that last answered and passes it as `pin` on every step. The pin changes only when the pinned model fails and a fallback answers (the agent then stays on the fallback), or when the tree moves a child to a stronger tier on its last attempt (the pin is cleared). Anthropic requests mark cache breakpoints; every protocol reports cached input tokens so runs show whether caching worked.

**Tech Stack:** Python 3.11+, httpx, pytest (asyncio_mode auto), uv.

**Spec:** The Design section below. It records what was decided in the 2026-12-03 conversation (per-call routing swaps the model partway through a task and defeats prompt caching; L.E.O. keeps several models, but one per role).

## Design

- **Roles stay multi-model.** Routing still picks a model when an agent starts: the root and reviewers get the strongest, children get the tier `tree.py` gives them. That choice is then held for that agent's whole task.
- **When an agent's model may change:**
  1. A new agent starts. It has no pin, so it is routed as today.
  2. The pinned model fails a call. The normal fallback queue runs; whichever model answers becomes the new pin. The agent does not go back to the old model later.
  3. A child is rejected on its last attempt and `tree.py` raises its tier. The pin is cleared and the child is routed at the new tier.
  4. The pinned model is no longer eligible (disabled, cooling down, quota blocked, paid while paid use is off). `candidates()` ignores the pin and routes normally.
- **Not a reason to change:** a rejection retry at the same tier (the same model fixes its own work), compaction, or ranking changes from usage or cost.
- **Every switch after the first model is announced** with a `warning` event: `"{agent}: moved from {old model} to {new model} after a failed call."`. The tier-up switch uses `"... for its last attempt at a stronger tier."`.
- **Caching:** Anthropic protocol requests mark three cache breakpoints (system, the last tool definition, the last message). OpenAI-compatible and Responses APIs cache stable prefixes on their own; nothing is sent for them. OpenRouter cache markers are out of scope.
- **Cached tokens are recorded, not priced.** Cost stays computed from full input prices (conservative). The run state gets a `cached_tokens` total, and each agent result carries its call's `cached_tokens`.

## Global Constraints

- No database schema changes: README says migrations are not available. New data lives in run state (`orchestrator.state`) and events only.
- Pins live in `orchestrator.state["agent"]["models"]`, so a resumed run (worker crash) keeps them.
- Tests run from the repo root: `uv run pytest <path> -v` (pyproject sets `testpaths` and `pythonpath`).
- Before Task 1: the working tree has uncommitted changes to `backend/orchestrator.py`, `backend/providers.py` and their tests on branch `personal-install-extras`. Commit or stash them first and do this work on a new branch from the result, so these commits contain only this plan's changes.

## Review Focus

1. **Anthropic input tokens fall once caching works.** Anthropic's `input_tokens` excludes `cache_read_input_tokens` and `cache_creation_input_tokens`. If those are not added back, budgets and the usage ledger undercount every cached call. Pinned in Task 3 (`test_anthropic_cached_tokens_count_as_input`).
2. **A pinned connection gets disabled, deleted or cooled down mid-run.** The agent must route to another model, not fail. Pinned in Task 1 (`test_a_pin_on_an_ineligible_connection_is_ignored`).
3. **Fallback must not flap.** After a fallback, the old model recovering must not pull the agent back. Pinned in Task 2 (`test_after_a_fallback_the_agent_stays_on_the_model_that_answered`).
4. **A resumed run keeps its pins.** A crash between steps must not re-route. Pinned in Task 2 (an assertion added to `test_worker_crash_resumes_from_the_saved_transcript`).
5. **The tier-up retry must actually move.** A stale pin would keep the failing model on its last attempt. Pinned in Task 4 (extra assertions in `test_a_second_reject_moves_to_a_stronger_model`).

---

### Task 1: `pin` in candidates and call

**Files:**
- Modify: `backend/orchestrator.py` (`candidates` at :109, `call` at :262)
- Test: `tests/test_routing.py`

**Interfaces:**
- Produces: `Orchestrator.candidates(role, skill=None, difficulty=None, tools=False, tier=None, pin=None) -> (list, str)`, and `Orchestrator.call(..., tier=None, pin=None)`. When `tools` is set, `call` returns `{"text", "tool_calls", "model", "provider_id", "cached_tokens"}`. `cached_tokens` is `None` until Task 3 fills it.

- [ ] **Step 1: Write the failing tests** in `tests/test_routing.py`, following `test_a_tier_orders_candidates_by_strength_then_stronger_then_weaker` (same `Connection` setup, same `Orchestrator(store, ..., 'test-worker')`):

```python
def test_a_pin_puts_that_connection_first_whatever_the_ranking(store):
    # strong-a, standard-a, light-a as in the tier test; local helpers: names(tier, pin) -> models in order,
    # id_of(model) -> that connection's ID.
    pinned = id_of('light-a')
    assert names(tier='strong', pin=pinned)[0] == 'light-a'
    assert names(tier='strong', pin=pinned)[1:] == ['strong-a', 'standard-a']   # The rest keep their order.
    assert engine.candidates('agent', tools=True, pin=pinned)[1] == 'kept for this agent'

def test_a_pin_on_an_ineligible_connection_is_ignored(store):
    store.cooldown(id_of('light-a'), 600)
    assert names(tier='strong', pin=id_of('light-a')) == ['strong-a', 'standard-a']
    assert names(tier='strong', pin='no-such-id') == ['strong-a', 'standard-a', 'light-a']
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_routing.py -k pin -v`
Expected: FAIL with `TypeError: ... unexpected keyword argument 'pin'`

- [ ] **Step 3: Implement.** In `candidates`, as the last step before `return`: if `pin` is in `ordered`, stable-sort `ordered` with key `p["id"] != pin` and set `reason = "kept for this agent"`. It goes last so the tier, free_first and tools orderings cannot override it. In `call`, accept `pin=None` and pass it to `candidates`. Add `"provider_id": provider["id"], "cached_tokens": None` to the tools result dict.

- [ ] **Step 4: Run the routing and orchestrator tests**

Run: `uv run pytest tests/test_routing.py tests/test_orchestrator.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add backend/orchestrator.py tests/test_routing.py
git commit -m "Routing: a pinned connection goes first while it is eligible"
```

### Task 2: Agents keep their model

**Files:**
- Modify: `backend/agent.py` (state init at :119, `call_options` at :222, `after_step` at :231 and its call at :207)
- Modify: `backend/tree.py` (`call_options` at :129, `after_step` at :135)
- Test: `tests/test_agent.py`

**Interfaces:**
- Consumes: `Orchestrator.call(..., pin=...)` and the result's `provider_id` from Task 1.
- Produces: `self.state["models"]: dict[str, str]` (agent name → connection ID), and `AgentRun.keep_model(name, result) -> None`, called after every successful step. `AgentRun.call_options(name)` returns `{"pin": self.state["models"].get(name)}`. `TreeRun.call_options` returns that merged with `{"tier": ...}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_agent.py`, using `run_agent`, `tool_reply` and `add_provider` as the existing tests do:

```python
async def test_the_agent_keeps_its_model_when_ranking_changes(store):
    # Two tool-capable providers, A ranked first. A handler hook, after A answers the first step,
    # saves B with a better priority so a fresh ranking would pick B.
    # The script runs three tool steps and then a final message.
    assert models_called == ['a'] * 4

async def test_after_a_fallback_the_agent_stays_on_the_model_that_answered(store, monkeypatch):
    monkeypatch.setattr(Store, 'cooldown', lambda *a, **k: None)   # A is eligible again right away.
    # A answers HTTP 500 on its second call only; B answers everything.
    assert models_called == ['a', 'a', 'b', 'b', 'b']
    assert any('moved from a to b after a failed call' in e['data']['message'] for e in warnings(store, run))
```

Add to `test_worker_crash_resumes_from_the_saved_transcript`: after resuming, the first call goes to the model the run used before the crash, and `run['state']['agent']['models']['main']` is that connection's ID.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_agent.py -k "keeps_its_model or stays_on or crash_resumes" -v`
Expected: the first fails with B appearing in `models_called`, the second with `'a'` after the fallback.

- [ ] **Step 3: Implement.**
  - Add `"models": {}` to the `setdefault` at agent.py:119, and `self.state.setdefault("models", {})` for runs saved before this change.
  - `AgentRun.call_options(name)` returns the pin.
  - `keep_model(name, result)`: if `result["provider_id"]` differs from a pin that was already set, emit the switch `warning` with the Design section's text. Then store the new ID and `self.o.save()`.
  - Call `keep_model` next to `after_step` at agent.py:207.
  - `TreeRun.call_options` returns `{**super().call_options(name), "tier": ...}`.

- [ ] **Step 4: Run the agent and tree tests**

Run: `uv run pytest tests/test_agent.py leo-cli/tests/test_tree.py -v`
Expected: all PASS. `test_a_broken_model_falls_through_to_another` still passes: the child starts on standard-m and ends on strong-m.

- [ ] **Step 5: Commit**

```bash
git add backend/agent.py backend/tree.py tests/test_agent.py
git commit -m "Agents keep one model for their whole task; switch only after a failed call"
```

### Task 3: Prompt cache markers and cached-token counts

**Files:**
- Modify: `backend/providers.py` (`Chunk` at :50, `make_request` at :153, `usage_chunk` at :235, `decode_chunk` at :247)
- Modify: `backend/orchestrator.py` (the stream loop and result in `call`)
- Test: `tests/test_providers.py`

**Interfaces:**
- Produces: `Chunk.cached_tokens: int | None`. Orchestrator fills the result's `cached_tokens` and adds it to `self.state["cached_tokens"]` (an int, starting at 0).

- [ ] **Step 1: Write the failing tests** in `tests/test_providers.py`:

```python
def test_anthropic_requests_mark_three_cache_breakpoints():
    path, payload = make_request({**ANTHROPIC, 'model': 'm'}, AGENT_MESSAGES, 1000, tools=[TOOL, TOOL2])
    assert payload['system'] == [{'type': 'text', 'text': SYSTEM, 'cache_control': {'type': 'ephemeral'}}]
    assert payload['tools'][-1]['cache_control'] == {'type': 'ephemeral'} and 'cache_control' not in payload['tools'][0]
    assert payload['messages'][-1]['content'][-1]['cache_control'] == {'type': 'ephemeral'}
    assert json.dumps(payload).count('cache_control') == 3   # Anthropic allows at most 4.

def test_openai_requests_carry_no_cache_markers():
    assert 'cache_control' not in json.dumps(make_request(OPENAI, AGENT_MESSAGES, 1000, tools=[TOOL])[1])

def test_anthropic_cached_tokens_count_as_input():
    chunk = usage_chunk({'input_tokens': 10, 'cache_read_input_tokens': 900, 'cache_creation_input_tokens': 90, 'output_tokens': 5})
    assert (chunk.input_tokens, chunk.cached_tokens, chunk.output_tokens) == (1000, 900, 5)

def test_openai_and_responses_cached_tokens_are_read():
    assert usage_chunk({'prompt_tokens': 1000, 'completion_tokens': 5, 'prompt_tokens_details': {'cached_tokens': 800}}).cached_tokens == 800
    assert usage_chunk({'input_tokens': 1000, 'output_tokens': 5, 'input_tokens_details': {'cached_tokens': 700}}).input_tokens == 1000
```

`ANTHROPIC`, `OPENAI`, `TOOL` and `AGENT_MESSAGES` (system, user, an assistant tool call, a tool result) are small module constants in the test file; reuse any the file already has.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_providers.py -k "cache" -v`
Expected: FAIL (no `cache_control`, no `cached_tokens` attribute)

- [ ] **Step 3: Implement.**
  - **System block.** Anthropic `system` becomes a list with one text block carrying `cache_control`, or is omitted when there is no system text.
  - **Tools.** The last tool definition gets `cache_control`.
  - **Last message.** Its content becomes a list if it is a string, and its last block gets `cache_control`.
  - **`usage_chunk`.** When `cache_read_input_tokens` or `cache_creation_input_tokens` is present, add both to `input_tokens`. `cached_tokens` is the first present of `cache_read_input_tokens`, `prompt_tokens_details.cached_tokens` or `input_tokens_details.cached_tokens`.
  - **Anthropic streaming.** Anthropic sends usage in `message_start`. Keep `decode_chunk` passing that through `usage_chunk` so the fix applies.
  - **Orchestrator.** In the `call` stream loop, keep the last non-None `chunk.cached_tokens`, the same way `input_tokens` is kept, and put it in the result and the state total.

- [ ] **Step 4: Run provider, orchestrator and egress tests**

Run: `uv run pytest tests/test_providers.py tests/test_orchestrator.py tests/test_egress.py -v`
Expected: all PASS. If an existing Anthropic test compares `payload['system']` to a string, update it to the list form: that format change is intended.

- [ ] **Step 5: Commit**

```bash
git add backend/providers.py backend/orchestrator.py tests/test_providers.py
git commit -m "Prompt caching: Anthropic cache breakpoints; count cached input tokens on every API"
```

### Task 4: Tier-up retry clears the pin

**Files:**
- Modify: `backend/tree.py` (`tool_review_work`, the retry branch at :354-357)
- Test: `leo-cli/tests/test_tree.py`

**Interfaces:**
- Consumes: `self.state["models"]` from Task 2.

- [ ] **Step 1: Extend the tests** in `leo-cli/tests/test_tree.py`:
  - `test_a_reject_retries_with_the_feedback`: all of the child's calls use one model.
  - `test_a_second_reject_moves_to_a_stronger_model`: the child's calls before the last attempt are all its first model; every call in the last attempt is `strong-m`.
  - New `test_a_child_keeps_its_model_after_a_fallback`: add a `fail_once` set to `Team`. A model in it answers HTTP 500 on its first call only. Patch `Store.cooldown` to a no-op as in Task 2. With `fail_once={'standard-m'}`, assert `team.models_of('child work') == ['standard-m', 'strong-m', 'strong-m', ...]`, with no `standard-m` after the fallback.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest leo-cli/tests/test_tree.py -k "reject or keeps_its_model" -v`
Expected: the second-reject test fails because the stale pin keeps the last attempt on the old model.

- [ ] **Step 3: Implement.** In the retry branch, when `attempt == MAX_ATTEMPTS` changes the tier, `self.state["models"].pop(agent, None)` and emit the tier-up `warning` from the Design section. Same-tier retries keep the pin.

- [ ] **Step 4: Run the whole suite**

Run: `uv run pytest -v`
Expected: all PASS (live, Docker and browser tests skip as they do today)

- [ ] **Step 5: Commit**

```bash
git add backend/tree.py leo-cli/tests/test_tree.py
git commit -m "Tree: a child's last attempt at a stronger tier starts on a new model"
```

### Task 5: Show it in the QA harness and check on real models

**Files:**
- Modify: `.leo-bench/qa-code/run.py` (result JSON at :118-125). The file is git-ignored, so there is nothing to commit.

- [ ] **Step 1: Add to each result JSON:**
  - `"switches"`: the count of `warning` events whose message contains `moved from`.
  - `"models_per_agent"`: agent name → the distinct models it called, in order, from the run's `model` events grouped by the `agent:<name>:` stage prefix.
  - `"cached_tokens"`: `run['state']['cached_tokens']`.
- [ ] **Step 2: Run one task on each arm** with the server on :8000. Check quota first; see the leocode-qa notes.

Run: `PYTHONPATH=. .venv/bin/python .leo-bench/qa-code/run.py .leo-bench/qa-code/pin1 fix:tree fix:flat`
Expected: every agent in `models_per_agent` lists one model, unless a `switches` entry explains a second. `cached_tokens` is above 0 on providers that report it (Anthropic, OpenAI, Gemini; free OpenRouter models may report nothing). The hidden tests pass at least as often as in `r1`/`r2`.
- [ ] **Step 3: Compare with `r2`.** Record calls, seconds, tokens and pass/fail for `fix` on both arms in a short note at `.leo-bench/qa-code/pin1/NOTES.md`.
