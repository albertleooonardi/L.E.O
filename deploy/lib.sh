# Small helpers shared by setup.sh and start.sh. Source this file; it defines functions only.

# searxng_answers PORT: succeed only if SearXNG's /config answers on 127.0.0.1:PORT within 2 s. It reads the
# config rather than searching, because a live search waits on remote engines and can outlast the timeout.
searxng_answers() {
  local out code body
  out="$(curl -s --noproxy '*' --max-time 2 -w '\n%{http_code}' "http://127.0.0.1:$1/config" 2>/dev/null)" || return 1
  code="${out##*$'\n'}"
  body="${out%$'\n'*}"
  [ "$code" = "200" ] || return 1
  [[ "$body" =~ ^[[:space:]]*\{ ]] && [[ "$body" =~ \"engines\"[[:space:]]*: ]]
}

# port_busy PORT: succeed if anything accepts a TCP connection on 127.0.0.1:PORT.
port_busy() {
  (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

# chrome_installed: succeed if Google Chrome is installed, which the agent browser then uses instead of a downloaded
# Chromium.
chrome_installed() {
  [ -d "/Applications/Google Chrome.app" ] || command -v google-chrome >/dev/null 2>&1 \
    || command -v google-chrome-stable >/dev/null 2>&1
}

# browser_chromium DIR: print where the Chromium that DIR/install.sh downloads lives (it may not exist), as the
# playwright-core pinned in DIR/node_modules reports it. Fails if that copy is not installed.
browser_chromium() {
  (cd "$1" && PLAYWRIGHT_BROWSERS_PATH="$PWD/runtime" node -e \
    'process.stdout.write(require("playwright-core").chromium.executablePath())' 2>/dev/null)
}

# browser_installed DIR: succeed if DIR has Playwright MCP and a browser to run: Google Chrome or the downloaded Chromium.
browser_installed() {
  local chromium
  [ -f "$1/node_modules/@playwright/mcp/cli.js" ] || return 1
  chrome_installed && return 0
  chromium="$(browser_chromium "$1")" && [ -x "$chromium" ]
}

# browser_answers PORT: succeed only if an MCP server answers initialize on http://127.0.0.1:PORT/mcp within 2 s.
# The session the probe opens is ended again (DELETE), so probing does not leave sessions behind.
browser_answers() {
  local out code session url="http://127.0.0.1:$1/mcp"
  out="$(curl -s --noproxy '*' --max-time 2 -D - -w '\n%{http_code}' -X POST "$url" \
    -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"leo-start","version":"1"}}}' \
    2>/dev/null)" || return 1
  code="${out##*$'\n'}"
  session="$(printf '%s\n' "$out" | tr -d '\r' | sed -n 's/^[Mm][Cc][Pp]-[Ss]ession-[Ii][Dd]: *//p' | head -1)"
  if [ -n "$session" ]; then
    curl -s --noproxy '*' --max-time 2 -o /dev/null -X DELETE "$url" -H "Mcp-Session-Id: $session" 2>/dev/null || true
  fi
  [ "$code" = "200" ] && [[ "$out" =~ \"serverInfo\"[[:space:]]*: ]]
}
