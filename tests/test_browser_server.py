"""deploy/browser/server.js's own options, without starting Chromium: where it listens, which Host headers it accepts,
and how it reads the proxy. start.sh passes none of the Docker options, so its defaults must stay exactly as before.

Runs when deploy/browser/install.sh has installed the pinned Playwright MCP (node_modules) and Node.js 20+ is on PATH.
The browser itself (the proxy actually used, pages refused) is covered by tests/test_browser_live.py and
tests/test_browser_docker.py.
"""
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parents[1]
BROWSER_DIR = ROOT / 'deploy/browser'
INITIALIZE = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
              'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'probe', 'version': '1'}}}
HEADERS = {'Accept': 'application/json, text/event-stream'}


def node_version():
    node = shutil.which('node')
    if not node:
        return 0
    out = subprocess.run([node, '--version'], capture_output=True, text=True).stdout.strip()
    try:
        return int(out.lstrip('v').split('.')[0])
    except ValueError:
        return 0


pytestmark = pytest.mark.skipif(not (BROWSER_DIR / 'node_modules' / '@playwright' / 'mcp').is_dir() or node_version() < 20,
                                reason='needs deploy/browser/install.sh and Node.js 20+')


def free_port(host='127.0.0.1'):
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    with socket.socket(family) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def start(tmp_path, port, proxy='8932', env=None, secret=None):
    """server.js as run.sh starts it; returns (process, secret)."""
    secret = secret or secrets.token_hex(32)
    environment = {'PATH': '/usr/bin:/bin:' + str(Path(shutil.which('node')).parent), 'LEO_BROWSER_SECRET': secret, **(env or {})}
    process = subprocess.Popen(['node', str(BROWSER_DIR / 'server.js'), str(port), proxy, str(tmp_path)], cwd=tmp_path,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment)
    return process, secret


def wait_listening(process):
    line = process.stdout.readline()
    if not line:
        pytest.fail(f'server.js exited with {process.wait()}: {process.stderr.read()[-2000:]}')
    return line.strip()


@pytest.fixture
def running(tmp_path):
    started = []

    def run(port, **kwargs):
        process, secret = start(tmp_path, port, **kwargs)
        started.append(process)
        return wait_listening(process), secret

    yield run
    for process in started:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def post(url, host=None, origin=None):
    headers = dict(HEADERS)
    if host:
        headers['Host'] = host
    if origin:
        headers['Origin'] = origin
    return httpx.post(url, json=INITIALIZE, headers=headers, timeout=10, trust_env=False)


def test_defaults_are_start_sh_s(running):
    """No Docker option: 127.0.0.1 only, loopback Host headers only; a container's name is refused."""
    port = free_port()
    line, secret = running(port)
    assert line == f'Agent browser: listening on 127.0.0.1:{port}'
    url = f'http://127.0.0.1:{port}/{secret}/mcp'
    answer = post(url)
    assert answer.status_code == 200 and 'mcp-session-id' in answer.headers, answer.text[:300]
    assert post(url, host=f'localhost:{port}').status_code == 200
    assert post(url, host=f'browser:{port}').status_code == 403
    assert post(url, origin='http://127.0.0.1').status_code == 403


def test_allowed_hosts_add_a_name_and_keep_every_other_rule(running):
    port = free_port()
    _, secret = running(port, env={'LEO_BROWSER_ALLOWED_HOSTS': f'browser:{port}, Other.Example:{port}'})
    url = f'http://127.0.0.1:{port}/{secret}/mcp'
    assert post(url, host=f'browser:{port}').status_code == 200
    assert post(url, host=f'other.example:{port}').status_code == 200
    assert post(url, host=f'127.0.0.1:{port}').status_code == 200
    assert post(url, host=f'browser:{port + 1}').status_code == 403
    assert post(url, host=f'evil.example:{port}').status_code == 403
    # The no-Origin rule stays: a web page never gets a session, whatever its Host.
    assert post(url, host=f'browser:{port}', origin=f'http://browser:{port}').status_code == 403
    assert post(f'http://127.0.0.1:{port}/{secrets.token_hex(32)}/mcp', host=f'browser:{port}').status_code == 404


def test_bind_moves_the_listener(running):
    try:
        port = free_port('::1')
    except OSError:
        pytest.skip('no IPv6 loopback')
    line, secret = running(port, env={'LEO_BROWSER_BIND': '::1', 'LEO_BROWSER_ALLOWED_HOSTS': f'[::1]:{port}'})
    assert line == f'Agent browser: listening on ::1:{port}'
    assert post(f'http://[::1]:{port}/{secret}/mcp').status_code == 200
    with pytest.raises(httpx.ConnectError):
        post(f'http://127.0.0.1:{port}/{secret}/mcp')


def test_proxy_may_be_an_address(running):
    port = free_port()
    line, secret = running(port, proxy='http://browser-egress:3128')
    assert line == f'Agent browser: listening on 127.0.0.1:{port}'
    assert post(f'http://127.0.0.1:{port}/{secret}/mcp').status_code == 200


@pytest.mark.parametrize('proxy, env', [
    ('https://browser-egress:3128', {}),
    ('http://user:pw@browser-egress:3128', {}),
    ('http://browser-egress:3128/', {}),
    ('http://browser-egress', {}),
    ('http://browser-egress:0', {}),
    ('http://Browser-Egress:3128', {}),
    ('http://browser-egress:3128,EXCLUDE *', {}),
    ('socks5://browser-egress:1080', {}),
    ('0', {}),
    ('8932', {'LEO_BROWSER_BIND': 'localhost'}),
    ('8932', {'LEO_BROWSER_BIND': 'browser'}),
    ('8932', {'LEO_BROWSER_ALLOWED_HOSTS': 'browser'}),
    ('8932', {'LEO_BROWSER_ALLOWED_HOSTS': 'browser:8931 evil:1'}),
    ('8932', {'LEO_BROWSER_ALLOWED_HOSTS': '*'}),
])
def test_bad_options_stop_it_before_listening(tmp_path, proxy, env):
    process, secret = start(tmp_path, free_port(), proxy=proxy, env=env)
    out, err = process.communicate(timeout=20)
    assert process.returncode == 2, (out, err)
    assert secret not in out + err


def test_secret_is_never_printed(tmp_path):
    port = free_port()
    process, secret = start(tmp_path, port, proxy='http://browser-egress:3128', env={'LEO_BROWSER_ALLOWED_HOSTS': f'browser:{port}'})
    try:
        wait_listening(process)
        url = f'http://127.0.0.1:{port}/{secret}/mcp'
        assert post(url, host=f'browser:{port}').status_code == 200
        httpx.post(url, content=b'{not json', headers={**HEADERS, 'Content-Type': 'application/json'}, timeout=10, trust_env=False)
    finally:
        process.terminate()
        out, err = process.communicate(timeout=10)
    assert secret not in out + err
