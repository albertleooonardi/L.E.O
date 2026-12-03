"""Input → process → output report for every run in a results folder, as Markdown.

    PYTHONPATH=<repo> python benchmarks/compare/proof.py cmp1 OUT.md

Input: the prompt and the files the agent started with. Process: what it did, step by step, from its own record
(leocode: each agent node, its model, its commands with exit codes; Codex: each command and file change from its JSON
events; Hermes: its console log). Output: its final message, the files it left, the code diff for small tasks, and the
hidden-test result.
"""
import difflib, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as leo  # noqa: E402
from summarize import ORDER, TASKS, row  # noqa: E402

NAMES = {"tree": "leocode · tree", "flat": "leocode · flat", "codex": "Codex CLI", "hermes": "Hermes Agent"}
SKIP = {".venv", ".git", "__pycache__", "_check", ".pytest_cache", "node_modules", ".codex", ".hermes", ".leo", ".config", ".cache", ".local", "Library", "todo.db"}
FENCE = "```"


def clip(text, n=400):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n] + " …"


def one_line(text, n=140):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + " …"


def files_left(folder, task):
    out = []
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder)
        if p.is_dir() or set(rel.parts) & SKIP or rel.name.startswith("hidden_test") or rel.name.endswith((".pyc", ".db")):
            continue
        status = "changed" if rel.as_posix() in task["files"] and p.read_text(errors="replace") != task["files"][rel.as_posix()] \
            else ("unchanged" if rel.as_posix() in task["files"] else "new")
        if status != "unchanged":
            lines = len(p.read_text(errors="replace").splitlines())
            out.append((rel.as_posix(), status, lines))
    return out


def diff(folder, task, name):
    old = task["files"][name].splitlines(keepends=True)
    new = (folder / name).read_text().splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}"))


def leocode_process(r):
    lines = []
    for name, node in (r.get("nodes") or {}).items():
        parent = f", child of `{node['parent']}`" if node.get("parent") else ""
        lines.append(f"- **`{name}`** — {node['kind']} at level {node['level']} ({node['tier']}){parent}, model "
                     f"`{node.get('model')}`, {r['steps'].get(name, '?')} steps, status **{node['status']}**, attempt {node['attempt']}")
        if node.get("parent"):
            lines.append(f"  - task given: {one_line(node['task'], 220)}")
        for c in node.get("commands") or []:
            last = (c.get("tail") or [""])[-1]
            lines.append(f"  - `$ {one_line(c['command'], 110)}` → {c.get('exit')}" + (f" · {one_line(last, 90)}" if last else ""))
        if node.get("files"):
            lines.append(f"  - files written: {', '.join('`' + f + '`' for f in node['files'])}")
        for rv in node.get("reviews") or []:
            lines.append(f"  - review: {one_line(json.dumps(rv) if not isinstance(rv, str) else rv, 200)}")
    if not lines:
        lines.append("- No agent steps were recorded.")
    t = r.get("timing") or {}
    lines.append(f"- Model calls: {len(r.get('calls') or [])} ({sum(1 for c in r.get('calls') or [] if c.get('status') != 'completed')} failed); "
                 f"time in model calls {t.get('model_s', '?')} s of {t.get('wall_s', r.get('seconds'))} s; model switches: {r.get('switches', 0)}")
    for w in r.get("warnings") or []:
        lines.append(f"- warning: {one_line(w if isinstance(w, str) else json.dumps(w), 200)}")
    return lines


def codex_process(log):
    lines = []
    for l in log.splitlines():
        if not l.startswith("{"):
            continue
        e = json.loads(l)
        item = e.get("item") or {}
        if e.get("type") != "item.completed":
            continue
        if item.get("type") == "command_execution":
            out = (item.get("aggregated_output") or "").strip().splitlines()
            lines.append(f"- `$ {one_line(item['command'].removeprefix('/bin/zsh -lc '), 110)}` → exit {item.get('exit_code')}"
                         + (f" · {one_line(out[-1], 90)}" if out else ""))
        elif item.get("type") == "file_change":
            lines.append("- edit: " + ", ".join(f"{c['kind']} `{Path(c['path']).name}`" for c in item.get("changes") or []))
        elif item.get("type") == "agent_message":
            lines.append(f"- says: {one_line(item.get('text'), 160)}")
    return lines or ["- No events were recorded."]


