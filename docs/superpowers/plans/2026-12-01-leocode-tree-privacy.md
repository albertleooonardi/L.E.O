# Leocode tree and privacy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Leocode's tree runs children in parallel and shows what really happened, and a private project never sends a request to an untrusted service.

**Architecture:** Batch delegation, progress checks and fallback markers live in `TreeRun` (`backend/tree.py`) with two small hooks in `AgentRun` (`backend/agent.py`). Privacy is one filter in `Orchestrator.candidates` (the single gate every model request passes), fed by a new `backend/privacy.py` and the project's `.leo-cli/settings.json` through `Policy` and `LocalWorkspace`. Leocode's UI gets `/privacy` and `/calls` and new tree-view markers.

**Tech Stack:** Python 3.11, asyncio, httpx `MockTransport`, pytest + pytest-asyncio, Rich.

**Spec:** `docs/superpowers/specs/2026-12-01-leocode-tree-privacy-design.md`

## Global Constraints

- Python 3.11; no new dependencies.
- Every change keeps resuming from checkpoints correct (after approvals, crashes, restarts): a child or tool call never runs twice.
- Tests use the mock providers in `leo-cli/tests/test_tree.py` (`Team`) and `leo-cli/tests/test_sessions.py`; the one live check (Task 10) uses as few OpenRouter requests as possible (about 50 free a day).
- Run tests with `uv run --frozen python -m pytest -q <path> -k <name>`; the full suite is `make test`.
- Work on a new branch `leocode-tree-privacy` from the current `personal-install-extras` HEAD, in a worktree (superpowers:using-git-worktrees). The current checkout has unrelated uncommitted changes (`backend/api.py`, `frontend/…`, `tests/test_ninerouter.py`): never stage them. First commit: the spec and this plan.
- Node ids: legacy single-form delegate `sub-` + `sha1(call_id)[:8]`; batch task `sub-` + `sha1(f"{call_id}:{task_id}")[:8]`.
- Batch: 1 to 6 tasks per `delegate` call; `after` names only earlier ids in the same list; `after` waits for the task to report, not to be accepted.
- Progress check: nudge at 15 steps without a file change, stop at 25.
- Privacy settings shape: `{"privacy": {"mode": "open"|"private", "trusted": ["<service>", …]}}` and `{"env": {"allow": ["NAME", …]}}` in `.leo-cli/settings.json`.
- Service of a connection: `"local"` if `provider["local"]`, else the part of `provider["name"]` before `" · "`, stripped.

## Review Focus

1. **A batch with a bad shape** (duplicate ids, `after` naming a later or unknown id, 0 or 7 tasks, too many agents for `MAX_AGENTS`): the whole call fails with a reason and no child node is created. Test in Task 1.
2. **Resuming in the middle of a batch** after an approval in one child: children that already reported make no new model calls. Test in Task 1.
3. **A private project whose trusted services have no enabled model at all**: the run pauses with the `private` question; it does not crash or fall back. Test in Task 5.
4. **`.leo-cli/settings.json` exists but is not valid JSON**: privacy is private with only local models trusted, and Leocode says why once. Today `Policy.load` silently returns `{}`, which would mean open mode. Test in Task 5.
5. **`SSH_AUTH_SOCK`, `TERM_SESSION_ID` and other names that match the secret pattern but are not secrets**: they are removed (the pattern decides), `PATH`/`HOME`/`LANG` and the version-manager variables always stay, and the `env.allow` list brings any of them back. Test in Task 8.

---

### Task 1: Batch delegation

**Files:**
- Modify: `backend/tree.py` (`delegate_schema`, `tool_delegate`, `run_child` callers, `split_rules`, `manager_system`)
- Test: `leo-cli/tests/test_tree.py` (harness `Team` and new tests)

**Interfaces:**
- Produces: `TreeRun.tool_delegate(self, name, call, tasks=None, agent=None, task=None, kind="worker", size="normal") -> str`. With `tasks` absent and `agent`/`task` given, it is the legacy form (a batch of one with the legacy node id).
- Produces: `batch_node_id(call_id: str, task_id: str | None) -> str` (module function in `backend/tree.py`).
- Produces: node fields `"batch": <call id>`, `"after": [<sibling node ids>]`, and status `"skipped"` (with `"reason"`).

