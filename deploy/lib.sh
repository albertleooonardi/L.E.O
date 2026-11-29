# Small helpers shared by setup.sh and start.sh. Source this file; it defines functions only.

# use_local_tools ROOT: put the uv and Node.js that install.sh downloaded into ROOT/.tools first on PATH. It downloads
# them only when the computer has no suitable copy, so where they exist they are the ones L.E.O. needs.
use_local_tools() {
  local dir
  for dir in "$1/.tools/node/bin" "$1/.tools/bin"; do
    if [ -d "$dir" ]; then PATH="$dir:$PATH"; fi
  done
  export PATH
}

# tools_ready: succeed when uv, node and npm are on PATH and Node.js is 22.23.4 or newer (NODE_MIN in install.sh).
tools_ready() {
  command -v uv >/dev/null 2>&1 && command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 || return 1
  node -e 'const [a,b,c]=process.versions.node.split(".").map(Number); process.exit(a>22 || a===22 && (b>23 || b===23 && c>=4) ? 0 : 1)' \
    2>/dev/null
}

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

# browser_installed DIR: succeed if DIR (deploy/browser) has Playwright MCP and the headless Chromium it pins.
browser_installed() {
  [ -f "$1/node_modules/@playwright/mcp/cli.js" ] || return 1
  (cd "$1" && PLAYWRIGHT_BROWSERS_PATH="$PWD/runtime" node server.js --check) 2>/dev/null
}

# browser_answers URL: succeed only if an MCP server answers initialize at URL (the agent browser's, which holds its
# secret) within 2 s. The URL goes to curl on stdin, not its command line, where other users could read it in ps. The
# session the probe opens is ended again (DELETE), so probing does not leave sessions behind.
browser_answers() {
  local out code session
  out="$(printf 'url = "%s"\n' "$1" | curl -s -K - --noproxy '*' --max-time 2 -D - -w '\n%{http_code}' -X POST \
    -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"leo-start","version":"1"}}}' \
    2>/dev/null)" || return 1
  code="${out##*$'\n'}"
  session="$(printf '%s\n' "$out" | tr -d '\r' | sed -n 's/^[Mm][Cc][Pp]-[Ss]ession-[Ii][Dd]: *//p' | head -1)"
  if [[ "$session" =~ ^[A-Za-z0-9-]+$ ]]; then
    printf 'url = "%s"\n' "$1" | curl -s -K - --noproxy '*' --max-time 2 -o /dev/null -X DELETE \
      -H "Mcp-Session-Id: $session" 2>/dev/null || true
  fi
  [ "$code" = "200" ] && [[ "$out" =~ \"serverInfo\"[[:space:]]*: ]]
}

# random_hex BYTES: print BYTES random bytes as 2*BYTES lowercase hex characters, from openssl or else /dev/urandom.
# Fails, printing nothing, when neither gives a well-formed result, so the caller can go on without what needed it.
random_hex() {
  local out=""
  out="$(openssl rand -hex "$1" 2>/dev/null)" || out=""
  if ! [[ "$out" =~ ^[0-9a-f]+$ ]] || [ "${#out}" -ne $(($1 * 2)) ]; then
    out="$(od -An -tx1 -N"$1" /dev/urandom 2>/dev/null | tr -dc '0-9a-f')" || out=""
  fi
  [[ "$out" =~ ^[0-9a-f]+$ ]] && [ "${#out}" -eq $(($1 * 2)) ] || return 1
  printf '%s\n' "$out"
}
