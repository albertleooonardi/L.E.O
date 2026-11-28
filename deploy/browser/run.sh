#!/usr/bin/env bash
# Run the agent browser: Playwright MCP on http://127.0.0.1:PORT/mcp, its browser sending every request through the
# egress proxy on 127.0.0.1:PROXY_PORT (start.sh runs it in "*" mode: public addresses only).
#
#   deploy/browser/run.sh PORT PROXY_PORT
#
# What keeps the browser off this computer and the private network:
# - --proxy-server: every request goes through the egress proxy, which refuses non-public addresses.
# - --proxy-bypass "<-loopback>": Chromium otherwise connects to localhost and 127.0.0.1 directly, skipping the proxy.
# - config.json: WebRTC may only use proxied connections; its UDP would otherwise go straight out. Chrome 157 reads
#   --webrtc-ip-handling-policy, older builds --force-webrtc-ip-handling-policy, so both are set.
# - PLAYWRIGHT_MCP_* settings from the environment are dropped, so none can override these (for example by pointing
#   the server at another browser).
# - The workspace (files the tools may read or write) is an empty folder, runtime/workspace, not this checkout.
set -euo pipefail
cd "$(dirname "$0")"
source ../lib.sh

if [ $# -ne 2 ] || ! [[ "$1" =~ ^[0-9]+$ && "$2" =~ ^[0-9]+$ ]]; then
  echo "Usage: deploy/browser/run.sh PORT PROXY_PORT" >&2
  exit 2
fi
here="$PWD"
args=(--config "$here/config.json")
if ! chrome_installed; then
  chromium="$(browser_chromium "$here")" || { echo "Agent browser: Playwright is not installed; run deploy/browser/install.sh" >&2; exit 1; }
  args+=(--executable-path "$chromium")
fi
for var in $(compgen -e); do
  case "$var" in PLAYWRIGHT_MCP_*|PLAYWRIGHT_DISABLE_FORCED_CHROMIUM_PROXIED_LOOPBACK) unset "$var" ;; esac
done
mkdir -p runtime/workspace
cd runtime/workspace
exec node "$here/node_modules/@playwright/mcp/cli.js" --headless --isolated --host 127.0.0.1 --port "$1" \
  --proxy-server "http://127.0.0.1:$2" --proxy-bypass "<-loopback>" "${args[@]}"