- [ ] **Step 1: Teach the test harness the batch form**

In `Team.__call__`, when `name == 'delegate'` and `'tasks' in arguments`, record `self.children[t['task']] = f"{ident}:{t['id']}"` for each task. `Team.resolve` for `Child` keeps `'sub-' + sha1(self.children[value.task])[:8]`. Add a helper:

```python
def batch(*tasks):
    """tasks: (id, task, after) with after a list of ids; kind worker, agent coding."""
    return ('delegate', {'tasks': [{'id': i, 'agent': 'coding', 'task': t, **({'after': a} if a else {})} for i, t, a in tasks]})
```

- [ ] **Step 2: Write the failing tests**

```python
async def test_a_batch_runs_independent_children_at_once(members, project):
    team = Team({'ROOT': [[batch(('a', 'WORK-A', None), ('b', 'WORK-B', None))], 'done'],
                 'WORK-A': [[write('a.txt')], 'done A'], 'WORK-B': [[write('b.txt')], 'done B']})
    _, session = await run(members(), project, team)
    order = [c['task'] for c in team.calls]
    first_b = next(i for i, t in enumerate(order) if 'WORK-B' in t)
    last_a = max(i for i, t in enumerate(order) if 'WORK-A' in t)
    assert first_b < last_a, 'B started before A finished'
    assert {by_task(session, 'WORK-A')['status'], by_task(session, 'WORK-B')['status']} <= {'in_review', 'accepted', 'not_reviewed'}

async def test_after_waits_for_the_named_task(members, project):
    team = Team({'ROOT': [[batch(('a', 'WORK-A', None), ('c', 'WORK-C', ['a']))], 'done'],
                 'WORK-A': [[write('a.txt')], 'done A'], 'WORK-C': ['done C']})
    await run(members(), project, team)
    order = [c['task'] for c in team.calls]
    assert min(i for i, t in enumerate(order) if 'WORK-C' in t) > max(i for i, t in enumerate(order) if 'WORK-A' in t)

async def test_a_failed_dependency_skips_its_dependents(members, project):
    team = Team({'ROOT': [[batch(('a', 'WORK-A', None), ('c', 'WORK-C', ['a']))], 'done']}, fail_tasks=('WORK-A',))
    _, session = await run(members(), project, team)
    assert by_task(session, 'WORK-C')['status'] == 'skipped' and not team.models_of('WORK-C')

@pytest.mark.parametrize('tasks', [
    [('a', 'WORK-A', None), ('a', 'WORK-B', None)],              # duplicate id
    [('a', 'WORK-A', ['b']), ('b', 'WORK-B', None)],             # after names a later id
    [(f't{i}', f'WORK-{i}', None) for i in range(7)],             # more than 6
])
async def test_a_bad_batch_starts_nothing(members, project, tasks):
    team = Team({'ROOT': [[batch(*tasks)], 'gave up']})
    _, session = await run(members(), project, team)
    assert list(nodes(session)) == ['main']
    assert 'Error' in next(m['content'] for m in team.calls[-1]['body']['messages'] if m['role'] == 'tool')

async def test_a_resumed_batch_does_not_rerun_finished_children(members, project):
    # WORK-B writes a file and autorun is off, so B pauses for approval after A has reported.
    team = Team({'ROOT': [[batch(('a', 'WORK-A', None), ('b', 'WORK-B', ['a']))], 'done'],
                 'WORK-A': ['done A'], 'WORK-B': [[write('b.txt')], 'done B']})
    sessions, session = await run(members(), project, team, autorun=False)
    assert session.status == 'waiting'
    calls_for_a = len(team.models_of('WORK-A'))
    sessions.answer(session, 'once')
    await asyncio.wait_for(session.task, 30)
    assert len(team.models_of('WORK-A')) == calls_for_a and session.status == 'completed'
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run --frozen python -m pytest -q leo-cli/tests/test_tree.py -k "batch or after_waits or dependency"`
Expected: FAIL (the schema has no `tasks`; `tool_delegate` rejects the call).

- [ ] **Step 4: Implement**

