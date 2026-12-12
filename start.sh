#!/usr/bin/env bash
# Run everything L.E.O. needs locally with one command; Ctrl+C stops it all.
#
#   ./start.sh               the workspace of the last start (.leo/ the first time), so you stay signed in
#   ./start.sh .leo-bench    workspace in another folder (connections, keys, chats, settings); later plain starts reuse it
#
# Installs dependencies on first run, rebuilds the UI when its source changed, starts web search
# (SearXNG from deploy/searxng/runtime, or reuses one already answering on LEO_SEARCH_PORT, default 8888;
# LEO_SEARCH=0 turns it off), starts the agent browser (Playwright MCP on LEO_BROWSER_PORT, default 8931, behind the
# egress proxy on LEO_BROWSER_PROXY_PORT, default 8932, which lets it open public addresses only; LEO_BROWSER=0 turns
# it off; its headless Chromium comes from deploy/browser/runtime, never the user's own Chrome), then runs the API and worker on http://127.0.0.1:8000 and opens it in the browser.
set -euo pipefail
cd "$(dirname "$0")"
# No folder given: reuse the workspace of the last start (kept in .leo-workspace), so the same account and chats
# come back; a first start uses .leo.
LAST_WORKSPACE_FILE=".leo-workspace"
last_workspace=""
if [ -f "$LAST_WORKSPACE_FILE" ]; then last_workspace="$(head -n 1 "$LAST_WORKSPACE_FILE" | tr -d '\r')"; fi
export LEO_DATA_DIR="${1:-${LEO_DATA_DIR:-${last_workspace:-.leo}}}"
printf '%s\n' "$LEO_DATA_DIR" >"$LAST_WORKSPACE_FILE"
export LEO_LOCAL_ROUTER="${LEO_LOCAL_ROUTER:-1}"
export LEO_PORT="${LEO_PORT:-8000}"
LEO_SEARCH_PORT="${LEO_SEARCH_PORT:-8888}"
LEO_BROWSER_PORT="${LEO_BROWSER_PORT:-8931}"
LEO_BROWSER_PROXY_PORT="${LEO_BROWSER_PROXY_PORT:-8932}"
for var in LEO_PORT LEO_SEARCH_PORT LEO_BROWSER_PORT LEO_BROWSER_PROXY_PORT; do
  if ! [[ "${!var}" =~ ^[0-9]+$ ]] || [ "${!var}" -lt 1 ] || [ "${!var}" -gt 65535 ]; then
    echo "$var must be a port between 1 and 65535." >&2
    exit 1
  fi
done
URL="http://127.0.0.1:$LEO_PORT"
source deploy/lib.sh
use_local_tools "$PWD"  # uv and Node.js from ./install.sh, when it downloaded them.

if port_busy "$LEO_PORT"; then
  echo "Port $LEO_PORT is already in use; L.E.O. may already be running at $URL." >&2
  exit 1
fi

ran_setup=""
if ! tools_ready || [ ! -d .venv ] || [ ! -d frontend/node_modules ] || { [ "$LEO_LOCAL_ROUTER" != "0" ] && [ ! -f deploy/local-router/node_modules/9router/app/server.js ]; }; then
  ./setup.sh
  ran_setup=1  # setup.sh already tried the SearXNG install.
  use_local_tools "$PWD"  # setup.sh may have just downloaded uv and Node.js into .tools/.
else
  uv sync --frozen
fi
if [ "$LEO_LOCAL_ROUTER" != "0" ]; then
  export LEO_LOCAL_ROUTER_ENTRY="$PWD/deploy/local-router/node_modules/9router/app/server.js"
fi
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/public -newer frontend/dist/index.html -print -quit 2>/dev/null)" ]; then
  echo "Building the UI…"
  npm run build --prefix frontend >/dev/null
fi

