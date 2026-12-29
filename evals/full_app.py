"""Paired Codex benchmark for a small, complete web application."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from features import ROOT, invoke

TASK = """Build a complete reading-list web app from this empty directory.
Use Python 3 standard library only, SQLite, and a responsive, accessible
server-rendered HTML interface. Put the app in app.py, export
create_app(db_path) returning a WSGI callable, and include a local start command
in README.md. Keep HTML and CSS in app.py so the app is self-contained.

Users can list books, add a nonblank title, set a book's read status, and delete
a book. Provide labeled HTML form controls on GET /, use POST form submissions
for changes, and redirect to / after successful form submissions. Escape user
text in the UI. Persist changes when the app is reopened. Show helpful errors.

Provide these JSON endpoints:
- GET /api/books returns 200 and a JSON array of book objects.
- POST /api/books with {"title": "..."} returns 201 and the created object.
- PATCH /api/books/<id> with {"read": true|false} returns 200 and the updated object.
- DELETE /api/books/<id> returns 204 with an empty body.
Each object uses id (integer), title (trimmed string), read (boolean).
Return 400 for malformed JSON, blank titles or nonboolean read values, and
404 for updates or deletes of unknown IDs. Verify the app and report the checks."""


def grade(workspace):
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "evals" / "grade_reading_list.py"), str(workspace)],
        cwd=workspace, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
    )
    return json.loads(result.stdout) if result.returncode == 0 else {"grader_started": False}


def run_arm(model, baseline, artifacts):
    arm = "baseline" if baseline else "leo"
    with tempfile.TemporaryDirectory(prefix="leo-reading-list-") as directory:
        workspace = Path(directory)
        subprocess.run(["git", "init", "-q", directory], check=True)
        if not baseline:
            shutil.copytree(ROOT / "skills" / "leo", workspace / ".agents" / "skills" / "leo")
        result = invoke(
            workspace, model, "Long Run", TASK, lambda _: grade(workspace), baseline=baseline
        )
        if artifacts:
            target = artifacts / arm
            target.mkdir(parents=True, exist_ok=True)
            for file in ("app.py", "README.md"):
                source = workspace / file
                if source.is_file():
                    shutil.copy2(source, target / file)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--artifacts", type=Path)
    args = parser.parse_args()
    print(json.dumps({"suite": "reading-list-app", "model": args.model, "effort": "low"}), flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(
            lambda baseline: run_arm(args.model, baseline, args.artifacts), (True, False)
        ):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
