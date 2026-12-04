#!/usr/bin/env bash
# Install L.E.O. for personal use with one command, on macOS, Linux, or Windows (inside WSL2; WSL1 cannot run Node.js 24).
#
#   curl -fsSL https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.sh | bash
#   ./install.sh                     from a checkout
#   Windows, in PowerShell:          irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
#
# It detects the system and its processor, then installs only what is missing, all on this computer:
# - git and curl: on Linux from the package manager (asks first; needs sudo), on macOS Apple's command line tools.
# - the checkout: cloned into ~/L.E.O (or --dir) when not run from one; an existing clone there is updated.
# - uv and Node.js 24: downloaded into .tools/ inside the checkout, and checked against their published SHA-256 sums,
#   only when this computer has no suitable copy. A Node.js or uv you installed yourself is left as it is.
# - everything ./setup.sh installs: the app and leocode. Search and the browser download on first use.
# - on Linux and WSL, the system libraries the agent browser needs (asks first; needs sudo).
# Then it offers to start L.E.O. Run it again at any time: it skips what is already there.
set -euo pipefail

REPO="${LEO_REPO:-https://github.com/albertleooonardi/L.E.O.git}"
BRANCH="${LEO_BRANCH:-main}"
RAW="https://raw.githubusercontent.com/albertleooonardi/L.E.O/main"
NODE_MIN="22.23.4"  # Keep in step with the check in setup.sh.

usage() {
  cat <<EOF
Install L.E.O. for personal use on macOS, Linux, or Windows (WSL2).

Usage: install.sh [--dir PATH] [--yes] [--start | --no-start] [--with-extras] [--detect]

  --dir PATH   where to put L.E.O. when not run from a checkout (default: ~/L.E.O, or \$LEO_DIR)
  --yes        answer yes to every question (sudo installs, PATH, starting L.E.O.)
  --start      start L.E.O. when the install is done, without asking
  --no-start   do not start it, and do not ask
  --with-extras  download web search and the agent browser during setup
  --detect     print the detected system and exit

On Windows, run this in PowerShell instead:
  irm $RAW/install.ps1 | iex
EOF
}

say() { printf '==> %s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*" >&2; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

# ask QUESTION: succeed on yes (the default). --yes answers yes; with no terminal to ask on, the answer is no.
ask() {
  local reply
  if [ -n "$ASSUME_YES" ]; then return 0; fi
  if ! { : </dev/tty; } 2>/dev/null; then return 1; fi
  printf '%s [Y/n] ' "$1" >/dev/tty
  read -r reply </dev/tty || return 1
  case "$reply" in [Nn]*) return 1 ;; *) return 0 ;; esac
}

# Sets OS (macos, linux, wsl, windows, or the kernel name), ARCH (x64, arm64, or the machine name), LIBC (gnu or musl)
# and WSL_VERSION (wsl only).
detect_system() {
  local kernel machine release out
  kernel="$(uname -s)"
  machine="$(uname -m)"
  WSL_VERSION=""
  case "$kernel" in
    Darwin)
      OS=macos
      # A terminal running under Rosetta reports x86_64 on Apple silicon; the native arm64 tools are the right ones.
      if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || true)" = 1 ]; then machine=arm64; fi
      ;;
    Linux)
      release="$(cat /proc/sys/kernel/osrelease 2>/dev/null || true)"
      case "$(printf '%s' "$release" | tr '[:upper:]' '[:lower:]')" in
        *microsoft*) OS=wsl ;;
        *) if [ -n "${WSL_DISTRO_NAME:-}" ]; then OS=wsl; else OS=linux; fi ;;
      esac
      if [ "$OS" = wsl ]; then
        # WSL1 kernels end in "-Microsoft"; WSL2 kernels say "microsoft-standard" (often "...-WSL2").
        case "$release" in *-Microsoft) WSL_VERSION=1 ;; *) WSL_VERSION=2 ;; esac
      fi
      ;;
    MINGW* | MSYS* | CYGWIN*) OS=windows ;;
    *) OS="$kernel" ;;
  esac
  case "$machine" in
    x86_64 | amd64) ARCH=x64 ;;
    arm64 | aarch64) ARCH=arm64 ;;
    *) ARCH="$machine" ;;
  esac
  LIBC=gnu
  if [ "$OS" = linux ] || [ "$OS" = wsl ]; then
    out="$(ldd --version 2>&1 || true)"
    case "$out" in *musl*) LIBC=musl ;; esac
  fi
}

os_release_name() {
  (. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-Linux}") || printf 'Linux'
}

