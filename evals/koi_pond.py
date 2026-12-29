"""Run the user-supplied single-file koi pond brief in matched Codex sessions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from features import ROOT, invoke


def run_arm(model, baseline, artifacts):
    with tempfile.TemporaryDirectory(prefix="leo-koi-") as path:
        workspace = Path(path)
        subprocess.run(["git", "init", "-q", path], check=True)
        if not baseline:
            shutil.copytree(ROOT / "skills" / "leo", workspace / ".agents" / "skills" / "leo")
        brief = (ROOT / "evals" / "fixtures" / "koi-pond.md").read_text()

        def check(_):
            page = workspace / "index.html"
            return {"index_html_delivered": page.is_file() and page.stat().st_size > 0}

        result = invoke(workspace, model, "Long Run", brief, check, baseline=baseline, timeout=600)
        name = "baseline" if baseline else "leo"
        target = artifacts / name
        target.mkdir(parents=True, exist_ok=True)
        page = workspace / "index.html"
        if page.is_file():
            shutil.copy2(page, target / "index.html")
        extras = sorted(
            p.name for p in workspace.iterdir()
            if p.name not in {"index.html", ".git", ".agents", ".leo"}
        )
        return {**result, "configuration": name, "other_root_artifacts": extras}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"suite": "ascii-koi-pond", "model": args.model, "effort": "low"}), flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(lambda baseline: run_arm(args.model, baseline, args.artifacts), (True, False)):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
