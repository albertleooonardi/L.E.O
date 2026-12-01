# Leocode: private projects, separate reviewers, and a tree that works in parallel

Date: 2026-12-01 · Scope: L.E.O.C.O.D.E (`leo-cli/` and the engine code it runs: `backend/tree.py`, `backend/agent.py`,
`backend/orchestrator.py`). The web chat is out of scope.

## Why

Two things came together.

1. **Sarah's review** (an AI-security reader of the beta). Her points:
   - Fallback decides who sees your data. When one model fails and L.E.O. moves to another, the prompt can reach a
     different company without anyone deciding that. Sensitive work should **fail closed**: stop instead of falling back.
   - The model that does the work should not be the one that approves it (separation of duties).
   - Can L.E.O. show afterwards which provider saw each request?
   - Earlier reply to her also named a gap: commands the agent runs see every environment variable, API keys included.
2. **"I only ever see one model working."** An investigation of all 22 tree runs on this Mac found four causes:
   - A parent waits for each child before it can start the next. Parallel work only happens when a model sends
     several `delegate` calls in one reply, which happened in 1 of 22 runs.
   - The only light model (LFM3-1.7B) looped on `bash` for 37 steps while everything above it waited.
   - When the shared OpenRouter limit runs out, fallback puts every level on the one model left (Crouton Alpha on
     6 November), silently.
   - The tree's levels are fixed from the models usable at the first second of a run; six runs started while other
     models were cooling down and stayed one-level trees.

Success: on a task that splits, the tree view shows several children working at once on different models; a private
project never sends a request to a service the owner did not trust; and `/calls` answers "which provider saw what".

## Where models and data are reached today

Every model request in Leocode goes through one function, `Orchestrator.call` → `providers.stream`
(`backend/orchestrator.py`). It is called from two places in agent runs:

| Caller | What is sent | Stage name in the call ledger |
| --- | --- | --- |
| `AgentRun.loop` (`agent.py`), every step of root, managers, workers | the node's transcript and tool schemas | `agent:<node>:<step>` |
| `AgentRun.compact` (`agent.py`) | older steps of a transcript, to be summarized by a light model | `agent:compact:<n>` |

(`discovery.py` also sends "Reply with the word OK." when a model is added; it carries no user data and is out of scope.)

Data also leaves the Mac through tools: `web_search` and `read_url` (any node), the user's MCP servers (workers; parents
get the read-only ones), and `bash`, which runs in the user's shell with the full environment
(`leo-cli/leo_cli/workspace.py`, `LocalWorkspace.exec`).

Every call, including failed ones, is already recorded locally in the `calls` table with provider and model. Only the
summary synced to the server is per-model totals. What is missing is a way to see the record.

## Goals

1. Private projects that fail closed.
2. No node reviews work done by its own model without that being visible.
3. Commands run without the owner's secrets.
4. A `/calls` view: which agent, which service, which model, did it work.
5. Batch delegation: a parent starts several children in one call, in dependency order, in parallel.
6. The tree's levels come from the models the owner enabled, not from what happened to be usable at the start.
7. The tree view shows a node that fell back to another level's model, and each node's service and review state.
8. A worker that makes no progress reports back early instead of using all its steps.

## Non-goals

- GraphLLM's budgets, connection contract, and "too big" escalation. They come next and build on goal 5.
- Private mode for web tools and MCP servers. Search queries a model writes can contain project details; that is a
  known gap, written down here, for a later change.
- Reading secret files (`~/.aws/credentials`, `.env`). Goal 3 covers environment variables only.
- The web chat, the server's flat agent, and Deep mode.
- Changing tier labels of models. LFM3-1.7B stays "light"; goal 8 limits the damage a weak worker can do.

## Anti-goals (would make this a failure even if it works)

- A private project that ever sends a request to an untrusted service, including through compaction or a retry.
- A private mode that quietly behaves like open mode when settings are missing or unreadable.
- Batch delegation that breaks resuming after an approval pause or a restart: a child must never run twice.
- Stripping environment variables so aggressively that ordinary builds break (`PATH`, `HOME`, `LANG`, tool versions).

## Approaches considered

**Where private mode is set.** Per project (chosen by the owner), per prompt, or per model. Per project is set once and
cannot be forgotten on the one prompt that matters; a per-prompt override can come later.

**Running children at once.**
- *Batch delegation (chosen by the owner).* One `delegate` call carries a list of subtasks with optional `after`
  dependencies; the engine runs them in parallel and in order and returns all reports. Works with models that make one
  tool call per reply, keeps today's resume behaviour, and gives GraphLLM its "siblings wait for each other".
- *Background children with a `wait` tool.* More flexible, but parents only read and review, every wait is another
  model call, and resuming half-finished background tasks is hard. Rejected.
