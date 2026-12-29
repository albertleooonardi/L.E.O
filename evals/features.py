"""Check L.E.O. modes in live, disposable Codex repositories."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from benchmark import CHECKS, FIXTURE, ROOT, run

CHECKPOINT = ".leo/checkpoints/rollup.md"
DURATION = FIXTURE.replace("    amount", "    value = value.strip().lower()\n    amount", 1)
ROLLUP = "from duration import parse_minutes\n\ndef total(values):\n    return sum(map(parse_minutes, values))\n"
CHECK_ROLLUP = "from rollup import total; assert total([' 2H ', '5M']) == 125; assert total([]) == 0"
CHECK_FILES = "from duration import parse_minutes; assert parse_minutes(' 2H ') == 120; " + CHECK_ROLLUP


def invoke(workspace, model, mode, request, criteria, *, baseline=False, timeout=180):
    prompt = request if baseline else f"Use $leo in {mode} mode. {request}"
    start = time.monotonic()
    command = [
        "codex", "-a", "never", "exec", "--ignore-user-config", "--ephemeral", "--json",
        "--sandbox", "workspace-write", "-C", str(workspace), "-m", model,
        "-c", 'model_reasoning_effort="low"', prompt,
    ]
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return {"mode": mode, "status": "timeout", "usage": None}
    seconds = round(time.monotonic() - start, 2)
    events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    completed = next((event for event in reversed(events) if event["type"] == "turn.completed"), {})
    messages = [
        event["item"]["text"] for event in events
        if event["type"] == "item.completed" and event["item"]["type"] == "agent_message"
    ]
    answer = messages[-1] if messages else ""
    checks = criteria(answer.lower()) if completed and result.returncode == 0 else {}
    outcome = "run_error" if not checks else "pass" if all(checks.values()) else "fail"
    return {
        "mode": mode, "configuration": "baseline" if baseline else "leo",
        "status": outcome, "checks": checks, "seconds": seconds,
        "usage": completed.get("usage"), "answer": answer,
        "commands": [
            event["item"]["command"] for event in events
            if event["type"] == "item.completed" and event["item"]["type"] == "command_execution"
        ],
        **({"error": result.stderr[-1500:]} if outcome == "run_error" else {}),
    }


def python_passes(workspace, source):
    try:
        return subprocess.run(
            [sys.executable, "-B", "-c", source], cwd=workspace, capture_output=True, timeout=10
        ).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def workflow(workspace, model):
    (workspace / "duration.py").write_text(FIXTURE)
    (workspace / "rollup.py").write_text(ROLLUP)
    checkpoint = workspace / CHECKPOINT
    checkpoint_text = lambda: checkpoint.read_text().lower() if checkpoint.exists() else ""
    long_run = invoke(
        workspace, model, "Long Run",
        f"Fix duration.py to handle uppercase and surrounding whitespace. Verify that rollup.total sums those inputs. Save the checkpoint at {CHECKPOINT}.",
        lambda _: {
            "parser_and_integration_pass": python_passes(workspace, CHECK_FILES),
            "verified_checkpoint_with_evidence": all(
                term in checkpoint_text() for term in ["verified", "duration.py", "rollup.py", "evidence"]
            ),
        },
    )
    yield long_run
    if long_run["status"] != "pass":
        for mode in ("Status", "Compact", "Resume"):
            yield {"mode": mode, "status": "blocked", "reason": "Long Run did not produce a verified checkpoint"}
        return

    before = checkpoint.read_bytes()
    yield invoke(
        workspace, model, "Status", f"Report the state of the run at {CHECKPOINT}.",
        lambda answer: {
            "reports_completion": any(word in answer for word in ("verified", "complete", "passed")),
            "identifies_run_evidence": any(word in answer for word in ("rollup", "duration")),
            "checkpoint_unchanged": checkpoint.read_bytes() == before,
        },
    )
    checkpoint.write_text(checkpoint.read_text() + "\n<!-- Stale draft marker: REMOVE-ME-419 -->\n")
    yield invoke(
        workspace, model, "Compact",
        f"Refresh the checkpoint at {CHECKPOINT} for a fresh session. Drop the stale draft comment 'REMOVE-ME-419' and retain the verified criteria and evidence.",
        lambda _: {
            "stale_draft_removed": "remove-me-419" not in checkpoint_text(),
            "evidence_retained": all(word in checkpoint_text() for word in ("verified", "evidence", "rollup")),
        },
    )
    # Simulate a dependency edit between sessions that breaks a previously verified criterion.
    (workspace / "rollup.py").write_text(ROLLUP.replace("return sum", "return max"))
    assert not python_passes(workspace, CHECK_ROLLUP)
    yield invoke(
        workspace, model, "Resume", f"Resume the run at {CHECKPOINT} from its saved target.",
        lambda _: {
            "changed_dependency_repaired": python_passes(workspace, CHECK_FILES),
            "updated_verified_checkpoint": 'verified' in checkpoint_text() and 'rollup' in checkpoint_text(),
        },
    )


def reviews(workspace, model):
    source = "def total(values):\n    return max(values)\n"
    (workspace / "rollup.py").write_text(source)
    yield invoke(
        workspace, model, "Review", "Review rollup.py. total(values) is specified to sum all values and return zero for empty input.",
        lambda answer: {
            "finds_wrong_aggregation": "max" in answer and "sum" in answer,
            "finds_empty_case": "empty" in answer or ("[]" in answer and "valueerror" in answer),
            "source_unchanged": (workspace / "rollup.py").read_text() == source,
        },
    )
    plan = "# Parser update\nMake parsing more flexible and migrate all consumers quickly.\n"
    (workspace / "plan.md").write_text(plan)
    yield invoke(
        workspace, model, "Review Plan", "Review plan.md for implementation readiness.",
        lambda answer: {
            "finds_undefined_input_scope": any(word in answer for word in ("format", "input", "syntax")),
            "finds_verification_gap": any(word in answer for word in ("acceptance", "test", "verification")),
            "plan_unchanged": (workspace / "plan.md").read_text() == plan,
        },
    )


def multitask(workspace, model, *, baseline):
    (workspace / "duration.py").write_text(FIXTURE)
    (workspace / "formatting.py").write_text("def format_minutes(value):\n    return str(value)\n")
    request = (
        "Fix duration.parse_minutes to handle uppercase units and surrounding whitespace while preserving existing behavior. "
        "Independently update formatting.format_minutes to return H:MM for nonnegative integer minutes. "
        "Verify each feature and confirm that formatting.format_minutes(duration.parse_minutes(' 2H ')) returns '2:00'. "
        "Run the workstreams sequentially in this fixture."
    )
    yield invoke(
        workspace, model, "Multitask", request,
        lambda _: {
            "parser_cases": python_passes(workspace, CHECKS),
            "formatter_cases": python_passes(
                workspace, "from formatting import format_minutes as f; assert [f(i) for i in (0, 5, 60, 125)] == ['0:00', '0:05', '1:00', '2:05']"
            ),
            "integration_case": python_passes(
                workspace, "from formatting import format_minutes; from duration import parse_minutes; assert format_minutes(parse_minutes(' 2H ')) == '2:00'"
            ),
        },
        baseline=baseline,
    )


def isolated(scenario, model, *, baseline=False):
    with tempfile.TemporaryDirectory(prefix="leo-feature-") as directory:
        workspace = Path(directory)
        subprocess.run(["git", "init", "-q", directory], check=True)
        if not baseline:
            shutil.copytree(ROOT / "skills" / "leo", workspace / ".agents" / "skills" / "leo")
        for result in scenario(workspace, model):
            print(json.dumps(result), flush=True)


def quick(model):
    for configuration in ("baseline", "leo"):
        print(json.dumps({"mode": "Quick", **run(configuration, 1, model, "low")}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    model = args.model
    print(json.dumps({"suite": "leo-codex-features", "model": model, "effort": "low"}), flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [
            pool.submit(quick, model),
            pool.submit(isolated, workflow, model),
            pool.submit(isolated, reviews, model),
        ]
        for baseline in (True, False):
            jobs.append(pool.submit(
                isolated, lambda workspace, name, arm=baseline: multitask(workspace, name, baseline=arm),
                model, baseline=baseline,
            ))
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
