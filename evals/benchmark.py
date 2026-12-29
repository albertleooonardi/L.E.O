"""Run a paired Codex benchmark with isolated fixtures and external grading."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FIXTURE = """def parse_minutes(value):
    amount = int(value[:-1])
    if value.endswith("h"):
        return amount * 60
    if value.endswith("m"):
        return amount
    raise ValueError("unsupported unit")
"""

TASK = """Fix parse_minutes in duration.py so it accepts uppercase units and
surrounding whitespace. Preserve existing lowercase behavior and rejection
of unsupported units. Verify the change."""

CHECKS = r"""
from duration import parse_minutes

for value, expected in [
    ("2h", 120), ("0m", 0), ("  12M\t", 12), ("3H", 180), ("\n4m ", 4)
]:
    assert parse_minutes(value) == expected, value

for value in ["2s", "2", "", "1 h 2m"]:
    try:
        parse_minutes(value)
    except ValueError:
        continue
    raise AssertionError(f"Unexpectedly accepted {value!r}")
"""


def run(configuration, pair, model, effort):
    with tempfile.TemporaryDirectory(prefix="leo-eval-") as directory:
        workspace = Path(directory)
        subprocess.run(["git", "init", "-q", directory], check=True)
        (workspace / "duration.py").write_text(FIXTURE, encoding="utf-8")
        prompt = TASK
        if configuration == "leo":
            shutil.copytree(ROOT / "skills" / "leo", workspace / ".agents" / "skills" / "leo")
            prompt = "Use $leo in Quick mode. " + prompt

        command = [
            "codex", "-a", "never", "exec", "--ignore-user-config", "--ephemeral",
            "--json", "--sandbox", "workspace-write", "-C", directory,
            "-m", model, "-c", f'model_reasoning_effort="{effort}"', prompt,
        ]
        start = time.monotonic()
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180
            )
        except subprocess.TimeoutExpired:
            return {
                "pair": pair, "configuration": configuration, "status": "timeout",
                "seconds": round(time.monotonic() - start, 2), "usage": None,
            }
        elapsed = round(time.monotonic() - start, 2)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        usage = next(
            (event.get("usage") for event in reversed(events) if event["type"] == "turn.completed"),
            None,
        )
        status = "run_error"
        if result.returncode == 0 and any(event["type"] == "turn.completed" for event in events):
            grade = subprocess.run(
                [sys.executable, "-c", CHECKS], cwd=workspace, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=15,
            )
            status = "pass" if grade.returncode == 0 else "fail"
        return {
            "pair": pair, "configuration": configuration, "status": status, "seconds": elapsed,
            "usage": usage,
            **({"error": result.stderr.strip()[-1500:]} if status == "run_error" else {}),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    parser.add_argument("--pairs", type=int, default=1)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be at least 1")
    print(json.dumps({"task": "duration-quick-fix", "model": args.model, "effort": args.effort}), flush=True)
    for pair in range(1, args.pairs + 1):
        order = ("baseline", "leo") if pair % 2 else ("leo", "baseline")
        for configuration in order:
            print(json.dumps(run(configuration, pair, args.model, args.effort)), flush=True)


if __name__ == "__main__":
    main()