- *Prompt only* ("send several delegate calls at once"). Already in the prompt; models ignored it in 21 of 22 runs. Rejected.

## Design

### 1. Private projects that fail closed

**Setting.** Saved in the project's `.leo-cli/settings.json`, next to `autorun` and the remembered approvals:

```json
{"privacy": {"mode": "private", "trusted": ["OpenRouter"]}}
```

- `mode` is `"open"` (default, today's behaviour) or `"private"`.
- `trusted` lists **services**: where the request is actually sent. A connection's service is the part of its name
  before ` · ` (`"OpenRouter · NVIDIA: Nemotron 3 Ultra (free)"` → `OpenRouter`; `"ChatGPT (Codex) · gpt-6-astra"` →
  `ChatGPT (Codex)`). Local connections (`p["local"]`) are always trusted.
- A settings file that says `"private"` but cannot be parsed, or has an unknown mode, is treated as private with nothing
  but local models trusted (anti-goal: no silent open mode).

**Commands** (in the Settings group of `/help`):
- `/privacy` shows the mode, the trusted services, and the services the enabled models use.
- `/privacy private <service> [<service> …]` turns it on and sets the trusted list. With no service, it refuses and lists
  the services in use. Local-only setups can use `/privacy private local`.
- `/privacy open` turns it off.

The UI says plainly that a request through OpenRouter is also passed to the host that serves the model.

**How the engine applies it.** `LocalWorkspace` exposes `privacy` (from `Policy`). `Orchestrator.candidates` reads
`getattr(self.sandbox, "privacy", None)` and, in private mode, keeps only trusted connections **before** any ranking or
fallback ordering. Because every model request goes through `candidates`, this covers agent steps, retries, fallback,
and compaction in one place.

**Failing closed.** In private mode, when no trusted connection answers, `Orchestrator.call` raises `PrivateBlocked`
(a subclass of `ValueError`, so existing handling still stops a node). `AgentRun.loop` catches it and turns it into an
approval through the existing `self.approval(...)` mechanism:

- id `private:<node>:<count>` (count kept in the agent state, so each occurrence gets its own question),
- kind `private`, message "No trusted model answered (OpenRouter: limit used up). Try again?",
- yes retries the same step with trusted models only; no stops the run with "Stopped: no trusted model was available."

There is no "use another service this once" answer: to widen trust, the owner changes the setting. `ui.py`'s approval
rendering gets a case for `private` that shows the reason and the trusted list.

### 2. No silent self-review

When a parent reviews, the engine knows which models did the child's work: the `model` of each `agent_step` event
for that child (also recorded per call in the ledger).

- `TreeRun.call_options` adds `avoid=<models used by children now in_review>` for a parent's steps.
  `Orchestrator.call` / `candidates` accept `avoid` and sort those models last (same idea as today's reviewer rule
  `p["model"] == writer and role == "reviewer"`). They are never removed, so a review can still happen.
- If the step that calls `review_work` ran on a model in `avoid`, the child's node gets `"self_reviewed": true` and a
  warning event: "The work on … was reviewed by the same model that did it." The tree view and the final answer show it,
  like `not_reviewed` today.

Commands in ask mode are approved by the owner, not a model, so that part of Sarah's point already holds; with
`/autorun on` it does not, and `/autorun on` in a private project says so once.

### 3. Commands without secrets

`LocalWorkspace.exec` passes `env=scrubbed_environment()` to `create_subprocess_exec`.

- Removed: names matching `(?i)(KEY|TOKEN|SECRET|PASSW|CREDENTIAL|PRIVATE|COOKIE|SESSION|AUTH)` and the `LEO_*`
  variables. Kept regardless: `PATH`, `HOME`, `USER`, `SHELL`, `LANG`, `LC_*`, `TERM`, `TMPDIR`, `PWD`, and the
  version-manager variables (`NVM_*`, `PYENV_*`, `VIRTUAL_ENV`, `CONDA_*`).
- The project can keep a removed variable: `"env": {"allow": ["DATABASE_URL"]}` in `.leo-cli/settings.json`.
- This applies in both modes. The workspace's `environment` description tells the agent that secrets are not in the
  environment and that it should ask for them instead of searching for them.
- MCP servers keep their configured environment (they are started by the owner's configuration, not by the agent).

### 4. `/calls`

A new command in the Models and account group: the session's model calls from the local `calls` table, newest last, one
line each:

```
14:02:11  root        OpenRouter       nemotron-3-ultra:free      ok      1.2k → 210 tokens
14:02:40  sub-2c3f    OpenRouter       lfm-3-1.7b:free            failed  429
14:02:41  sub-2c3f    OpenRouter       nemotron-3.5-lightning     ok
14:05:03  compaction  OpenRouter       particle-1:free            ok      (for sub-2c3f)
```

- Columns: time, agent (from the stage), service, model, status, tokens. `/calls all` shows every session on this folder.
- Compaction calls get the node in their stage: `agent:compact:<node>:<n>`. `treeview.agent_usage` must be updated so
  compaction still counts as `compact` and is not mistaken for a node.
- Read only; nothing new is sent to the server.

### 5. Batch delegation

**Schema.** `delegate` takes a list:

```json
{"tasks": [
  {"id": "backend", "agent": "coding", "task": "…", "kind": "manager", "size": "normal"},
  {"id": "pages",   "agent": "frontend", "task": "…"},
  {"id": "tests",   "agent": "coding", "task": "…", "after": ["backend"]}
]}
```

- `id` is a short name unique in the call; `after` may only name ids earlier in the same list (as in Deep mode's plans:
  no cycles, checked before anything starts). `kind`, `size` and `agent` keep today's meaning and validation.
- 1 to 6 tasks per call. The whole batch is checked against `MAX_AGENTS` and the quota guard before any child starts;
  if it does not fit, the call fails with the reason and nothing starts.
- The description says to put every independent piece in one call.
- The old single form (`{"agent", "task", "kind", "size"}` with no `tasks`) is still accepted as a batch of one, with the
  same node id as before (`sub-` + sha1(call id)[:8]). Transcripts saved before this change contain that form, and a
  resumed run must not start those children again.
- `after` waits for the named task to **report**, not to be accepted: review happens after the whole batch returns.

**Running it.** Node ids stay deterministic: `sub-` + sha1(`call id` + task id)[:8], so a resumed run finds the same
nodes. `tool_delegate` starts every task whose `after` tasks have reported, waits for any to finish, then starts the
ones that became ready. Workers still take a place from the run's gate (`agent_parallel`, default 3); managers do not.
A task whose dependency failed is not started; its node is marked `skipped` with the reason. When all are done, the
call returns one combined result: each child's report with its id and evidence, in list order.

**Resume and approvals.** A child that finished keeps its report in its transcript, so re-running the call returns it
without new model calls (today's `run_child` already does this). An approval inside any child pauses the batch exactly
as today's parallel delegations do (`run_tools` re-raises the first exception); on resume, finished children return
their reports and the rest continue from their transcripts.

**Prompts.** `split_rules` and the manager prompt describe one batch per split, with `after` for order.

### 6. Levels from the enabled models

`TreeRun.levels()` computes the strengths from enabled, tool-capable connections allowed by the privacy setting,
ignoring cooldowns and quota blocks (those change minute to minute). A level whose models are all unavailable at a given
moment is handled by the existing tier fallback in `candidates`, and goal 7 makes that visible.

### 7. Visible fallback and a clearer tree view

- After each step, `TreeRun.after_step` compares the tier of the model that answered with the node's `tier`. If they
  differ, it records `fell_back_to` on the node and emits one warning per node: "sub-2c3f is a light worker but is
  running on a strong model (Nemotron 3 Ultra): no light model was available."
- `treeview.py` shows on each node: kind, service and model, status, and markers for `fell_back_to`,
  `self_reviewed`, `not_reviewed`, and `skipped`. Children started in one batch are drawn as siblings with their
  `after` order shown.

### 8. Worker progress check

A worker that has taken 15 steps since it last wrote or edited a file gets one message: "You have run 15 steps without
changing a file. Report what you found and what is blocking you." At 25 such steps the engine ends the worker with
a report built from its last steps, so the parent can review or retry instead of waiting for the 40-step limit.
Counting lives in `TreeRun.after_step`; a file change resets it.

## Constraints

- Python 3.11, the existing tests (`tests/`, `leo-cli/tests/`), the mock provider, and pytest-asyncio. No new
  dependencies.
- Runs resume from checkpoints after approvals, crashes, and restarts; every change keeps that true.
- The free tier allows about 50 OpenRouter requests a day; tests use the mock provider, and one live check at the end
  uses as few requests as possible.

## What is left to the builder

- Exact wording of messages and `/help` lines, in the CLI's existing voice.
- How `/calls` aligns columns on narrow terminals.
- The order of the work, as long as each part ships with its tests. A sensible order: 5 (batch delegation), 6, 7,
  1 (privacy), 2, 3, 4, 8.

## Calls made in this design (not yet confirmed by the owner)

- Trust is by service, not by model maker; local models are always trusted.
- Fail closed pauses and asks to retry; it never offers an untrusted service.
- Secret stripping applies in open mode too.
- 1 to 6 tasks per batch; a failed dependency skips its dependents.
- Progress check at 15 and 25 steps without a file change.
- Web tools and MCP servers are not covered by private mode yet.
