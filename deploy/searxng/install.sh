#!/usr/bin/env bash
# Download a pinned SearXNG into deploy/searxng/runtime/{src,venv}. Safe to run again: it skips work that
# is already done. Web search is optional, so a failure prints a warning and still exits 0.
set -uo pipefail
cd "$(dirname "$0")"

SEARXNG_REPO="https://github.com/searxng/searxng"
SEARXNG_COMMIT="b5605b8f2fa2591108ab8e3f4fc16e88f7d66fe4"
SRC="runtime/src"
VENV="runtime/venv"
DONE="$VENV/.leo-installed"

fail() {
  echo "Web search: install failed ($1); continuing without it" >&2
  exit 0
}

if [ -x "$VENV/bin/python" ] && [ "$(cat "$DONE" 2>/dev/null)" = "$SEARXNG_COMMIT" ] \
  && [ "$(git -C "$SRC" rev-parse HEAD 2>/dev/null)" = "$SEARXNG_COMMIT" ]; then
  exit 0
fi

for tool in git uv; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool not found"
done

echo "Installing web search (SearXNG ${SEARXNG_COMMIT:0:12})…"
if [ "$(git -C "$SRC" rev-parse HEAD 2>/dev/null)" != "$SEARXNG_COMMIT" ]; then
  mkdir -p "$SRC" || fail "cannot create $PWD/$SRC"
  git -C "$SRC" init -q || fail "git init"
  git -C "$SRC" remote remove origin >/dev/null 2>&1
  git -C "$SRC" remote add origin "$SEARXNG_REPO" || fail "git remote"
  # Give up when the transfer stays under 1 KB/s for 20 s, so a stalled network cannot hang app start.
  git -C "$SRC" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=20 fetch -q --depth 1 origin "$SEARXNG_COMMIT" \
    || fail "download from $SEARXNG_REPO"
  git -C "$SRC" checkout -q --force FETCH_HEAD || fail "git checkout"
fi
rm -f "$DONE"
if [ ! -x "$VENV/bin/python" ]; then
  uv venv -q "$VENV" --python 3.12 || fail "Python 3.12 environment"
fi
uv pip install -q --python "$VENV/bin/python" -r "$SRC/requirements.txt" || fail "Python packages"
echo "$SEARXNG_COMMIT" >"$DONE"
echo "Web search: SearXNG installed in deploy/searxng/runtime"