searxng=""
browser=""
agent_browser=""
egress_proxy=""
stop_children() {
  local pid
  for pid in "$searxng" "$browser" "$agent_browser" "$egress_proxy"; do
    # Each kill on its own: under set -e a failed kill (that process already gone) must not skip the rest.
    if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; fi
  done
}
trap stop_children EXIT
SEARXNG_RUNTIME="deploy/searxng/runtime"
searxng_installed() { [ -f "$SEARXNG_RUNTIME/venv/.leo-installed" ]; }  # Written only after a complete install.
bundled=""
if [ "${LEO_SEARCH:-1}" = "0" ]; then
  echo "Web search: off (LEO_SEARCH=0)"
elif searxng_answers "$LEO_SEARCH_PORT"; then
  echo "Web search: using SearXNG already running on port $LEO_SEARCH_PORT"
  export LEO_DEFAULT_SEARCH_URL="http://127.0.0.1:$LEO_SEARCH_PORT"
elif port_busy "$LEO_SEARCH_PORT"; then
  echo "Web search: off (port $LEO_SEARCH_PORT is used by another program; set LEO_SEARCH_PORT)"
else
  if [ -z "${SEARXNG_DIR:-}" ]; then
    # Install, or repair a half-finished install, unless setup.sh already tried during this start.
    if ! searxng_installed && [ -z "$ran_setup" ]; then
      deploy/searxng/install.sh
    fi
    if searxng_installed; then SEARXNG_DIR="$SEARXNG_RUNTIME"; bundled=1; else SEARXNG_DIR="$LEO_DATA_DIR/searxng"; fi
  fi
  searxng_secret="${SEARXNG_SECRET:-}"
  if [ -z "$searxng_secret" ]; then searxng_secret="$(random_hex 24)" || searxng_secret=""; fi
  if [ ! -x "$SEARXNG_DIR/venv/bin/python" ]; then
    echo "Web search: off (SearXNG is not installed; run deploy/searxng/install.sh)"
  elif [ -z "$searxng_secret" ]; then
    echo "Web search: off (could not create a secret)"
  else
    echo "Web search: starting SearXNG on port $LEO_SEARCH_PORT (log: $SEARXNG_DIR/searxng.log)"
    SEARXNG_SETTINGS_PATH="$PWD/deploy/searxng/settings.yml" SEARXNG_SECRET="$searxng_secret" \
      SEARXNG_PORT="$LEO_SEARCH_PORT" SEARXNG_BIND_ADDRESS=127.0.0.1 \
      PYTHONPATH="$SEARXNG_DIR/src" "$SEARXNG_DIR/venv/bin/python" -m searx.webapp >"$SEARXNG_DIR/searxng.log" 2>&1 &
    searxng=$!
    # Only the bundled, completely installed SearXNG becomes the default; a custom one is started but not assumed.
    if [ -n "$bundled" ]; then export LEO_DEFAULT_SEARCH_URL="http://127.0.0.1:$LEO_SEARCH_PORT"; fi
  fi
fi

# The agent browser. LEO_BROWSER_URL is set only once it answers, at exactly that address: the app shows the built-in
# Browser connector, and lets it reach loopback, only for that URL. Its files for this launch (snapshots, the folder its
# tools may read and write) are in $LEO_DATA_DIR/browser, emptied at each start.
unset LEO_BROWSER_URL
if [ "${LEO_BROWSER:-1}" = "0" ]; then
  echo "Agent browser: off (LEO_BROWSER=0)"
elif [ "$(printf '%s\n' "$LEO_PORT" "$LEO_SEARCH_PORT" "$LEO_BROWSER_PORT" "$LEO_BROWSER_PROXY_PORT" | sort -u | wc -l)" -ne 4 ]; then
  # Web search may be off (LEO_SEARCH=0) but still holds its default port here; set LEO_SEARCH_PORT to free it.
  echo "Agent browser: off (LEO_BROWSER_PORT, LEO_BROWSER_PROXY_PORT, LEO_SEARCH_PORT and LEO_PORT must all differ)"
elif ! browser_secret="$(random_hex 32)"; then
  echo "Agent browser: off (could not create a secret)"
