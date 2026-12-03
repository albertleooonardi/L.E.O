"""QA: the tree of agents against the flat agent on the benchmark's tasks, on real models, graded by hidden tests.

    python benchmarks/compare/run.py OUT_DIR task:arm [task:arm ...]     (arm: flat or tree; task: build, fix, long, deck)

Each run gets its own folder and virtualenv. HOME and PATH point there, so what the agent installs or writes in ~ stays
inside. Autorun, except that risky commands are declined and logged. A run stops at CALL_CAP model calls or WALL_CAP seconds.
"""
import asyncio, json, os, subprocess, sys, time
from pathlib import Path
from benchmarks.agent_tasks import AGENT_TASKS
from leo_cli.account import Account
from leo_cli.sessions import Sessions

CALL_CAP, WALL_CAP = 90, 1500
REAL_ENV = dict(os.environ)
HERE = Path(__file__).resolve().parent

# Real-world task: the cookie slide deck the user compared against Codex. Graded by deck_check.py (7 slides, arrows,
# Next button, no console errors, no sideways scroll on a phone); its detail numbers and screenshots are for side-by-side review.
DECK = {
    "id": "deck",
    "prompt": "Create a presentation website called \"All About Cookies\" as a single self-contained index.html (inline CSS and JS, "
              "no external files or CDNs). It has exactly 7 slides: a title slide, then the history of cookies, popular types, "
              "key ingredients, how baking works, fun facts, and a closing slide. Navigation: Previous and Next buttons, the "
              "left and right arrow keys, and a slide counter like 1 / 7. Make it look polished and warm, with a detailed "
              "illustrated cookie drawn in inline SVG, and make it work on a phone.",
    "files": {}, "hidden": {},
    "check": f"HOME={REAL_ENV['HOME']} uv run -q --with playwright python {HERE / 'deck_check.py'} /workspace/index.html --out /workspace/_check",
}
TASKS = AGENT_TASKS + [DECK]


def timing(calls, seconds):
    """Where the time went: model time per agent node, retries, and the time no model call explains."""
    nodes = {}
    for c in calls:
        parts = (c["stage"] or "?").split(":")
        node = ":".join(parts[:-1]) if len(parts) > 2 and parts[-1].isdigit() else c["stage"]
        n = nodes.setdefault(node, {"calls": 0, "failed": 0, "model_s": 0.0, "models": set()})
        n["calls"] += 1
        n["failed"] += c["status"] != "completed"
        n["model_s"] += (c["elapsed_ms"] or 0) / 1000
        n["models"].add(c["model"])
    model_s = sum(n["model_s"] for n in nodes.values())
    failed_s = sum((c["elapsed_ms"] or 0) / 1000 for c in calls if c["status"] != "completed")
    return {"wall_s": round(seconds), "model_s": round(model_s), "failed_call_s": round(failed_s),
            "not_model_s": round(max(seconds - model_s, 0)),  # tools, installs, waits; negative overlap means parallel nodes
            "by_node": {k: {**v, "model_s": round(v["model_s"]), "models": sorted(v["models"])}
                        for k, v in sorted(nodes.items(), key=lambda kv: -kv[1]["model_s"])}}


def prepare(folder, task):
    folder.mkdir(parents=True)
    for name, content in task["files"].items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content)
    subprocess.run(["uv", "venv", "--seed", "-q", ".venv"], cwd=folder, check=True, env=REAL_ENV)
    subprocess.run(["uv", "pip", "install", "-q", "--python", ".venv/bin/python", "pytest", "httpx", "fastapi", "uvicorn"], cwd=folder, check=True, env=REAL_ENV)
    subprocess.run(["git", "init", "-q"], cwd=folder, check=True, env=REAL_ENV)
    os.environ.update(HOME=str(folder), VIRTUAL_ENV=str(folder / ".venv"), PATH=f"{folder / '.venv/bin'}:{REAL_ENV['PATH']}")


def grade(folder, task):
    os.environ.update(REAL_ENV)
    changed = []
    for name in task.get("unchanged", []):
        if (folder / name).read_text() != task["files"][name]:
            changed.append(name)
    for name, content in task["hidden"].items():
        (folder / name).write_text(content.replace("/workspace", str(folder)))
    check = task["check"].replace("/workspace", str(folder))
    env = {**REAL_ENV, "HOME": str(folder), "VIRTUAL_ENV": str(folder / ".venv"), "PATH": f"{folder / '.venv/bin'}:{REAL_ENV['PATH']}"}
    done = subprocess.run(["bash", "-c", check], capture_output=True, text=True, env=env, timeout=300)
    return {"passed": done.returncode == 0 and not changed, "exit": done.returncode, "tests_changed": changed, "tail": (done.stdout + done.stderr)[-1500:]}