def codex_answer(log):
    answer = None
    for l in log.splitlines():
        if l.startswith("{"):
            item = json.loads(l).get("item") or {}
            if item.get("type") == "agent_message":
                answer = item.get("text")
    return answer


def section(out, folder, task, agent):
    result = out / f"{task['id']}-{agent}.json"
    if not result.exists():
        return [f"#### {NAMES[agent]}", "", "Not run.", ""]
    r = json.loads(result.read_text())
    s = row(r)
    log = (out / f"{task['id']}-{agent}.log").read_text(errors="replace") if (out / f"{task['id']}-{agent}.log").exists() else ""
    verdict = "**passed**" if s["passed"] else "**failed**"
    tok = f"{s['tokens']:,} tokens" if s["tokens"] is not None else "tokens not reported"
    md = [f"#### {NAMES[agent]} — {verdict} · {s['seconds']} s · {tok}" + (f" ({s['cached']:,} cached)" if s.get("cached") else ""),
          "", f"Model: `{s['model']}`." + (f" Stopped: {one_line(s['note'], 200)}" if s.get("note") else ""), "", "**Process**", ""]
    if agent in ("tree", "flat"):
        md += leocode_process(r)
        answer = r.get("output")
    elif agent == "codex":
        md += codex_process(log)
        answer = codex_answer(log)
    else:
        tail = [l for l in log.splitlines() if l.strip()][-25:]
        md += ["Hermes prints no structured events; the last lines of its console:", "", FENCE + "text", *tail, FENCE]
        answer = None
    md += ["", "**Output**", ""]
    if answer:
        md += ["<details><summary>Final message</summary>", "", clip(answer, 1500), "", "</details>", ""]
    left = files_left(folder, task)
    md.append("Files it left: " + (", ".join(f"`{n}` ({st}, {ln} lines)" for n, st, ln in left) or "none") + ".")
    if task["id"] == "fix" and (folder / "textstats/core.py").exists():
        md += ["", "<details><summary>Its change to textstats/core.py</summary>", "", FENCE + "diff",
               diff(folder, task, "textstats/core.py").rstrip(), FENCE, "", "</details>"]
    g = r.get("graded") or {}
    if task["id"] == "deck" and (folder / "_check" / "slide-1.png").exists():
        md += ["", f"Checker screenshots: `{(folder / '_check').relative_to(out.parent)}`"]
    before = r.get("graded_before")
    if before and before.get("passed") != g.get("passed"):
        md += ["", f"Regraded: the first checker said **{'passed' if before.get('passed') else 'failed'}**; the current checks say "
                   f"**{'passed' if g.get('passed') else 'failed'}**."]
    md += ["", f"Hidden tests: exit {g.get('exit')}" + (f", tests changed: {g['tests_changed']}" if g.get("tests_changed") else "") + ".",
           "", "<details><summary>Grader output (last lines)</summary>", "", FENCE + "text",
           "\n".join([l for l in (g.get("tail") or "").splitlines() if any(w in l for w in ("passed", "failed", "Error", "error", '"checks"', "assert"))][-8:] or (g.get("tail") or "").strip().splitlines()[-4:]), FENCE, "", "</details>", ""]
    return md


def main(out, dest):
    out = Path(out).resolve()
    md = []
    for task in sorted((t for t in leo.TASKS if t["id"] in TASKS), key=lambda t: TASKS.index(t["id"])):
        md += [f"### `{task['id']}`", "", "**Input** — the same prompt for every agent:", "", "> " + task["prompt"], ""]
        md.append("Starting files: " + (", ".join(f"`{n}`" for n in task["files"]) or "none (empty folder)") + ".")
        hidden = ", ".join(f"`{n}`" for n in task["hidden"]) or "the deck checker (7 slides, arrows, Next button, no console errors, no sideways scroll on a phone)"
        md += [f"Graded after the run by: {hidden}, which the agent never sees.", ""]
        for agent in ORDER:
            md += section(out, out / f"{task['id']}-{agent}", task, agent)
    text = "\n".join(md) + "\n"
    for private in (str(out), str(out.parent.parent.parent), str(Path.home())):  # No home-folder paths in a public report.
        text = text.replace(private, "…")
    Path(dest).write_text(text)


if __name__ == "__main__":
    main(*sys.argv[1:3])
