# Small helpers shared by setup.sh and start.sh. Source this file; it defines functions only.

# searxng_answers PORT: succeed only if a SearXNG JSON search answers on 127.0.0.1:PORT within 2 s.
searxng_answers() {
  local out code body
  out="$(curl -s --noproxy '*' --max-time 2 -w '\n%{http_code}' "http://127.0.0.1:$1/search?q=leo&format=json" 2>/dev/null)" || return 1
  code="${out##*$'\n'}"
  body="${out%$'\n'*}"
  [ "$code" = "200" ] || return 1
  [[ "$body" =~ ^[[:space:]]*\{ ]] && [[ "$body" =~ \"results\"[[:space:]]*: ]]
}

# port_busy PORT: succeed if anything accepts a TCP connection on 127.0.0.1:PORT.
port_busy() {
  (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}