async def one(out, task_id, arm, account):
    task = next(t for t in TASKS if t["id"] == task_id)
    folder = out / f"{task_id}-{arm}"
    prepare(folder, task)
    sessions = Sessions(account, str(folder), autorun=True)
    session = await sessions.open()
    session.workspace.tree = arm == "tree"
    declined, started, stopped = [], time.time(), None
    await sessions.send(session, task["prompt"])

    async def watchdog():
        nonlocal stopped
        while True:
            await asyncio.sleep(5)
            if len(sessions.store.call_rows(session.run_id)) >= CALL_CAP:
                stopped = "call cap"
            elif time.time() - started > WALL_CAP:
                stopped = "wall cap"
            if stopped:
                sessions.stop(session)
                return

    dog = asyncio.create_task(watchdog())
    while True:
        await asyncio.gather(session.task, return_exceptions=True)
        approval = session.approval
        if not approval:
            break
        declined.append(approval)
        sessions.answer(session, "deny")
    dog.cancel()
    run = session.run
    seconds = time.time() - started
    await asyncio.sleep(0.5)
    store = sessions.store
    events = [(e["kind"], e["data"]) for e in store.get_events(session.run_id, 0)]
    calls = [{k: c[k] for k in ("stage", "model", "provider", "status", "input_tokens", "output_tokens", "elapsed_ms")} for c in store.call_rows(session.run_id)]
    tiers = {c["model"]: c["tier"] for c in store.list_connections(account.user_id)}
    await sessions.close()
    graded = grade(folder, task)
    agent = (run["state"] or {}).get("agent") or {}
    nodes = (agent.get("tree") or {}).get("nodes") or {}
    result = {"task": task_id, "arm": arm, "status": run["status"], "error": run.get("error"), "stopped_by": stopped, "seconds": round(seconds), "graded": graded,
              "calls": calls, "tiers": {c["model"]: tiers.get(c["model"]) for c in calls}, "levels": (agent.get("tree") or {}).get("levels"), "solo": (agent.get("tree") or {}).get("solo"),
              "nodes": {k: {f: n.get(f) for f in ("parent", "kind", "level", "tier", "task", "model", "status", "attempt", "files", "commands", "reviews", "nudges")} for k, n in nodes.items()},
              "timing": timing(calls, seconds), "steps": agent.get("steps"), "output": run.get("output"), "declined": declined,
              "commands": [t["summary"] for kind, d in events if kind == "agent_step" for t in d.get("tools", []) if t["name"] == "bash"],
              "warnings": [d.get("message") for kind, d in events if kind == "warning"], "event_kinds": len(events),
              "switches": sum(1 for kind, d in events if kind == "warning" and ("moved from" in (d.get("message") or "") or "moves to a new model" in (d.get("message") or ""))),
              "models_per_agent": per_agent([d for kind, d in events if kind == "model"]),
              "cached_tokens": ((run["state"] or {}).get("cached_tokens"))}
    (out / f"{task_id}-{arm}.json").write_text(json.dumps(result, indent=1, default=str))
    summary = {k: result[k] for k in ("task", "arm", "status", "stopped_by", "seconds", "error")}
    used = sum((c["input_tokens"] or 0) + (c["output_tokens"] or 0) for c in calls if c["status"] == "completed")
    print(json.dumps({**summary, "passed": graded["passed"], "calls": len(calls), "tokens": used, "nodes": len(nodes), "switches": result["switches"],
                      "cached_tokens": result["cached_tokens"], "models_per_agent": result["models_per_agent"],
                      "model_s": result["timing"]["model_s"], "not_model_s": result["timing"]["not_model_s"], "failed_call_s": result["timing"]["failed_call_s"]}), flush=True)


def per_agent(model_events):
    """Agent name -> the distinct models its steps used, in order (stages look like agent:<name>:<step>)."""
    seen = {}
    for d in model_events:
        parts = (d.get("stage") or "").split(":")
        if len(parts) == 3 and parts[0] == "agent" and parts[1] != "compact":
            models = seen.setdefault(parts[1], [])
            if not models or models[-1] != d.get("model"):
                models.append(d.get("model"))
    return seen


async def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    account = Account()
    account.store()
    for item in sys.argv[2:]:
        task_id, arm = item.split(":")
        try:
            await one(out, task_id, arm, account)
        except Exception as exc:
            os.environ.update(REAL_ENV)
            print(json.dumps({"task": task_id, "arm": arm, "harness_error": repr(exc)}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
