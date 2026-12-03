#!/usr/bin/env bash
# Install the agent browser: the Playwright MCP pinned by package-lock.json into deploy/browser/node_modules, and that
# Playwright's headless Chromium into deploy/browser/runtime (the user's own Chrome is never used). Safe to run again.
# The browser is optional, so a failure prints a warning and still exits 0.
set -uo pipefail
cd "$(dirname "$0")"

fail() {
  echo "Agent browser: install failed ($1); continuing without it" >&2
  exit 0
}

command -v npm >/dev/null 2>&1 || fail "npm not found"
echo "Installing the agent browser (Playwright MCP and headless Chromium)…"
# --ignore-scripts: no package runs code at install time; the browser download below is explicit.
npm ci --ignore-scripts --no-audit --no-fund --loglevel=error || fail "npm ci in deploy/browser"
# The Playwright pinned by the lockfile, never a global one, so the browser build matches playwright-core.
PLAYWRIGHT_BROWSERS_PATH="$PWD/runtime" node_modules/.bin/playwright install chromium --only-shell \
  || fail "Chromium download"
PLAYWRIGHT_BROWSERS_PATH="$PWD/runtime" node server.js --check || fail "Chromium is missing after the download"
echo "Agent browser: installed in deploy/browser"
