"""Grade existing runs again with the current checker, keeping the old grade beside it.

    PYTHONPATH=<repo> python benchmarks/compare/regrade.py cmp1 deck-tree deck-flat deck-codex
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as leo  # noqa: E402

out = Path(sys.argv[1]).resolve()
for name in sys.argv[2:]:
    task_id = name.split("-")[0]
    task = next(t for t in leo.TASKS if t["id"] == task_id)
    path = out / f"{name}.json"
    r = json.loads(path.read_text())
    r.setdefault("graded_before", r["graded"])
    r["graded"] = leo.grade(out / name, task)
    path.write_text(json.dumps(r, indent=1, default=str))
    print(name, "before:", r["graded_before"]["passed"], "now:", r["graded"]["passed"])