- `delegate_schema`: properties `tasks` (array of objects with `id`, `agent` (skill enum), `task`, `kind`, `size`, `after` (array of strings)), plus the legacy `agent`/`task`/`kind`/`size` for old transcripts; `required: []`. The description says: put every independent piece in one call; `after` orders pieces that need another's result.
- `tool_delegate`: normalise the legacy form to one task with `task_id=None`; validate the whole list first (1–6 tasks, unique ids, `after` only earlier ids, each task's `kind`/`size`/`agent` as today, `MAX_AGENTS` and the quota guard for the whole batch); on any error return `"Error: …"` before creating a node. Then create every node (`add_node`, with `batch` and `after`), and run them: start each task whose `after` nodes have reported, `asyncio.wait(..., return_when=FIRST_COMPLETED)`, start what became ready; a task whose `after` node `failed` or was `skipped` becomes `skipped` with `reason`. Workers keep taking `self.gate` inside `run_child`. Return the reports joined in list order, each through `reported()`; a skipped task reads `"Skipped <id>: <reason>"`.
- `split_rules` and `manager_system`: one `delegate` call per split, with every piece in `tasks` and `after` for order.

- [ ] **Step 5: Run the new tests and the whole tree file**

Run: `uv run --frozen python -m pytest -q leo-cli/tests/test_tree.py`
Expected: PASS (the 54 existing tests still pass on the legacy form).

- [ ] **Step 6: Commit**

```bash
git add backend/tree.py leo-cli/tests/test_tree.py
git commit -m "Leocode tree: batch delegation runs children in parallel and in order"
```

### Task 2: Levels from the enabled models

**Files:**
- Modify: `backend/orchestrator.py` (`candidates`), `backend/tree.py` (`levels`)
- Test: `leo-cli/tests/test_tree.py`

**Interfaces:**
- Produces: `Orchestrator.candidates(role, skill=None, difficulty=None, tools=False, tier=None, available_only=True)`. With `available_only=False` it skips the cooldown and blocked-quota filters only; every other filter (enabled, paid, tools, privacy from Task 5) stays.

- [ ] **Step 1: Write the failing test**

```python
async def test_levels_come_from_enabled_models_even_when_one_is_cooling_down(members, project):
    account = members()
    store = account.store()
    light = next(c for c in store.list_connections(account.user_id) if c['model'] == 'light-m')
    store.cooldown(light['id'], 600)
    team = Team({'ROOT': ['nothing to do']})
    _, session = await run(account, project, team)
    assert session.run['state']['agent']['tree']['levels'] == ['strong', 'standard', 'light']
```

- [ ] **Step 2: Run it to see it fail**

Run: `uv run --frozen python -m pytest -q leo-cli/tests/test_tree.py -k cooling_down`
Expected: FAIL, levels `['strong', 'standard']`.

- [ ] **Step 3: Implement** the `available_only` parameter and call `self.o.candidates("agent", tools=True, available_only=False)` in `levels()`.

- [ ] **Step 4: Run the tree tests**

Run: `uv run --frozen python -m pytest -q leo-cli/tests/test_tree.py tests/test_orchestrator.py`
Expected: PASS.

- [ ] **Step 5: Commit**: `git commit -m "Leocode tree: levels come from enabled models, not the ones free this second"` (stage the two source files and the test).

### Task 3: Visible fallback

**Files:**
- Modify: `backend/tree.py` (`after_step`)
- Test: `leo-cli/tests/test_tree.py`

**Interfaces:**
- Produces: node field `"fell_back_to": "<tier>" | None`; one `warning` event per node, text: `"<node> is a <tier> <kind> but is running on a <tier2> model (<model>): no <tier> model was available."`
- Consumes: the answering model's tier from `self.o.state["providers"]` (match on `model`).

- [ ] **Step 1: Write the failing test**

```python
async def test_a_worker_on_another_levels_model_is_marked(members, project):
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']}, fail_models=('light-m',))
    sessions, session = await run(members(), project, team)
    node = by_task(session, 'WORK-A')
    assert node['tier'] == 'light' and node['fell_back_to'] == 'standard'
    warnings = [e['data']['message'] for e in sessions.events(session) if e['kind'] == 'warning']
    assert sum('is a light worker but is running on a standard model' in w for w in warnings) == 1
```

- [ ] **Step 2: Run it to see it fail** (`-k another_levels_model`): KeyError `fell_back_to`.
- [ ] **Step 3: Implement** in `after_step`: compare tiers, `update(name, fell_back_to=…)`, emit the warning only when the value changes from `None`.
- [ ] **Step 4: Run** `leo-cli/tests/test_tree.py`: PASS.
- [ ] **Step 5: Commit**: `"Leocode tree: say when an agent runs on another level's model"`.

### Task 4: Worker progress check

**Files:**
- Modify: `backend/agent.py` (new hook in `loop`), `backend/tree.py` (`after_step`, `record`, the hook)
- Test: `leo-cli/tests/test_tree.py`

**Interfaces:**
- Produces: `AgentRun.early_report(self, name, t) -> str | None` (default `None`), checked in `loop` right before each model call; a string ends the agent with that report.
- Produces: constants `IDLE_NUDGE = 15`, `IDLE_STOP = 25` in `backend/tree.py`; node field `"idle_steps": int` (reset by a successful `write_file`/`edit_file` in `record`).
- Nudge text (exact): `"You have run 15 steps without changing a file. Report what you found and what is blocking you."`
- The stop report starts with `"(Stopped after 25 steps without changing a file.)"` followed by the last 3 commands from the node's `commands`.

- [ ] **Step 1: Write the failing test**

```python
async def test_a_worker_that_changes_nothing_reports_early(members, project):
    team = Team({'ROOT': [[delegate('WORK-A')], 'done'], 'WORK-A': [[('bash', {'command': 'echo hi'})]] * 40})
    _, session = await run(members(), project, team)
    assert len(team.models_of('WORK-A')) == 25
    later = [c for c in team.calls if 'WORK-A' in c['task']][15:]
    assert any('You have run 15 steps without changing a file' in (m.get('content') or '') for c in later for m in c['body']['messages'])
    assert by_task(session, 'WORK-A')['status'] in ('in_review', 'accepted', 'not_reviewed')
```

- [ ] **Step 2: Run it to see it fail**: 40 calls instead of 25.
- [ ] **Step 3: Implement**: count in `after_step` for workers only; at `IDLE_NUDGE` append the nudge as a user message once; `early_report` returns the stop report at `IDLE_STOP`. Only workers count (parents never write).
- [ ] **Step 4: Run** `leo-cli/tests/test_tree.py tests/test_agent.py`: PASS.
- [ ] **Step 5: Commit**: `"Leocode tree: a worker that changes nothing reports back early"`.

### Task 5: Private projects in the engine (fail closed)

**Files:**
- Create: `backend/privacy.py`
- Modify: `backend/orchestrator.py` (`candidates`, end of `call`), `backend/agent.py` (`loop`), `leo-cli/leo_cli/policy.py` (`privacy`), `leo-cli/leo_cli/workspace.py` (`LocalWorkspace.privacy`)
- Test: create `tests/test_privacy.py` (unit) and `leo-cli/tests/test_privacy_tree.py` (through sessions; import the `Team`, `members`, `run`, `delegate` helpers from `test_tree`)

**Interfaces:**
- Produces in `backend/privacy.py`:
  - `service(provider: dict) -> str`
  - `parse(raw) -> dict` returning `{"mode": "open" | "private", "trusted": list[str]}`: `None` → open; unknown mode → private with `trusted == []`.
  - `allowed(provider: dict, privacy: dict | None) -> bool`: open or `None` → True; local → True; else `service(provider) in trusted`.
  - `class PrivateBlocked(ValueError)`
  - `UNREADABLE = {"mode": "private", "trusted": [], "unreadable": True}`
- Produces: `Policy.privacy -> dict` (property; settings file missing → `parse(None)`; present but invalid JSON → `UNREADABLE`); `LocalWorkspace.privacy -> dict` returning `self.policy.privacy` (or `parse(None)` without a policy).
- Orchestrator: filter with `allowed(p, getattr(self.sandbox, "privacy", None))` right after `choices` is built; in private mode, the final `raise ValueError(...)` of `call` (and an empty candidate list) raise `PrivateBlocked` with the same text.
- Agent loop: on `PrivateBlocked`, id = `self.state.setdefault("private_pending", f"private:{name}:{n}")` with `n` = `self.state["private_blocks"]` incremented when a new id is made; `self.approval(id, "private", f"No trusted model answered ({exc}). Try again?", {"trusted": ", ".join(trusted) or "local models only", "reason": str(exc)})`. Answered: pop `private_pending`; yes → retry the step; no → `raise ValueError("Stopped: no trusted model was available.")`. A successful call pops a stale `private_pending`.

- [ ] **Step 1: Write the failing unit tests** (`tests/test_privacy.py`)

```python
from backend.privacy import allowed, parse, service

def test_service_is_where_the_request_goes():
    assert service({'name': 'OpenRouter · NVIDIA: Nemotron 3 Ultra (free)', 'local': False}) == 'OpenRouter'
    assert service({'name': 'ChatGPT (Codex) · gpt-6-astra', 'local': False}) == 'ChatGPT (Codex)'
    assert service({'name': 'Ollama · llama', 'local': True}) == 'local'

def test_unknown_modes_fail_closed():
    assert parse(None) == {'mode': 'open', 'trusted': []}
    assert parse({'mode': 'secret'}) == {'mode': 'private', 'trusted': []}

def test_only_trusted_services_and_local_models_are_allowed():
    private = parse({'mode': 'private', 'trusted': ['OpenRouter']})
    assert allowed({'name': 'OpenRouter · x', 'local': False}, private)
    assert not allowed({'name': 'Google AI Studio · y', 'local': False}, private)
    assert allowed({'name': 'Ollama · z', 'local': True}, private)
```

- [ ] **Step 2: Write the failing session tests** (`leo-cli/tests/test_privacy_tree.py`)

```python
def private(project, trusted):
    (project / '.leo-cli').mkdir(exist_ok=True)
    (project / '.leo-cli' / 'settings.json').write_text(json.dumps({'privacy': {'mode': 'private', 'trusted': trusted}}))

async def test_a_private_project_uses_only_trusted_services(members, project):
    private(project, ['strong-m'])
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']})
    await run(members(), project, team)
    assert {c['model'] for c in team.calls} == {'strong-m'}

async def test_a_private_project_fails_closed_and_asks(members, project):
    private(project, ['strong-m'])
    team = Team({'ROOT': ['done']}, fail_models=('strong-m',))
    sessions, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private'
    assert {c['model'] for c in team.calls} == {'strong-m'}
    sessions.answer(session, 'deny')
    await asyncio.wait_for(session.task, 30)
    assert 'no trusted model' in (session.run['error'] or '').lower()

async def test_trusted_services_without_a_model_pause_instead_of_crashing(members, project):
    private(project, ['Nobody'])
    team = Team({'ROOT': ['done']})
    _, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private' and not team.calls

async def test_unreadable_settings_fail_closed(members, project):
    (project / '.leo-cli').mkdir(exist_ok=True)
    (project / '.leo-cli' / 'settings.json').write_text('{"privacy": ')
    team = Team({'ROOT': ['done']})
    _, session = await run(members(), project, team)
    assert session.status == 'waiting' and not team.calls
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run --frozen python -m pytest -q tests/test_privacy.py leo-cli/tests/test_privacy_tree.py`
Expected: FAIL (`backend.privacy` does not exist).

- [ ] **Step 4: Implement** the interfaces above. Apply the privacy filter in `candidates` before the `available_only` branch, so `levels()` (Task 2) only counts trusted models: in the "fails closed" test that leaves one level, and the root itself pauses.

- [ ] **Step 5: Run**: `uv run --frozen python -m pytest -q tests/test_privacy.py leo-cli/tests/ tests/test_orchestrator.py tests/test_agent.py`
Expected: PASS.

- [ ] **Step 6: Commit**: `"Private projects: only trusted services, and a pause instead of fallback"` (stage the five source files and two test files).

### Task 6: `/privacy` and the private question in the UI

**Files:**
- Modify: `leo-cli/leo_cli/ui.py` (`HELP` Settings group, `SUBCOMMANDS`, new `cmd_privacy`, `approval_view` case `private`, `KINDS`, `cmd_autorun`), `leo-cli/leo_cli/policy.py` (`set_privacy`)
- Test: `leo-cli/tests/test_app.py` (uses the `ui` fixture and `text_of`)

**Interfaces:**
- Consumes: `Policy.privacy`, `backend.privacy.service`.
- Produces: `Policy.set_privacy(mode: str, trusted: list[str]) -> None`, which writes `privacy` into `.leo-cli/settings.json` and keeps every other key (`autorun`, `allow`, `env`).
- `/privacy` prints the mode, the trusted services, and the services of the enabled models. `/privacy private <service>…` (services may contain spaces: accept the remainder split on commas, e.g. `/privacy private OpenRouter, ChatGPT (Codex)`) saves it; with no service it refuses and lists the services in use. `/privacy open` saves open mode. Both print that OpenRouter passes requests to the host serving the model when OpenRouter is trusted.
- `/autorun on` in a private project adds one line: commands will run without anyone approving them.

- [ ] **Step 1: Write the failing tests**

```python
async def test_privacy_command_saves_the_project_setting(ui, project):
    await ui.command('/autorun on --save')
    await ui.command('/privacy private OpenRouter, ChatGPT (Codex)')
    saved = json.loads((project / '.leo-cli' / 'settings.json').read_text())
    assert saved['privacy'] == {'mode': 'private', 'trusted': ['OpenRouter', 'ChatGPT (Codex)']} and saved['autorun'] is True
    await ui.command('/privacy open')
    assert json.loads((project / '.leo-cli' / 'settings.json').read_text())['privacy']['mode'] == 'open'

async def test_privacy_private_without_a_service_refuses(ui, project):
    await ui.command('/privacy private')
    settings = project / '.leo-cli' / 'settings.json'
    assert not settings.exists() or 'privacy' not in json.loads(settings.read_text())
    assert 'Name at least one service' in text_of(ui.console)

def test_the_private_question_shows_the_trusted_services():
    view = approval_view({'kind': 'private', 'message': 'No trusted model answered (x). Try again?',
                          'detail': {'trusted': 'OpenRouter', 'reason': 'x'}})
    assert 'OpenRouter' in render_text(view)
```

Use the file's existing way of rendering a Rich renderable to text for `render_text`; the refusal message must contain `"Name at least one service"`.

- [ ] **Step 2: Run them to see them fail** (`-k privacy`): unknown command `/privacy`.
- [ ] **Step 3: Implement** the interfaces above; add `("/privacy [open|private SERVICES]", "keep this project's prompts on services you trust")` to the Settings group.
- [ ] **Step 4: Run** `leo-cli/tests/test_app.py leo-cli/tests/test_cli_ux.py`: PASS.
- [ ] **Step 5: Commit**: `"Leocode: /privacy and the fail-closed question"`.

### Task 7: No silent self-review

**Files:**
- Modify: `backend/orchestrator.py` (`candidates`, `call` accept `avoid`), `backend/tree.py` (`call_options`, `tool_review_work`)
- Test: `leo-cli/tests/test_tree.py`

**Interfaces:**
- Produces: `Orchestrator.call(..., avoid: list[str] | None = None)` passed to `candidates(..., avoid=None)`; models in `avoid` sort last (never removed), after the tier ordering.
- `TreeRun.call_options(name)` returns `{"tier": …, "avoid": [models of the agent_step events of this node's children whose status is in_review]}`.
- Node field `"self_reviewed": True` when the `review_work` call came from a step whose model is in that child's models; warning text: `"The work on \"<task[:80]>\" was reviewed by the same model that did it."`; `run()` adds such nodes to the final answer under `**Reviewed by its own model:**`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_review_goes_to_another_model(members, project):
    # Two strong models and a light one that fails: the worker falls back onto a strong model, the root's own level.
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], [('review_work', {'agent': Child('WORK-A'), 'verdict': 'accept'})], 'done'],
                 'WORK-A': ['done A']}, fail_models=('light-m',))
    await run(members(models=('strong-m', 'strong-n', 'light-m')), project, team)
    worker_model = team.models_of('WORK-A')[-1]
    review_call = [c for c in team.calls if 'ROOT' in c['task']][1]
    assert worker_model.startswith('strong') and review_call['model'] != worker_model

