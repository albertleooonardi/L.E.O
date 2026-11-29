#!/usr/bin/env bash
# Install a checkout for personal use. No sudo, Docker, cloud account, or database service required.
set -euo pipefail
cd "$(dirname "$0")"
source deploy/lib.sh
use_local_tools "$PWD"

for tool in uv node npm; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing $tool. Run ./install.sh: it detects your system and installs uv and Node.js 24 for L.E.O." >&2
    echo "Or install them yourself: https://nodejs.org/  https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
  fi
done
# Keep in step with NODE_MIN in install.sh.
node -e 'const [a,b,c]=process.versions.node.split(".").map(Number); if(a<22 || a===22 && (b<23 || b===23 && c<4)){console.error("L.E.O. requires Node.js 22.23.4 or newer. Run ./install.sh to add Node.js 24 for L.E.O. only.");process.exit(1)}'

echo "Installing L.E.O. and the CLI…"
uv sync --frozen
npm ci --prefix frontend
npm run build --prefix frontend
if [ "${LEO_LOCAL_ROUTER:-1}" != "0" ]; then
  # Use the standalone server directly: no global 9router install, tray, or postinstall downloads.
  npm ci --prefix deploy/local-router --ignore-scripts --no-audit --no-fund
fi
if [ "${LEO_SEARCH:-1}" != "0" ]; then
  deploy/searxng/install.sh
fi
if [ "${LEO_BROWSER:-1}" != "0" ]; then
  deploy/browser/install.sh
fi
uv tool install --editable ./leo-cli --with-editable .
echo
echo "Ready. Run ./start.sh for the app, then leocode in your project in another terminal."
echo "If leocode is not on PATH, use ./leocode from this checkout, or run uv tool update-shell."