describe_system() {
  local name arch="$ARCH"
  case "$OS" in
    macos)
      name="macOS $(sw_vers -productVersion 2>/dev/null || true)"
      if [ "$ARCH" = arm64 ]; then arch="Apple silicon"; elif [ "$ARCH" = x64 ]; then arch="Intel"; fi
      ;;
    linux) name="Linux, $(os_release_name)" ;;
    wsl) name="Windows, WSL$WSL_VERSION with $(os_release_name)" ;;
    windows) name="Windows, $(uname -s)" ;;
    *) name="$OS" ;;
  esac
  printf '%s (%s)\n' "${name% }" "$arch"
}

# Run a system package manager install with sudo when not root. Fails when there is no known manager or no sudo.
install_packages() {
  local sudo=""
  if [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null 2>&1 || return 1
    sudo=sudo
  fi
  if command -v apt-get >/dev/null 2>&1; then
    $sudo apt-get update -q && $sudo apt-get install -y -q "$@"
  elif command -v dnf >/dev/null 2>&1; then
    $sudo dnf install -y "$@"
  elif command -v pacman >/dev/null 2>&1; then
    $sudo pacman -S --needed --noconfirm "$@"
  elif command -v zypper >/dev/null 2>&1; then
    $sudo zypper --non-interactive install "$@"
  elif command -v apk >/dev/null 2>&1; then
    $sudo apk add "$@"
  else
    return 1
  fi
}

# git, curl and tar: everything else is downloaded with them.
ensure_base_tools() {
  local missing=() tool
  for tool in git curl tar; do
    # On a Mac without the command line tools, git is a stub that only offers to install them: run it to be sure.
    if [ "$tool" = git ]; then
      git --version >/dev/null 2>&1 || missing+=(git)
    elif ! command -v "$tool" >/dev/null 2>&1; then
      missing+=("$tool")
    fi
  done
  if [ ${#missing[@]} -eq 0 ]; then return 0; fi
  case "$OS" in
    macos)
      xcode-select --install >/dev/null 2>&1 || true  # Opens Apple's installer for git and the other developer tools.
      die "${missing[*]} is missing. Finish the Command Line Tools install that macOS opened, then run this again."
      ;;
    *)
      if ask "${missing[*]} is missing. Install it with your package manager (needs sudo)?" \
        && install_packages "${missing[@]}"; then
        for tool in "${missing[@]}"; do
          command -v "$tool" >/dev/null 2>&1 || die "$tool is still missing; install it, then run this again."
        done
      else
        die "Install ${missing[*]} with your package manager, then run this again."
      fi
      ;;
  esac
}

# Sets ROOT: this checkout when the script runs from one, otherwise a clone in --dir (default ~/L.E.O).
find_or_clone_checkout() {
  local here="" source="${BASH_SOURCE[0]:-}"
  if [ -n "$source" ] && [ -f "$source" ]; then here="$(cd "$(dirname "$source")" && pwd)"; fi
  if [ -n "$here" ] && [ -f "$here/setup.sh" ] && [ -f "$here/start.sh" ]; then
    ROOT="$here"
    return 0
  fi
  ROOT="${DIR:-${LEO_DIR:-$HOME/L.E.O}}"
  case "$ROOT" in /*) ;; *) ROOT="$PWD/$ROOT" ;; esac
  if [ -f "$ROOT/setup.sh" ] && [ -d "$ROOT/.git" ]; then
    say "Updating L.E.O. in $ROOT"
    git -C "$ROOT" pull --ff-only -q || warn "could not update $ROOT (local changes?); installing the version already there"
  elif [ -e "$ROOT" ] && [ -n "$(ls -A "$ROOT" 2>/dev/null)" ]; then
    die "$ROOT already exists and is not a L.E.O. checkout. Choose another folder with --dir PATH."
  else
    say "Downloading L.E.O. into $ROOT"
    git clone -q --branch "$BRANCH" "$REPO" "$ROOT"
  fi
}

use_local_tools() {
  local dir
  for dir in "$ROOT/.tools/node/bin" "$ROOT/.tools/bin"; do
    if [ -d "$dir" ]; then PATH="$dir:$PATH"; fi
  done
  export PATH
}

fetch() { curl -fsSL --retry 2 --connect-timeout 20 -o "$2" "$1"; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

verify() {
  [ "$(sha256_of "$1")" = "$2" ] || die "the download of $(basename "$1") is damaged (SHA-256 mismatch); run this again."
}

install_uv() {
  local target url
  case "$OS-$ARCH" in
    macos-arm64) target=aarch64-apple-darwin ;;
    macos-x64) target=x86_64-apple-darwin ;;
    linux-x64 | wsl-x64) target=x86_64-unknown-linux-musl ;;  # Static builds: they run on glibc and musl alike.
    linux-arm64 | wsl-arm64) target=aarch64-unknown-linux-musl ;;
    *) die "there is no uv download for $OS on $ARCH. Install uv (https://docs.astral.sh/uv/), then run this again." ;;
  esac
  url="https://github.com/astral-sh/uv/releases/latest/download/uv-$target.tar.gz"
  say "Installing uv into $ROOT/.tools/bin"
  fetch "$url" "$TMP/uv.tar.gz"
  fetch "$url.sha256" "$TMP/uv.tar.gz.sha256"
  verify "$TMP/uv.tar.gz" "$(cut -d' ' -f1 "$TMP/uv.tar.gz.sha256")"
  tar -xzf "$TMP/uv.tar.gz" -C "$TMP"
  mkdir -p "$ROOT/.tools/bin"
  mv -f "$TMP/uv-$target/uv" "$TMP/uv-$target/uvx" "$ROOT/.tools/bin/"
}

install_node() {
  local os line sum name version base="https://nodejs.org/dist/latest-v24.x"
  if [ "$LIBC" = musl ]; then
    die "Node.js has no official build for musl Linux (such as Alpine). Install Node.js $NODE_MIN or newer with your package manager, then run this again."
  fi
  case "$OS" in macos) os=darwin ;; *) os=linux ;; esac
  case "$ARCH" in x64 | arm64) ;; *) die "there is no Node.js download for $ARCH. Install Node.js 24 yourself, then run this again." ;; esac
  fetch "$base/SHASUMS256.txt" "$TMP/SHASUMS256.txt"
  line="$(grep -E "^[0-9a-f]{64}  node-v24\.[0-9]+\.[0-9]+-$os-$ARCH\.tar\.gz\$" "$TMP/SHASUMS256.txt" || true)"
  line="${line%%$'\n'*}"
  [ -n "$line" ] || die "could not find Node.js 24 for $os-$ARCH on nodejs.org."
  sum="${line%%  *}"
  name="${line#*  }"
  version="${name#node-}"
  say "Installing Node.js ${version%%-*} into $ROOT/.tools/node (only L.E.O. uses it)"
  fetch "$base/$name" "$TMP/$name"
  verify "$TMP/$name" "$sum"
  tar -xzf "$TMP/$name" -C "$TMP"
  mkdir -p "$ROOT/.tools"
  rm -rf "$ROOT/.tools/node"
  mv "$TMP/${name%.tar.gz}" "$ROOT/.tools/node"
}

node_ok() {
  command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 || return 1
  node -e 'const [a,b,c]=process.versions.node.split(".").map(Number); process.exit(a>22 || a===22 && (b>23 || b===23 && c>=4) ? 0 : 1)' \
    2>/dev/null
}

ensure_runtimes() {
  use_local_tools
  if uv --version >/dev/null 2>&1; then
    say "uv: $(uv --version) found"
  else
    install_uv
    use_local_tools
    uv --version >/dev/null 2>&1 || die "uv does not run after the install."
  fi
  if node_ok; then
    say "Node.js: $(node --version) found"
  else
    if command -v node >/dev/null 2>&1; then
      say "Node.js $(node --version 2>/dev/null || echo '?') is older than L.E.O. needs ($NODE_MIN); adding Node.js 24 for L.E.O. only"
    fi
    install_node
    use_local_tools
    if ! node_ok; then
      die "Node.js does not run after the install. It says: $(node --version 2>&1 || true)"
    fi
  fi
}

# Linux and WSL: Chromium needs system libraries that a fresh system may not have. Playwright knows the list (apt only).
ensure_browser_libraries() {
  local shell libs playwright="$ROOT/deploy/browser/node_modules/.bin/playwright"
  case "$OS" in linux | wsl) ;; *) return 0 ;; esac
  if [ "${LEO_BROWSER:-1}" = 0 ]; then return 0; fi
  shell="$(find "$ROOT/deploy/browser/runtime" -type f \( -name chrome-headless-shell -o -name headless_shell \) 2>/dev/null || true)"
  shell="${shell%%$'\n'*}"
  if [ -z "$shell" ] || [ ! -x "$playwright" ]; then return 0; fi  # Not installed: setup.sh already said why.
  libs="$(ldd "$shell" 2>/dev/null || true)"
  case "$libs" in *"not found"*) ;; *) return 0 ;; esac
  local later="cd $ROOT && sudo env \"PATH=\$PATH\" deploy/browser/node_modules/.bin/playwright install-deps chromium"
  if ! command -v apt-get >/dev/null 2>&1; then
    warn "the agent browser is missing system libraries (see: ldd $shell). Install them with your package manager; the rest of L.E.O. works without them."
  elif ask "The agent browser needs a few system libraries. Install them now (needs sudo)?"; then
    if [ "$(id -u)" -eq 0 ]; then
      "$playwright" install-deps chromium || warn "installing the browser libraries failed. Later: $later"
    else
      sudo env "PATH=$PATH" "$playwright" install-deps chromium || warn "installing the browser libraries failed. Later: $later"
    fi
  else
    warn "skipped the browser libraries; the Browser connector's tools fail until you run: $later"
  fi
}

# Sets CLI_NOTE when leocode is not yet reachable from a new terminal.
ensure_cli_on_path() {
  local bin
  CLI_NOTE=""
  bin="$(uv tool dir --bin 2>/dev/null)" || return 0
  case ":$PATH:" in *":$bin:"*) return 0 ;; esac
  if ask "Add $bin, where the leocode command is, to your shell's PATH?" && uv tool update-shell; then
    CLI_NOTE="Open a new terminal so the leocode command is found."
  else
    CLI_NOTE="leocode is in $bin, which is not on your PATH; use $ROOT/leocode instead."
  fi
}

print_summary() {
  local home_root="$ROOT"
  case "$ROOT" in "$HOME"/*) home_root="~/${ROOT#"$HOME"/}" ;; esac
  echo
  say "L.E.O. is installed in $ROOT"
  echo "    Start it:      cd $home_root && ./start.sh      then open http://localhost:8000"
  if [ "$OS" = wsl ]; then
    echo "    From Windows:  open ${WSL_DISTRO_NAME:-Ubuntu} from the Start menu and run the line above, or in PowerShell:"
    echo "                   wsl -d ${WSL_DISTRO_NAME:-Ubuntu} --exec bash -lc 'cd $home_root && ./start.sh'"
  fi
  echo "    Coding agent:  leocode, in your project folder (in a second terminal)"
  if [ -n "$CLI_NOTE" ]; then echo "    $CLI_NOTE"; fi
  echo
}

main() {
  ASSUME_YES=""
  START=""
  DIR=""
  local detect_only=""
  local with_extras=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir) [ $# -ge 2 ] || die "--dir needs a path"; DIR="$2"; shift 2 ;;
      --dir=*) DIR="${1#*=}"; shift ;;
      -y | --yes) ASSUME_YES=1; shift ;;
      --start) START=yes; shift ;;
      --no-start) START=no; shift ;;
      --with-extras) with_extras=1; shift ;;
      --detect) detect_only=1; shift ;;
      -h | --help) usage; return 0 ;;
      *) die "unknown option $1 (see --help)" ;;
    esac
  done

  detect_system
  if [ -n "$detect_only" ]; then
    printf '%s %s %s\n' "$OS" "$ARCH" "$(describe_system)"
    return 0
  fi
  say "Detected $(describe_system)"
  case "$OS" in
    macos | linux | wsl) ;;
    windows) die "on Windows, L.E.O. runs inside WSL2. Run this in PowerShell instead:
  irm $RAW/install.ps1 | iex" ;;
    *) die "$OS is not supported. L.E.O. runs on macOS, Linux, and Windows through WSL2." ;;
  esac
  if [ "$OS" = wsl ] && [ "$WSL_VERSION" = 1 ]; then
    # Found on a Windows machine: Node.js 24's Linux build stops with "Exec format error" under WSL1.
    die "L.E.O. needs WSL2, and this Linux runs on WSL1 (Node.js 24 cannot run there). Convert it in PowerShell:
  wsl --set-version ${WSL_DISTRO_NAME:-<name>} 2
then run the install again. Your files in Linux are kept."
  fi

  ensure_base_tools
  find_or_clone_checkout
  case "$OS-$ROOT" in
    wsl-/mnt/*) warn "$ROOT is on a Windows drive, which is slow from WSL. ~/L.E.O in your Linux home is much faster." ;;
  esac
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT

  ensure_runtimes
  LEO_INSTALLING=1 LEO_EXTRAS="${with_extras:+now}" "$ROOT/setup.sh"  # So setup.sh does not hand back to this script.
  if [ -n "$with_extras" ]; then ensure_browser_libraries; fi
  ensure_cli_on_path
  print_summary

  if [ "$START" = no ]; then return 0; fi
  if [ "$START" = yes ] || ask "Start L.E.O. now?"; then
    rm -rf "$TMP"
    trap - EXIT
    say "Starting L.E.O. (Ctrl+C stops it)"
    # Piped from curl, this script's input is the download: give start.sh the terminal instead.
    if { : </dev/tty; } 2>/dev/null; then exec "$ROOT/start.sh" </dev/tty; else exec "$ROOT/start.sh"; fi
  fi
}

# Last line on purpose: a download cut short by `curl | bash` defines functions but runs nothing.
main "$@"
