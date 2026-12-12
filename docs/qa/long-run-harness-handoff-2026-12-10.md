# Handoff: finish the long-run test of the L.E.O.C.O.D.E harness

Written 2026-12-10. For a new session picking this task up cold.

## Goal

Find out whether L.E.O.C.O.D.E (leocode, `leo-cli/`) can handle three things:

1. **A long-running task:** a full-stack app built from an empty folder, over hundreds of model calls.
2. **Loop engineering:** retrying until the acceptance check passes.
3. **Crash recovery:** being killed partway through and resuming without starting over.

Compare the two setups (arms) on the same task:

- **tree:** a root agent hands parts of the task to child agents (`backend/tree.py`).
- **flat:** one agent does the whole task.

The question to answer: is L.E.O. usable as an "app software factory"?

## What exists already

Everything is in `.leo-bench/qa-code/`. That folder is git-ignored, so keep all test data there, never in the scratchpad.

| File | What it is |
|---|---|
| `run.py` | The harness. `task:arm[:loopN][:crashK]`. The version before these changes is saved as `run.py.bak-2026-12-10`. |
| `app_task.py` | The `app` task: "Team Tasks". FastAPI + SQLite, with auth, projects, members, tasks (filters, search, sort, paging), comments, stats, CSV export, and a web page with fixed element ids. Limits: 500 calls and 7200 s. |
| `app_check.py` | Browser check. Starts uvicorn, then Chrome registers, logs in, creates a project, adds a task, marks it done and reloads the page. Fails on any console error. |
| `app_ref/` | Reference solution. **Never show it to an agent.** It proves the checks can pass. |
| `selftest/app-ref/` | The reference app graded through the harness. It passes. |
| `long1/` | The first live run (results below). |
| `summarize.py`, `proof.py`, `regrade.py`, `others.py` | Tools that work on any results folder. See the docstring at the top of each file. |

A run of `app` passes only if all three checks pass:

1. The agent's own `tests/` pass (it must write them).
2. `hidden_test_app.py` passes: 6 hidden API tests. They use `with TestClient(app)`, so the app's startup runs, and a fresh database set through `APP_DB`.
3. `app_check.py` passes.

The two modes:

- **`:loopN`:** after a failed grade, the same conversation gets the check's output, up to N tries. The hidden test file is removed between tries so the agent can't read it. The loop stops early on a run whose status is `failed`, because that means an engine or quota error, not a wrong answer.
- **`:crashK`:** after K calls, `Sessions.close()` is called, the way closing the leocode window does. Then a fresh `Sessions.resume(conversation_id)` drives the run on. The result's `crashes` field records the wait (`resume_wait_s`).

`LEO_QA_CALL_CAP` and `LEO_QA_WALL_CAP` override the limits for any task.

## Verified so far

- The reference app passes everything.
- An empty app fails, and so does a page that forgets the login on reload. So the checks catch real failures.
- Loop mode sent the check's output back as a second try in the same conversation. That was on `fix`, when no model was reachable, so only the plumbing is proven.
- **Crash and resume work live (`long1`):** the harness crashed the run at call 42. The run resumed at the same step after 35 s, with the same run id, from its checkpoint.

## `long1` result (`app:tree:loop3:crash40`): failed, not finished

- 64 calls, 602 s, 672k tokens. The run ended with: "All your models are at their limits; the first comes back in 59 minutes."
- The root agent split the work into 3 children. Setup and the database models were accepted. The API routes child failed when the quota ran out.
- There are no routes, no web page and no `tests/`, so the grade failed at the first check.
- Warnings: "Two agents changed app/database.py", and the same for `models.py` and `auth.py`. The tree's children write the same files. **This is a real finding to investigate.**
- The full record is in `long1/app-tree-loop3-crash40.json`.

## The blocker: model quota

- leocode's connections are 4 OpenRouter free models plus 3 Gemini models marked paid (`free: False`, `tools: None`, so probably not chosen by default). The cx/gpt-5.6-sol connection used in earlier rounds is **no longer listed**.
- OpenRouter's free tier allows about 50 requests a day across all free models, and 20 a minute. It resets at 00:00 UTC (07:00 WIB). One `app` run needs hundreds of calls.
- The connections relay through the local L.E.O. server on `http://localhost:8000`. Start it with the `leo-qa` launch config if it isn't running.
- **Do not enter API keys or sign in for the user.** Ask the user to reconnect a model with enough quota (for example the ChatGPT/Codex sign-in) in L.E.O.'s settings, or to say which model to use.

To check what is usable before a run (this prints no keys):

```bash
PYTHONPATH=. .venv/bin/python -c "
from leo_cli.account import Account; import time
a=Account(); s=a.store()
for c in s.list_connections(a.user_id): print(c['model'], c['tier'], 'free' if c['free'] else 'paid', 'cooldown' if c['cooldown_until']>time.time() else 'ready')"
```

## What to do

1. Make sure a model with enough quota is connected (see the blocker above). If there isn't one, stop and ask the user.
2. Run both arms in one new results folder. Run them one at a time, and swap which arm goes first in the next round:

```bash
PYTHONPATH=. .venv/bin/python .leo-bench/qa-code/run.py .leo-bench/qa-code/long2 app:flat:loop3 app:tree:loop3:crash60
```

   Run it in the background. A run can take up to 2 hours per arm. Watch the calls through the store (see the Monitor pattern used for `long1`). Don't poll the log in a tight loop.
3. Grade and report:

```bash
python .leo-bench/qa-code/summarize.py .leo-bench/qa-code/long2
```

```bash
PYTHONPATH=. python .leo-bench/qa-code/proof.py .leo-bench/qa-code/long2 .leo-bench/qa-code/long2/proof.md
```

   Also look at the screenshots in each run's `_check/`. The checker can pass pages with visual bugs.
4. Investigate the "two agents changed the same file" warnings in tree runs, and say whether they caused failed or wasted work.
5. Clean up afterwards: agents sometimes leave uvicorn servers running in their run folder (`pgrep -fl uvicorn`).

## What done looks like

Write `docs/qa/long-run-2026-12-XX.md` with a table per arm. Columns:

- passed (and which of the 3 checks failed)
- tries used, and whether each try did better than the last
- calls, tokens, cached tokens
- wall time, model time, failed-call time
- crash and resume wait (tree arm)
- models used per agent, and model switches

Then give a plain verdict on each of the three goals (long tasks, loop, crash recovery), and on whether L.E.O. is ready to be an app software factory. Name the blockers that remain. The P0 and P1 items in `docs/qa/production-review-2026-12-10.md` still apply: SQLite `database is locked` when writes happen at the same time, one run at a time on the server, and no CI.

## Rules

- Keep all data in `.leo-bench/` (git-ignored). Don't commit anything unless the user asks.
- The uncommitted changes on branch `personal-install-extras` (`leo_cli/trust.py`, `backend/store.py`, and others) belong to other work. Don't revert them or include them in anything.
- You can't pick a model for a run: the router chooses. Compare the `models_per_agent` recorded in each result.
