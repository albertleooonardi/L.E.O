# Comparing leocode with other coding agents

The harness behind [the agents comparison](../../docs/qa/agents-comparison-2026-12-03.md). Every agent gets the same
plain prompt in its own fresh folder (with its own virtualenv), and hidden tests it never sees grade the result.

| Script | What it does |
| --- | --- |
| `run.py` | Runs leocode (`tree` or `flat`) on a task with your signed-in L.E.O. account. |
| `others.py` | Runs another agent headless on the same task: `codex`, `hermes`, `opencode`, or `claude`. |
| `deck_check.py` | Grades the `deck` task in Chrome: 7 slides, arrow keys, Next button, no errors, no sideways scroll on a phone, large text painted on every slide. Saves a screenshot of each slide. |
| `regrade.py` | Grades finished runs again with the current checks, keeping the old grade beside it. |
| `summarize.py` | One row per run: passed, seconds, tokens, cached tokens, model. |
| `proof.py` | The input → process → output report for every run, as Markdown. |
| `make_chart.py`, `make_deck_grid.py` | The results chart and the side-by-side deck screenshots. |

Tasks: `fix`, `build`, and `long` come from [`benchmarks/agent_tasks.py`](../agent_tasks.py); `deck` is defined in `run.py`.

```bash
# leocode must be signed in (leocode login) to a running L.E.O. server.
OUT=/tmp/compare
PYTHONPATH=. .venv/bin/python benchmarks/compare/run.py "$OUT" fix:tree fix:flat
PYTHONPATH=. .venv/bin/python benchmarks/compare/others.py "$OUT" fix:codex fix:hermes
python3 benchmarks/compare/summarize.py "$OUT" > "$OUT/summary.json"
PYTHONPATH=. .venv/bin/python benchmarks/compare/proof.py "$OUT" "$OUT/proof.md"
python3 benchmarks/compare/make_chart.py "$OUT/summary.json" "$OUT/chart.png"
```

Each agent uses its own sign-in. The other agents run with the real home folder, and `PWD` is set to the run folder:
OpenCode otherwise takes the launching shell's folder as its project and edits files there. A run stops after
90 model calls (leocode) or 1,500 seconds. The deck checker and the image scripts use the installed Google Chrome.
