"""Check the personal launcher's shell helpers against real local listeners."""
import json
import os
import re
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
LIB = ROOT / 'deploy/lib.sh'


def run(fn, port):
    return subprocess.run(['bash', '-c', f'source "{LIB}" && {fn} {port}'], capture_output=True).returncode


def serve(body, content_type, path='/config'):
    """Start a throwaway HTTP server on a free port that answers GET path with body (404 elsewhere); return (server, port)."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split('?')[0] != path:
                self.send_error(404)
                return
            data = body.encode()
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


@pytest.fixture
def http_server():
    servers = []

    def start(body, content_type):
        server, port = serve(body, content_type)
        servers.append(server)
        return port

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_searxng_answers_accepts_a_searxng_config(http_server):
    port = http_server('{"engines": []}', 'application/json')
    assert run('searxng_answers', port) == 0


def test_searxng_answers_rejects_a_non_searxng_server(http_server):
    port = http_server('<html>hello</html>', 'text/html')
    assert run('searxng_answers', port) != 0


def test_searxng_answers_rejects_json_without_engines(http_server):
    port = http_server('{"results": []}', 'application/json')
    assert run('searxng_answers', port) != 0


def test_port_busy_detects_a_non_http_listener():
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    sock.listen()
    port = sock.getsockname()[1]
    try:
        assert run('port_busy', port) == 0
    finally:
        sock.close()
    assert run('port_busy', port) != 0


def test_launcher_scripts_parse():
    for script in ('install.sh', 'setup.sh', 'start.sh', 'deploy/lib.sh', 'deploy/searxng/install.sh', 'deploy/browser/install.sh',
                   'deploy/browser/run.sh'):
        assert subprocess.run(['bash', '-n', script], cwd=ROOT).returncode == 0, script


class FakeMCP(BaseHTTPRequestHandler):
    """Answers POST /mcp initialize like Playwright MCP (with a session id) and records the DELETE that ends it."""
    deleted = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path != '/mcp' or body.get('method') != 'initialize':
            self.send_error(404)
            return
        data = json.dumps({'jsonrpc': '2.0', 'id': body['id'], 'result': {'protocolVersion': '2025-06-18', 'capabilities': {},
                                                                         'serverInfo': {'name': 'Playwright', 'version': '0.0.86'}}}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Mcp-Session-Id', 'session-1')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_DELETE(self):
        FakeMCP.deleted.append(self.headers.get('Mcp-Session-Id'))
        self.send_response(200)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


def test_browser_answers_accepts_an_mcp_server_and_ends_its_session():
    server = HTTPServer(('127.0.0.1', 0), FakeMCP)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeMCP.deleted.clear()
    try:
        assert run('browser_answers', f'http://127.0.0.1:{server.server_address[1]}/mcp') == 0
    finally:
        server.shutdown()
        server.server_close()
    assert FakeMCP.deleted == ['session-1']


def test_browser_answers_rejects_another_server(http_server):
    port = http_server('<html>hello</html>', 'text/html')
    assert run('browser_answers', f'http://127.0.0.1:{port}/mcp') != 0


def test_browser_answers_rejects_nothing_listening():
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    assert run('browser_answers', f'http://127.0.0.1:{port}/mcp') != 0


def test_browser_installed_needs_playwright_mcp(tmp_path):
    assert subprocess.run(['bash', '-c', f'source "{LIB}" && browser_installed "{tmp_path}"']).returncode != 0


def random_hex(tmp_path, tools, size=32):
    """Run random_hex SIZE with only `tools` (name -> path, or a script body) on PATH, as on a system without openssl."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    for name, target in tools.items():
        if target.startswith('#!'):
            (bin_dir / name).write_text(target)
            (bin_dir / name).chmod(0o755)
        else:
            (bin_dir / name).symlink_to(target)
    bash = subprocess.run(['bash', '-c', 'command -v bash'], capture_output=True, text=True).stdout.strip()
    return subprocess.run([bash, '-c', f'set -euo pipefail; source "{LIB}"; random_hex {size}'], capture_output=True, text=True,
                          env={'PATH': str(bin_dir)})


def which(name):
    return subprocess.run(['bash', '-c', f'command -v {name}'], capture_output=True, text=True).stdout.strip()


