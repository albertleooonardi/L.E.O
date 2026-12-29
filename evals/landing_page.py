"""Build a matched pair of animated landing pages with Codex."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from features import ROOT, invoke

BRIEF = """Build a polished animated landing page for Canopy, a fictional workspace
for small creative teams. Use Astro and Tailwind CSS via the dependencies in
this starter. The deliverable is the site, not a design proposal.

Include a masthead with working anchor navigation, a hero with a clear heading
and CTA, an original product dashboard illustration built with HTML/CSS, a
three-feature section, a pricing section, and a footer. Use a warm paper
background, deep pine typography, and a lime accent. Make the layout useful at
390px mobile and 1440px desktop. Use animation to establish hierarchy and
include at least one visible CSS animation on initial load. Honor
prefers-reduced-motion by disabling or effectively shortening that animation.
Use semantic landmarks, labeled navigation, visible keyboard focus, and
meaningful copy. Keep the page self-contained with no remote assets, fake links,
or added dependencies. Use href="#features" and href="#pricing" with matching
section IDs; make the primary CTA go to #pricing. Run npm run build and report
what you verified."""

PACKAGE = {
    "private": True,
    "type": "module",
    "scripts": {"build": "astro build"},
    "dependencies": {"astro": "7.5.3", "@tailwindcss/vite": "4.3.5", "tailwindcss": "4.3.5"},
}
CONFIG = """import { defineConfig } from 'astro/config';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({ vite: { plugins: [tailwindcss()] } });
"""


def bootstrap(starter):
    (starter / "package.json").write_text(json.dumps(PACKAGE, indent=2) + "\n")
    (starter / "astro.config.mjs").write_text(CONFIG)
    subprocess.run(
        ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"],
        cwd=starter, check=True, timeout=90, stdout=subprocess.DEVNULL,
    )


def arm(starter, model, baseline, artifacts):
    name = "baseline" if baseline else "leo"
    with tempfile.TemporaryDirectory(prefix="leo-canopy-") as directory:
        workspace = Path(directory)
        subprocess.run(["git", "init", "-q", directory], check=True)
        for filename in ("package.json", "package-lock.json", "astro.config.mjs"):
            shutil.copy2(starter / filename, workspace / filename)
        shutil.copytree(starter / "node_modules", workspace / "node_modules", symlinks=True)
        (workspace / ".gitignore").write_text("node_modules/\ndist/\n.astro/\n")
        if not baseline:
            shutil.copytree(ROOT / "skills" / "leo", workspace / ".agents" / "skills" / "leo")

        def build(_):
            result = subprocess.run(
                ["npm", "run", "build"], cwd=workspace, capture_output=True, text=True, timeout=60
            )
            return {"external_astro_build": result.returncode == 0 and (workspace / "dist/index.html").is_file()}

        result = invoke(workspace, model, "Long Run", BRIEF, build, baseline=baseline, timeout=360)
        target = artifacts / name
        target.mkdir(parents=True, exist_ok=True)
        for child in ("src", "public", "dist", "package.json", "package-lock.json", "astro.config.mjs"):
            source = workspace / child
            if source.is_dir():
                shutil.copytree(source, target / child, dirs_exist_ok=True)
            elif source.is_file():
                shutil.copy2(source, target / child)
        return {"configuration": name, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"suite": "canopy-landing-page", "model": args.model, "effort": "low"}), flush=True)
    with tempfile.TemporaryDirectory(prefix="leo-canopy-starter-") as directory:
        starter = Path(directory)
        bootstrap(starter)
        with ThreadPoolExecutor(max_workers=2) as pool:
            for result in pool.map(lambda baseline: arm(starter, args.model, baseline, args.artifacts), (True, False)):
                print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