else
  if ! browser_installed deploy/browser && [ -z "$ran_setup" ]; then
    deploy/browser/install.sh
  fi
  if ! browser_installed deploy/browser; then
    echo "Agent browser: off (it is not installed; run deploy/browser/install.sh)"
  elif port_busy "$LEO_BROWSER_PORT"; then
    echo "Agent browser: off (port $LEO_BROWSER_PORT is in use; set LEO_BROWSER_PORT / LEO_BROWSER_PROXY_PORT)"
  elif port_busy "$LEO_BROWSER_PROXY_PORT"; then
    echo "Agent browser: off (port $LEO_BROWSER_PROXY_PORT is in use; set LEO_BROWSER_PORT / LEO_BROWSER_PROXY_PORT)"
  else
    (umask 077 && mkdir -p "$LEO_DATA_DIR")  # As private as the app makes it.
    BROWSER_LOG="$LEO_DATA_DIR/browser.log"
    echo "Agent browser: starting on port $LEO_BROWSER_PORT (log: $BROWSER_LOG)"
    LEO_EGRESS_ALLOW='*' LEO_EGRESS_HOST=127.0.0.1 LEO_EGRESS_PORT="$LEO_BROWSER_PROXY_PORT" \
      uv run --frozen python -m backend.egress >"$LEO_DATA_DIR/browser-proxy.log" 2>&1 &
    egress_proxy=$!
    # A new secret each launch (browser_secret, made above), in the endpoint's address: only L.E.O. can use the browser.
    # It travels in environment variables, never on a command line (which every user of this computer can read) or in a
    # log, and the app never stores or shows it (Settings shows the address as http://127.0.0.1:<port>/…/mcp).
    browser_url="http://127.0.0.1:$LEO_BROWSER_PORT/$browser_secret/mcp"
    # LEO_BROWSER_BIND and LEO_BROWSER_ALLOWED_HOSTS are server.js's Docker-only options: a value in this shell must not
    # move the personal browser's listener off 127.0.0.1 or widen the Host names it accepts.
    env -u LEO_BROWSER_BIND -u LEO_BROWSER_ALLOWED_HOSTS LEO_BROWSER_SECRET="$browser_secret" \
      deploy/browser/run.sh "$LEO_BROWSER_PORT" "$LEO_BROWSER_PROXY_PORT" "$LEO_DATA_DIR/browser" >"$BROWSER_LOG" 2>&1 &
    agent_browser=$!
    deadline=$((SECONDS + 20))
    while [ "$SECONDS" -lt "$deadline" ] && kill -0 "$agent_browser" 2>/dev/null && kill -0 "$egress_proxy" 2>/dev/null; do
      if port_busy "$LEO_BROWSER_PROXY_PORT" && browser_answers "$browser_url"; then
        export LEO_BROWSER_URL="$browser_url"
        break
      fi
      sleep 0.5
    done
    if [ -z "${LEO_BROWSER_URL:-}" ]; then
      echo "Agent browser: off (it did not start; see $BROWSER_LOG)"
      kill "$agent_browser" "$egress_proxy" 2>/dev/null || true
      agent_browser=""
      egress_proxy=""
    fi
  fi
fi

# Open the browser once the API answers.
( for _ in $(seq 120); do
    if curl -sf "$URL/api/health" >/dev/null; then
      if [ "${LEO_OPEN_BROWSER:-1}" != "0" ]; then
        if command -v open >/dev/null; then open "$URL";
        elif command -v wslview >/dev/null; then wslview "$URL" >/dev/null 2>&1;
        elif command -v explorer.exe >/dev/null; then explorer.exe "$URL" >/dev/null 2>&1 || true;  # WSL: the Windows browser.
        elif command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1; fi
      fi
      exit
    fi
    sleep 0.5
  done ) &
browser=$!

echo "L.E.O.: $URL  (workspace: $LEO_DATA_DIR)"
echo "Keep this terminal open. In another terminal: leocode (or /path/to/L.E.O/leocode)."
if [ "$LEO_PORT" != "8000" ]; then echo "For this port: leocode --server $URL"; fi
uv run --frozen python -m backend.dev