def test_random_hex_uses_openssl():
    out = subprocess.run(['bash', '-c', f'source "{LIB}" && random_hex 32 && random_hex 24'], capture_output=True, text=True)
    first, second = out.stdout.split()
    assert out.returncode == 0 and re.fullmatch('[0-9a-f]{64}', first) and re.fullmatch('[0-9a-f]{48}', second)


def test_random_hex_without_openssl_reads_urandom(tmp_path):
    out = random_hex(tmp_path, {'od': which('od'), 'tr': which('tr')})
    assert out.returncode == 0 and re.fullmatch('[0-9a-f]{64}\n', out.stdout), out


def test_random_hex_ignores_a_broken_openssl(tmp_path):
    out = random_hex(tmp_path, {'openssl': '#!/bin/sh\necho not-hex\n', 'od': which('od'), 'tr': which('tr')}, size=24)
    assert out.returncode == 0 and re.fullmatch('[0-9a-f]{48}\n', out.stdout), out


def test_random_hex_fails_without_any_source(tmp_path):
    out = random_hex(tmp_path, {})
    assert out.returncode != 0 and out.stdout == ''


def test_start_sh_never_calls_openssl_directly():
    """A missing openssl must not stop the launcher under set -e: secrets come from random_hex, which has a fallback."""
    start = (ROOT / 'start.sh').read_text()
    assert 'openssl' not in start and start.count('random_hex') >= 2


def test_start_sh_keeps_the_docker_only_browser_options_out():
    """server.js's LEO_BROWSER_BIND and LEO_BROWSER_ALLOWED_HOSTS exist for Docker: start.sh runs the browser without
    them, so a value left in the user's shell cannot move the personal browser off 127.0.0.1."""
    text = (ROOT / 'start.sh').read_text()
    launch = re.search(r'^\s*(env (?:-u \w+ )+)LEO_BROWSER_SECRET="\$browser_secret" \\\n\s*deploy/browser/run\.sh ', text, re.M)
    assert launch, 'start.sh must start deploy/browser/run.sh through `env -u ...`'
    prefix = launch.group(1).split()
    assert {'LEO_BROWSER_BIND', 'LEO_BROWSER_ALLOWED_HOSTS'} <= set(prefix[2::2])
    shown = subprocess.run([*prefix, 'sh', '-c', 'echo "${LEO_BROWSER_BIND-unset} ${LEO_BROWSER_ALLOWED_HOSTS-unset}"'],
                           capture_output=True, text=True, check=True,
                           env={**os.environ, 'LEO_BROWSER_BIND': '0.0.0.0', 'LEO_BROWSER_ALLOWED_HOSTS': 'evil:8931'}).stdout
    assert shown.split() == ['unset', 'unset']


INSTALL = ROOT / 'install.sh'


def detect(tmp_path, kernel, machine, env=None):
    """Run install.sh --detect with a fake uname reporting KERNEL and MACHINE; return (exit code, stdout, stderr)."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    uname = bin_dir / 'uname'
    uname.write_text(f'#!/bin/sh\ncase "$1" in -s) echo {kernel} ;; -m) echo {machine} ;; *) echo {kernel} ;; esac\n')
    uname.chmod(0o755)
    out = subprocess.run(['bash', str(INSTALL), '--detect'], capture_output=True, text=True,
                         env={'PATH': f'{bin_dir}:/usr/bin:/bin', 'HOME': str(tmp_path), **(env or {})})
    return out.returncode, out.stdout, out.stderr


@pytest.mark.parametrize('kernel, machine, expected', [
    ('Darwin', 'arm64', 'macos arm64'),
    ('Darwin', 'x86_64', 'macos'),  # x64, or arm64 when this Mac runs the test under Rosetta
    ('Linux', 'x86_64', 'linux x64'),
    ('Linux', 'aarch64', 'linux arm64'),
    ('MINGW64_NT-10.0-26100', 'x86_64', 'windows x64'),
    ('MSYS_NT-10.0', 'x86_64', 'windows x64'),
    ('CYGWIN_NT-10.0', 'x86_64', 'windows x64'),
])
def test_install_detects_the_system(tmp_path, kernel, machine, expected):
    code, out, err = detect(tmp_path, kernel, machine)
    assert code == 0 and out.startswith(expected), (out, err)


def test_install_detects_wsl(tmp_path):
    code, out, _ = detect(tmp_path, 'Linux', 'x86_64', {'WSL_DISTRO_NAME': 'Ubuntu'})
    assert code == 0 and out.startswith('wsl x64') and 'Windows, WSL2' in out


def test_install_sends_git_bash_to_powershell(tmp_path):
    """Git Bash or MSYS on Windows cannot run L.E.O.: the installer points to install.ps1 (WSL2) and installs nothing."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    (bin_dir / 'uname').write_text('#!/bin/sh\ncase "$1" in -m) echo x86_64 ;; *) echo MINGW64_NT-10.0 ;; esac\n')
    (bin_dir / 'uname').chmod(0o755)
    out = subprocess.run(['bash', str(INSTALL), '--no-start'], capture_output=True, text=True,
                         env={'PATH': f'{bin_dir}:/usr/bin:/bin', 'HOME': str(tmp_path)})
    assert out.returncode != 0 and 'install.ps1 | iex' in out.stderr
    assert not (tmp_path / 'L.E.O').exists()


