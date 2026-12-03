"""One row per (task, agent) from a results folder: passed, seconds, tokens, cached tokens, calls/turns, model, failure note.

    python benchmarks/compare/summarize.py benchmarks/compare/cmp1 > cmp1/summary.json
"""
import json, sys
from pathlib import Path

ORDER = ["tree", "flat", "codex", "hermes"]
TASKS = ["fix", "build", "long", "deck"]


def row(r):
    graded = r.get("graded") or {}
    if isinstance(r.get("calls"), list):  # leocode: tokens from its own call ledger
        calls = r["calls"]
        tokens = sum((c.get("input_tokens") or 0) + (c.get("output_tokens") or 0) for c in calls)
        models = sorted({c.get("model") for c in calls if c.get("status") == "completed"})
        return dict(task=r["task"], agent=r["arm"], passed=bool(graded.get("passed")), seconds=r.get("seconds"),
                    tokens=tokens, cached=r.get("cached_tokens"), calls=len(calls), model=", ".join(models) or None,
                    note=r.get("error") or r.get("stopped_by"), switches=r.get("switches"),
                    nodes=len(r.get("nodes") or {}), models_per_agent=r.get("models_per_agent"))
    tokens = None if r.get("input_tokens") is None else r["input_tokens"] + (r.get("output_tokens") or 0)
    return dict(task=r["task"], agent=r["arm"], passed=bool(graded.get("passed")), seconds=r.get("seconds"), tokens=tokens,
                cached=r.get("cached_tokens"), calls=r.get("turns"), model=r.get("model"),
                note=r.get("note") or r.get("stopped_by") or (None if r.get("exit") in (0, None) else f"exit {r.get('exit')}"))


def main(folder):
    rows = [row(json.loads(p.read_text())) for p in sorted(Path(folder).glob("*-*.json"))]
    rows = [x for x in rows if x["agent"] in ORDER]
    rows.sort(key=lambda x: (TASKS.index(x["task"]), ORDER.index(x["agent"])))
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])


def markdown(folder):
    """The README table: one row per task, one column per agent."""
    rows = json.loads(Path(folder, "summary.json").read_text()) if Path(folder, "summary.json").exists() else None
    names = {"tree": "leocode · tree", "flat": "leocode · flat", "codex": "Codex CLI", "hermes": "Hermes Agent"}
    out = ["| Task | " + " | ".join(names[a] for a in ORDER) + " |", "| --- |" + " --- |" * len(ORDER)]
    for t in TASKS:
        cells = []
        for a in ORDER:
            r = next((x for x in rows if x["task"] == t and x["agent"] == a), None)
            if r is None:
                cells.append("no result yet")
                continue
            tok = f"{(r['tokens'] or 0) / 1000:,.0f}k" if r["tokens"] is not None else "tokens not reported"
            cached = f" ({r['cached'] / 1000:,.0f}k cached)" if r.get("cached") else ""
            cells.append(f"{'**passed**' if r['passed'] else 'failed'} · {r['seconds']} s · {tok}{cached}")
        out.append(f"| `{t}` | " + " | ".join(cells) + " |")
    return "\n".join(out)