async def test_a_self_review_is_marked(members, project):
    team = Team({'ROOT': [[delegate('WORK-A')], [('review_work', {'agent': Child('WORK-A'), 'verdict': 'accept'})], 'done'],
                 'WORK-A': ['done A']}, fail_models=('standard-m', 'light-m'))  # only strong-m answers
    _, session = await run(members(), project, team)
    assert by_task(session, 'WORK-A')['self_reviewed'] is True
    assert 'Reviewed by its own model' in session.run['output']
```

- [ ] **Step 2: Run them to see them fail** (`-k "review_goes or self_review"`).
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `leo-cli/tests/test_tree.py tests/test_orchestrator.py`: PASS.
- [ ] **Step 5: Commit**: `"Leocode tree: reviews avoid the model that did the work, and say when they could not"`.

### Task 8: Commands without secrets

**Files:**
- Modify: `leo-cli/leo_cli/workspace.py` (`scrubbed_environment`, `LocalWorkspace.exec`, `environment()` text), `leo-cli/leo_cli/policy.py` (`env_allow` property)
- Test: `leo-cli/tests/test_local.py`

**Interfaces:**
- Produces: `scrubbed_environment(environ: Mapping[str, str], allow: Iterable[str] = ()) -> dict[str, str]` in `workspace.py`.
  - Removed: names matching `(?i)(KEY|TOKEN|SECRET|PASSW|CREDENTIAL|PRIVATE|COOKIE|SESSION|AUTH)` and names starting with `LEO_`.
  - Always kept: `PATH`, `HOME`, `USER`, `SHELL`, `LANG`, `TERM`, `TMPDIR`, `PWD`, names starting with `LC_`, `NVM_`, `PYENV_`, `CONDA_`, and `VIRTUAL_ENV`.
  - `allow` names are kept whatever they match.
- Produces: `Policy.env_allow -> list[str]` from `settings["env"]["allow"]`.
- `environment()` adds: `"Secrets such as API keys are not in the environment of your commands; if a command needs one, ask the user."`

- [ ] **Step 1: Write the failing tests**

```python
def test_secrets_stay_out_of_commands():
    env = {'PATH': '/bin', 'HOME': '/h', 'OPENROUTER_API_KEY': 'k', 'GITHUB_TOKEN': 't', 'LEO_CLI_KEYRING': 'file',
           'SSH_AUTH_SOCK': '/s', 'TERM_SESSION_ID': 'x', 'LC_ALL': 'C', 'NVM_DIR': '/n', 'DATABASE_URL': 'pg://', 'EDITOR': 'vim'}
    kept = scrubbed_environment(env, allow=['SSH_AUTH_SOCK'])
    assert set(kept) == {'PATH', 'HOME', 'SSH_AUTH_SOCK', 'LC_ALL', 'NVM_DIR', 'DATABASE_URL', 'EDITOR'}

