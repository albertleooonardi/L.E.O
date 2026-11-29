#!/usr/bin/env bash
# Run the agent browser: an MCP endpoint at http://127.0.0.1:PORT/<LEO_BROWSER_SECRET>/mcp (server.js, Playwright MCP
# behind a front), its browser sending every request through the egress proxy at PROXY: a port on 127.0.0.1 (start.sh
# runs the proxy in "*" mode: public addresses only), or http://HOST:PORT (Docker: http://browser-egress:3128).
# STATE_DIR (start.sh: $LEO_DATA_DIR/browser; Docker: a tmpfs) holds this launch's files.
#
#   LEO_BROWSER_SECRET=<32+ random characters> deploy/browser/run.sh PORT PROXY STATE_DIR
#
# What keeps the browser off this computer and the private network, and its endpoint to L.E.O. alone:
# - The browser is Playwright's pinned headless Chromium from deploy/browser/runtime, never the user's Chrome, whose
#   enterprise policies can override the proxy. Its proxy keeps "<-loopback>": Chromium otherwise opens localhost and
#   127.0.0.1 directly. WebRTC may only use proxied connections (its UDP would go straight out) and QUIC is off.
# - The endpoint answers only at the secret path, never to a web page, and does not offer running code in the server
#   or handing local files to a page (server.js).
# - Each launch starts with an empty, private STATE_DIR/workspace (the folder tools may read and write) and
#   STATE_DIR/output (snapshots and screenshots), so nothing from earlier chats stays readable.
# - PLAYWRIGHT_* / PW_* settings from the environment are dropped, so none can change how the browser runs.
set -euo pipefail

if [ $# -ne 3 ] || ! [[ "$1" =~ ^[0-9]+$ && "$2" =~ ^([0-9]+|http://[a-z0-9.-]+:[0-9]+)$ ]] || [ -z "$3" ]; then
  echo "Usage: LEO_BROWSER_SECRET=<secret> deploy/browser/run.sh PORT PROXY_PORT|http://HOST:PORT STATE_DIR" >&2
  exit 2
fi
umask 077
mkdir -p "$3"  # Relative to the caller's folder, before moving to this script's.
chmod 700 "$3"
state="$(cd "$3" && pwd)"
cd "$(dirname "$0")"
here="$PWD"
for var in $(compgen -e); do
  case "$var" in PLAYWRIGHT_*|PW_*) unset "$var" ;; esac
done
export PLAYWRIGHT_BROWSERS_PATH="$here/runtime"
rm -rf "$state/workspace" "$state/output"
mkdir "$state/workspace" "$state/output"
cd "$state/workspace"
exec node "$here/server.js" "$1" "$2" "$state/output"