def test_install_rejects_unknown_options():
    out = subprocess.run(['bash', str(INSTALL), '--bogus'], capture_output=True, text=True)
    assert out.returncode != 0 and 'unknown option --bogus' in out.stderr


def test_install_runs_main_only_on_its_last_line():
    """Piped from curl, a download cut short must run nothing: the only top-level command is the final main call."""
    lines = [line for line in INSTALL.read_text().splitlines() if line.strip()]
    assert lines[-1] == 'main "$@"'


def test_use_local_tools_puts_downloaded_tools_first(tmp_path):
    (tmp_path / '.tools/bin').mkdir(parents=True)
    (tmp_path / '.tools/node/bin').mkdir(parents=True)
    out = subprocess.run(['bash', '-c', f'set -euo pipefail; source "{LIB}"; PATH=/usr/bin; use_local_tools "{tmp_path}"; echo "$PATH"'],
                         capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == f'{tmp_path}/.tools/bin:{tmp_path}/.tools/node/bin:/usr/bin', out


def test_use_local_tools_without_tools_keeps_path(tmp_path):
    out = subprocess.run(['bash', '-c', f'set -euo pipefail; source "{LIB}"; PATH=/usr/bin; use_local_tools "{tmp_path}"; echo "$PATH"'],
                         capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == '/usr/bin', out


def test_setup_without_tools_called_by_install_stops_instead_of_looping():
    """install.sh sets LEO_INSTALLING when it runs setup.sh: if the tools are still missing then, setup.sh must fail
    with a message, not hand back to install.sh again."""
    if (ROOT / '.tools').exists():
        pytest.skip('this checkout has downloaded tools in .tools/')
    out = subprocess.run(['bash', str(ROOT / 'setup.sh')], capture_output=True, text=True,
                         env={'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LEO_INSTALLING': '1'})
    assert out.returncode == 1 and 'needs uv and Node.js' in out.stderr, out


def _workspace_after(tmp_path, args=(), env_dir=None):
    """Run start.sh's workspace lines alone in tmp_path; return the chosen LEO_DATA_DIR."""
    text = (ROOT / 'start.sh').read_text()
    start = text.index('LAST_WORKSPACE_FILE=')
    end = text.index('\n', text.index('>"$LAST_WORKSPACE_FILE"'))
    script = text[start:end] + '\necho "$LEO_DATA_DIR"\n'
    env = {k: v for k, v in os.environ.items() if k != 'LEO_DATA_DIR'}
    if env_dir:
        env['LEO_DATA_DIR'] = env_dir
    out = subprocess.run(['bash', '-c', script, 'start.sh', *args], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_start_sh_remembers_the_last_workspace(tmp_path):
    assert _workspace_after(tmp_path) == '.leo'
    assert _workspace_after(tmp_path, args=['.leo-fresh']) == '.leo-fresh'
    assert _workspace_after(tmp_path) == '.leo-fresh'
    assert _workspace_after(tmp_path, env_dir='.leo-other') == '.leo-other'
    assert _workspace_after(tmp_path) == '.leo-other'
