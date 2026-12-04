#!/usr/bin/env bash
# Install a checkout for personal use. No sudo, Docker, cloud account, or database service required.
set -euo pipefail
cd "$(dirname "$0")"
source deploy/lib.sh
use_local_tools "$PWD"

if ! tools_ready; then
  # install.sh downloads uv and Node.js 24 into .tools/ for this checkout only, then runs this script again.
  # LEO_INSTALLING is set when install.sh is the caller: then the tools should be here, and asking again would loop.
  if [ -z "${LEO_INSTALLING:-}" ]; then
    echo "uv or a recent enough Node.js is missing; installing them for L.E.O. (./install.sh)…"
    exec ./install.sh --no-start
  fi
  echo "L.E.O. needs uv and Node.js 22.23.4 or newer (Node.js 24 LTS recommended), and could not find them." >&2
  echo "Install them yourself: https://nodejs.org/  https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

echo "Installing L.E.O. and the CLI…"
uv sync --frozen
npm ci --prefix frontend
npm run build --prefix frontend
if [ "${LEO_LOCAL_ROUTER:-1}" != "0" ]; then
  # Use the standalone server directly: no global 9router install, tray, or postinstall downloads.
  npm ci --prefix deploy/local-router --ignore-scripts --no-audit --no-fund
fi
if [ "${LEO_SEARCH:-1}" != "0" ] && [ "${LEO_EXTRAS:-}" = "now" ]; then
  deploy/searxng/install.sh
fi
if [ "${LEO_BROWSER:-1}" != "0" ] && [ "${LEO_EXTRAS:-}" = "now" ]; then
  deploy/browser/install.sh
fi
uv tool install --editable ./leo-cli --with-editable .
echo
echo "Ready. Run ./start.sh for the app, then leocode in your project in another terminal."
echo "If leocode is not on PATH, use ./leocode from this checkout, or run uv tool update-shell."
