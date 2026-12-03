"""The same QA tasks as run.py, run by other coding agents: same folder setup, same prompt, same hidden-test grading.

    PYTHONPATH=<repo> .venv/bin/python benchmarks/compare/others.py OUT_DIR task:agent [task:agent ...]
    (agent: codex, opencode, claude, hermes)

Each agent runs headless in the prepared folder with the real HOME (for its own sign-in) and the folder's .venv first on
PATH, like leocode. Token counts come from each agent's own JSON output where it gives them.
"""
import json, os, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as leo  # noqa: E402  (prepare, grade, TASKS, REAL_ENV, WALL_CAP)

CODEX_MODEL = "gpt-5.6-sol"  # The model leocode's account routes to: the same-model comparison.
OPENCODE_MODEL = "opencode/deepseek-v4.1-flash-free"
HERMES_MODEL = "stepfun/step-3.7-flash:free"  # The only free Nous Portal model with tool support (2026-12-03).


def command(agent, prompt, folder):
    if agent == "codex":
        return ["codex", "exec", "-m", CODEX_MODEL, "--approve-for-me", "--skip-git-repo-check", "--json", "-C", str(folder), prompt]
    if agent == "opencode":
        return ["opencode", "run", "--auto", "-m", OPENCODE_MODEL, "--format", "json", prompt]
    if agent == "claude":
        return ["claude", "-p", prompt, "--output-format", "json", "--permission-mode", "acceptEdits",
                "--allowedTools", "Bash", "Edit", "Write", "Read", "Glob", "Grep", "WebSearch", "WebFetch"]
    if agent == "hermes":
        return ["hermes", "chat", "-q", prompt, "-m", HERMES_MODEL, "--oneshot", "--yolo"]
    raise SystemExit(f"unknown agent {agent}")


def usage(agent, out):
    """Model, tokens and cost from the agent's own output, as far as it reports them."""
    found = {"model": None, "input_tokens": None, "cached_tokens": None, "output_tokens": None, "cost_usd": None, "turns": None}
    lines = [l for l in out.splitlines() if l.startswith("{")]
    if agent == "codex":
        found.update(model=CODEX_MODEL, input_tokens=0, cached_tokens=0, output_tokens=0, turns=0)
        for l in lines:
            e = json.loads(l)
            if e.get("type") == "turn.completed":
                u = e["usage"]
                found["input_tokens"] += u.get("input_tokens", 0)
                found["cached_tokens"] += u.get("cached_input_tokens", 0)
                found["output_tokens"] += u.get("output_tokens", 0) + u.get("reasoning_output_tokens", 0)
                found["turns"] += 1
    elif agent == "opencode":
        found.update(model=OPENCODE_MODEL, input_tokens=0, cached_tokens=0, output_tokens=0, turns=0, cost_usd=0)
        for l in lines:
            part = (json.loads(l).get("part") or {})
            if part.get("type") == "step-finish":
                t = part.get("tokens") or {}
                cache = t.get("cache") or {}
                found["input_tokens"] += t.get("input", 0) + cache.get("read", 0) + cache.get("write", 0)
                found["cached_tokens"] += cache.get("read", 0)
                found["output_tokens"] += t.get("output", 0) + t.get("reasoning", 0)
                found["cost_usd"] += part.get("cost") or 0
                found["turns"] += 1
    elif agent == "hermes":
        found.update(model=HERMES_MODEL, cost_usd=0)
    elif agent == "claude" and lines:
        d = json.loads(lines[-1])
        u = d.get("usage") or {}
        found.update(model=",".join((d.get("modelUsage") or {}).keys()) or None, cost_usd=d.get("total_cost_usd"), turns=d.get("num_turns"),
                     input_tokens=u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                     cached_tokens=u.get("cache_read_input_tokens"), output_tokens=u.get("output_tokens"))
    return found


def one(out, task_id, agent):
    task = next(t for t in leo.TASKS if t["id"] == task_id)
    folder = out / f"{task_id}-{agent}"
    leo.prepare(folder, task)
    os.environ.update(leo.REAL_ENV)  # prepare() points HOME at the folder for leocode; these agents need their own sign-in.
    # PWD and TERMINAL_CWD too: OpenCode took PWD (the launching shell's folder) as its project and edited files there.
    env = {**leo.REAL_ENV, "VIRTUAL_ENV": str(folder / ".venv"), "PATH": f"{folder / '.venv/bin'}:{leo.REAL_ENV['PATH']}",
           "PWD": str(folder), "TERMINAL_CWD": str(folder)}
    started, stopped = time.time(), None
    try:
        done = subprocess.run(command(agent, task["prompt"], folder), cwd=folder, env=env, capture_output=True, text=True,
                              timeout=leo.WALL_CAP, stdin=subprocess.DEVNULL)
        output, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as exc:
        output, code, stopped = ((exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")), None, "wall"
    seconds = time.time() - started
    (out / f"{task_id}-{agent}.log").write_text(output)
    graded = leo.grade(folder, task)
    result = {"task": task_id, "arm": agent, "exit": code, "stopped_by": stopped, "seconds": round(seconds), "graded": graded, **usage(agent, output)}
    (out / f"{task_id}-{agent}.json").write_text(json.dumps(result, indent=1, default=str))
    print(json.dumps({k: result[k] for k in ("task", "arm", "exit", "stopped_by", "seconds", "model", "input_tokens", "cached_tokens",
                                              "output_tokens", "cost_usd", "turns")} | {"passed": graded["passed"]}), flush=True)


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for item in sys.argv[2:]:
        task_id, agent = item.split(":")
        try:
            one(out, task_id, agent)
        except Exception as exc:
            os.environ.update(leo.REAL_ENV)
            print(json.dumps({"task": task_id, "arm": agent, "harness_error": repr(exc)}), flush=True)
