#!/usr/bin/env bash
# Run everything L.E.O. needs locally with one command; Ctrl+C stops it all.
#
#   ./start.sh               workspace in .leo/
#   ./start.sh .leo-bench    workspace in another folder (connections, keys, chats, settings)
#
# Installs dependencies on first run, rebuilds the UI when its source changed, starts web search
# (SearXNG from deploy/searxng/runtime, or reuses one already answering on LEO_SEARCH_PORT, default 8888;
# LEO_SEARCH=0 turns it off), then runs the API and worker on http://127.0.0.1:8000 and opens it in the browser.
set -euo pipefail
cd "$(dirname "$0")"
export LEO_DATA_DIR="${1:-${LEO_DATA_DIR:-.leo}}"
export LEO_LOCAL_ROUTER="${LEO_LOCAL_ROUTER:-1}"
export LEO_PORT="${LEO_PORT:-8000}"
LEO_SEARCH_PORT="${LEO_SEARCH_PORT:-8888}"
for var in LEO_PORT LEO_SEARCH_PORT; do
  if ! [[ "${!var}" =~ ^[0-9]+$ ]] || [ "${!var}" -lt 1 ] || [ "${!var}" -gt 65535 ]; then
    echo "$var must be a port between 1 and 65535." >&2
    exit 1
  fi
done
URL="http://127.0.0.1:$LEO_PORT"
source deploy/lib.sh

if port_busy "$LEO_PORT"; then
  echo "Port $LEO_PORT is already in use; L.E.O. may already be running at $URL." >&2
  exit 1
fi

ran_setup=""
if [ ! -d .venv ] || [ ! -d frontend/node_modules ] || { [ "$LEO_LOCAL_ROUTER" != "0" ] && [ ! -f deploy/local-router/node_modules/9router/app/server.js ]; }; then
  ./setup.sh
  ran_setup=1  # setup.sh already tried the SearXNG install.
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
  if [ -x "$SEARXNG_DIR/venv/bin/python" ]; then
    echo "Web search: starting SearXNG on port $LEO_SEARCH_PORT (log: $SEARXNG_DIR/searxng.log)"
    SEARXNG_SETTINGS_PATH="$PWD/deploy/searxng/settings.yml" SEARXNG_SECRET="${SEARXNG_SECRET:-$(openssl rand -hex 24)}" \
      SEARXNG_PORT="$LEO_SEARCH_PORT" SEARXNG_BIND_ADDRESS=127.0.0.1 \
      PYTHONPATH="$SEARXNG_DIR/src" "$SEARXNG_DIR/venv/bin/python" -m searx.webapp >"$SEARXNG_DIR/searxng.log" 2>&1 &
    searxng=$!
    # Only the bundled, completely installed SearXNG becomes the default; a custom one is started but not assumed.
    if [ -n "$bundled" ]; then export LEO_DEFAULT_SEARCH_URL="http://127.0.0.1:$LEO_SEARCH_PORT"; fi
  else
    echo "Web search: off (SearXNG is not installed; run deploy/searxng/install.sh)"
  fi
fi
trap '[ -n "$searxng" ] && kill "$searxng" 2>/dev/null; [ -n "$browser" ] && kill "$browser" 2>/dev/null; true' EXIT

# Open the browser once the API answers.
( for _ in $(seq 120); do
    if curl -sf "$URL/api/health" >/dev/null; then
      if [ "${LEO_OPEN_BROWSER:-1}" != "0" ]; then
        if command -v open >/dev/null; then open "$URL";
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