async def test_a_command_cannot_print_a_key(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-secret')
    workspace = LocalWorkspace(tmp_path)
    result = await workspace.exec('s', 'echo "[$OPENROUTER_API_KEY]"')
    assert '[sk-secret]' not in result['output'] and '[]' in result['output']
```

Match `exec`'s real return shape in `test_local.py`'s existing exec tests.

- [ ] **Step 2: Run them to see them fail** (`-k "secrets or print_a_key"`).
- [ ] **Step 3: Implement**: `exec` passes `env=scrubbed_environment(os.environ, self.policy.env_allow if self.policy else ())`.
- [ ] **Step 4: Run** `leo-cli/tests/`: PASS.
- [ ] **Step 5: Commit**: `"Leocode: commands run without the owner's secrets"`.

### Task 9: `/calls`, and compaction calls that name their agent

**Files:**
- Modify: `backend/agent.py` (`compact` stage), `leo-cli/leo_cli/treeview.py` (`agent_usage`), `backend/store.py` (`calls_of`), `leo-cli/leo_cli/panels.py` (`calls_view`), `leo-cli/leo_cli/ui.py` (`cmd_calls`, `HELP`)
- Test: `leo-cli/tests/test_treeview.py`, `leo-cli/tests/test_app.py`

**Interfaces:**
- Compaction stage becomes `f"agent:compact:{name}:{n}"`; `agent_usage` keeps counting it under `"compact"` (rows whose second part is `compact`).
- Produces: `Store.calls_of(conversation_ids: list[str], user_id: str) -> list[dict]` (every call row of those conversations' runs, oldest first, with `created_at`, `stage`, `provider`, `model`, `status`, `input_tokens`, `output_tokens`).
- Produces: `calls_view(rows: list[dict], g) -> Table`: columns time (`%H:%M:%S`), agent (`root` for `main`, `compaction` for compact rows with `(for <node>)` after the status), service (`backend.privacy.service({"name": row["provider"], "local": False})`), model (`short_model`), status (`ok` / `failed`), tokens.
- `/calls` shows the current session; `/calls all` every session on this folder (`sessions.history()`).

- [x] **Step 1: Write the failing tests**

```python
def test_compaction_is_counted_apart_from_agents():
    rows = [{'stage': 'agent:compact:sub-1:1', 'status': 'completed', 'input_tokens': 5, 'output_tokens': 1, 'cost': 0},
            {'stage': 'agent:sub-1:1', 'status': 'completed', 'input_tokens': 2, 'output_tokens': 1, 'cost': 0}]
    usage = agent_usage(rows)
    assert usage['compact']['calls'] == 1 and usage['sub-1']['calls'] == 1

async def test_calls_lists_every_call_with_its_service(ui, project):
    await ui.command('Create hello.txt')  # the fixture's model answers
    await ui.command('/calls')
    out = text_of(ui.console)
    assert 'root' in out and 'ok' in out
```

Use the `ui` fixture's existing way of sending a prompt and waiting for it (see `test_a_skill_command_starts_a_task_and_cost_reports_it`).

- [x] **Step 2: Run them to see them fail.**
- [x] **Step 3: Implement** the interfaces above.
- [x] **Step 4: Run** `leo-cli/tests/ tests/test_agent.py`: PASS.
- [x] **Step 5: Commit**: `"Leocode: /calls shows which service saw each step"`.

### Task 10: Tree view markers, then one live run

**Files:**
- Modify: `leo-cli/leo_cli/treeview.py` (`WORDS`, `FINISHED`, `glyph_of`, `right_side`, `box_lines`)
- Test: `leo-cli/tests/test_treeview.py`

**Interfaces:**
- Consumes: node fields `fell_back_to` (Task 3), `self_reviewed` (Task 7), status `skipped` and `after` (Task 1), the node's `model`.
- Each row shows the service before the short model name (`OpenRouter · nemotron-3-ultra`); markers: `skipped` (a finished state, word "skipped"), `↓ on <tier>` for `fell_back_to` (ASCII `on <tier>`), `self-reviewed`. A node with `after` shows `after <ids>` in the full view.

- [x] **Step 1: Write the failing tests** in `test_treeview.py`, built with the file's existing node helper:
  - `test_markers_show_fallback_self_review_and_skips`: three nodes with `fell_back_to='standard'`, `self_reviewed=True`, status `skipped`; the rendered text contains `on standard`, `self-reviewed`, `skipped`, in ASCII and Unicode.
  - `test_rows_name_the_service`: a node with model `openrouter/x/y` and provider name `OpenRouter · Y` shows `OpenRouter`.
- [x] **Step 2: Run them to see them fail.**
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `make test`. Expected: all pass.
- [x] **Step 5: Commit**: `"Leocode tree view: service, fallback, self-review and skipped markers"`.
- [x] **Step 6: Live check** (one run, real models, check the quota first with `/usage`): in a scratch folder, `leocode`, prompt "Create add.py and sub.py with one function each and a test for each; use separate workers." Pass when `/tree` shows two workers that overlapped in time (their first and last `agent_step` events interleave), and `/calls` lists every step with its service. Then `/privacy private OpenRouter` and repeat a one-line prompt: `/calls` shows only OpenRouter. Report the result, with the `/tree` and `/calls` output, to the owner.

**Verification on 2 December 2026 (WIB).** The backend and CLI suites passed 690 tests and skipped 64 integration tests. The two live workers' `agent_step` events interleaved, and all six generated arithmetic tests passed. `/calls` logged 15 successful Codex calls in the open project and one successful OpenRouter call in the private project. The open run used Codex to preserve the OpenRouter free quota.
