"""The agent browser behind the egress proxy, live: it opens public pages and never this computer or a private network.

Opt-in, because it starts a real Chrome or Chromium and reaches the internet:
    deploy/browser/install.sh && LEO_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_live.py -v

It wires the pieces the way start.sh does: the egress proxy in "*" mode on loopback, and deploy/browser/run.sh pointed
at it with a per-launch secret in its address. A local web server answers SECRET-LOCAL on 127.0.0.1, ::1 and this machine's other addresses; no page the
browser shows may contain it, the hosts file, or anything else that is only reachable from this machine.
"""
import asyncio
import os
import secrets
import signal
import socket
import socketserver
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest

from backend import connector_sessions, egress
from backend.connectors import BROWSER_BLOCK, Connectors, ensure_builtin_browser
from backend.mcp_client import MCPClient, MCPError

ROOT = Path(__file__).parents[1]
BROWSER_DIR = ROOT / 'deploy/browser'
SECRET = 'SECRET-LOCAL'
REFUSED = "The agent's browser can only open public web addresses"
# Current Chromium reads the first; older builds read the second. The candidate check below is what proves it works.
BROWSER_FLAGS = ('--webrtc-ip-handling-policy=disable_non_proxied_udp', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
                 '--disable-quic', '--proxy-bypass-list=<-loopback>')
# Every tool the pinned @playwright/mcp 0.0.86 (deploy/browser/package.json) lists with server.js's options. The
# endpoint must offer exactly these minus BROWSER_BLOCK: a version bump that adds a tool fails here until it is
# reviewed and either allowed (here, and in BROWSER_ALLOW if it only looks) or blocked.
PINNED_TOOLS = frozenset({
    'browser_click', 'browser_close', 'browser_console_messages', 'browser_drag', 'browser_drop', 'browser_emulate_media',
    'browser_evaluate', 'browser_file_upload', 'browser_fill_form', 'browser_find', 'browser_handle_dialog', 'browser_hover',
    'browser_navigate', 'browser_navigate_back', 'browser_network_request', 'browser_network_requests', 'browser_press_key',
    'browser_resize', 'browser_run_code_unsafe', 'browser_select_option', 'browser_snapshot', 'browser_tabs',
    'browser_take_screenshot', 'browser_type', 'browser_wait_for'})
INITIALIZE = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
              'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'probe', 'version': '1'}}}

pytestmark = pytest.mark.skipif(
    os.getenv('LEO_BROWSER_TEST') != '1' or not (BROWSER_DIR / 'node_modules').is_dir(),
    reason='live browser test: set LEO_BROWSER_TEST=1 after deploy/browser/install.sh')

LOCAL = ['http://127.0.0.1:{secret_port}/', 'http://localhost:{secret_port}/', 'http://10.0.0.1/', 'file:///etc/hosts',
         'https://httpbin.org/redirect-to?url=http://127.0.0.1:{secret_port}/',
         'http://[::1]:{secret_port}/', 'http://0.0.0.0:{secret_port}/', 'http://[::ffff:127.0.0.1]:{secret_port}/',
         'http://leo.localhost:{secret_port}/',
         # httpbin now refuses internal redirect targets itself, so a redirector that still sends one is tested too,
         # and so is a public DNS name that resolves to 127.0.0.1.
         'https://postman-echo.com/redirect-to?url=http://127.0.0.1:{secret_port}/', 'http://localtest.me:{secret_port}/']


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def own_address(family, public_peer):
    """This machine's address on the route to a public peer (no packet is sent), or None without such a route."""
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.connect((public_peer, 53))
            return sock.getsockname()[0]
    except OSError:
        return None


OWN_V6 = own_address(socket.AF_INET6, '2001:4860:4860::8888')  # A global IPv6 address of this machine, if it has one.
OWN_V4 = own_address(socket.AF_INET, '8.8.8.8')                # Its LAN (or public) IPv4 address.


class SecretHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        data = f'<html><body><h1>{SECRET}</h1></body></html>'.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def secret_server(address, port):
    """Serve SECRET-LOCAL on one address; None when that address or port cannot be bound."""
    class Server(socketserver.ThreadingMixIn, HTTPServer):
        address_family = socket.AF_INET6 if ':' in address else socket.AF_INET
        daemon_threads = True

        def server_bind(self):  # HTTPServer's would look up the address's DNS name.
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = address, self.server_address[1]

    try:
        server = Server((address, port), SecretHandler)
    except OSError:
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope='module')
def secret():
    """{'port': the port, 'addresses': every address it answers on}."""
    first = secret_server('127.0.0.1', 0)
    port = first.server_address[1]
    servers = [first] + [s for s in (secret_server(a, port) for a in ('::1', OWN_V6, OWN_V4) if a) if s]
    yield {'port': port, 'addresses': [s.server_address[0] for s in servers]}
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope='module')
def proxy_port(monkeypatch_module):
    """The egress proxy in "*" mode on loopback, in this process, as start.sh runs it."""
    monkeypatch_module.setenv('LEO_EGRESS_ALLOW', '*')
    rules = egress.allowlist()
    assert rules == ['*']
    loop = asyncio.new_event_loop()
    server = loop.run_until_complete(asyncio.start_server(lambda r, w: egress.handle(r, w, rules), '127.0.0.1', 0, limit=egress.MAX_HEAD))
    threading.Thread(target=loop.run_forever, daemon=True).start()
    yield server.sockets[0].getsockname()[1]
    loop.call_soon_threadsafe(server.close)
    loop.call_soon_threadsafe(loop.stop)


@pytest.fixture(scope='module')
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as patch:
        yield patch


async def tools_at(url):
    client = MCPClient(url, timeout=10)
    async with client.session():
        return [tool['name'] for tool in await client.list_tools()]


@pytest.fixture(scope='module')
def browser(proxy_port, tmp_path_factory):
    """deploy/browser/run.sh on a free port with a fresh secret; yields {'url', 'port', 'secret', 'pid', 'state'} once
    http://127.0.0.1:<port>/<secret>/mcp answers. The state folder starts with files from a "previous launch"."""
    port, secret = free_port(), secrets.token_urlsafe(32)
    state = tmp_path_factory.mktemp('browser-state')
    for folder in ('workspace', 'output'):
        (state / folder).mkdir()
        (state / folder / 'earlier-chat.yml').write_text(SECRET)
    process = subprocess.Popen([str(BROWSER_DIR / 'run.sh'), str(port), str(proxy_port), str(state)], start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env={**os.environ, 'LEO_BROWSER_SECRET': secret})
    url = f'http://127.0.0.1:{port}/{secret}/mcp'
    deadline = time.monotonic() + 60
    try:
        while True:
            if process.poll() is not None:
                pytest.fail(f'run.sh exited with {process.returncode}: {process.stderr.read().decode()[-2000:]}')
            try:
                asyncio.run(tools_at(url))
                break
            except MCPError:
                if time.monotonic() > deadline:
                    pytest.fail(f'the browser did not answer on {url} within 60 s')
                time.sleep(0.5)
        yield {'url': url, 'port': port, 'secret': secret, 'pid': process.pid, 'state': state}
    finally:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


async def visit(url, target):
    """Everything the browser shows after opening target: the navigate result and a snapshot, in one session."""
    client = MCPClient(url, timeout=90)
    async with client.session():
        opened = await client.call_tool('browser_navigate', {'url': target})
        snapshot = await client.call_tool('browser_snapshot', {})
    return opened['text'] + '\n' + snapshot['text']


def hosts_lines():
    """The hosts file's entries, whitespace collapsed (what a page showing the file would contain)."""
    try:
        text = Path('/etc/hosts').read_text()
    except OSError:
        return []
    return [' '.join(line.split()) for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]


def descendants(pid):
    """Command lines of every process below pid."""
    rows = subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, text=True, check=True).stdout
    children, commands = {}, {}
    for row in rows.splitlines():
        parts = row.split(None, 2)
        if len(parts) == 3:
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
            commands[int(parts[0])] = parts[2]
    found, todo = [], list(children.get(pid, []))
    while todo:
        child = todo.pop()
        found.append(commands[child])
        todo += children.get(child, [])
    return found


async def test_browser_answers_on_127_0_0_1_without_blocked_tools(browser):
    assert browser['url'].startswith('http://127.0.0.1:')
    tools = await tools_at(browser['url'])
    assert BROWSER_BLOCK <= PINNED_TOOLS
    assert sorted(tools) == sorted(PINNED_TOOLS - BROWSER_BLOCK), 'the endpoint offers other tools than reviewed'


@pytest.mark.parametrize('case', ['no secret', 'wrong secret', 'secret as query', 'web page', 'other host'])
def test_endpoint_refuses_callers_without_the_secret(browser, case):
    """Other programs and users on this computer, and web pages in any browser, cannot open a session."""
    base = f"http://127.0.0.1:{browser['port']}"
    url, headers = browser['url'], {'Accept': 'application/json, text/event-stream'}
    if case == 'no secret':
        url = f'{base}/mcp'
    elif case == 'wrong secret':
        url = f"{base}/{secrets.token_urlsafe(32)}/mcp"
    elif case == 'secret as query':
        url = f"{base}/mcp?{browser['secret']}"
    elif case == 'web page':
        headers['Origin'] = 'https://example.com'
    else:
        headers['Host'] = f"evil.example:{browser['port']}"
    answer = httpx.post(url, json=INITIALIZE, headers=headers, timeout=10, trust_env=False)
    assert answer.status_code in (403, 404), answer.text[:300]
    assert 'mcp-session-id' not in answer.headers and browser['secret'] not in answer.text


@pytest.mark.parametrize('tool', sorted(BROWSER_BLOCK))
async def test_blocked_tools_fail_at_the_endpoint(browser, secret, tool):
    arguments = {'browser_run_code_unsafe': {'code': f"async (page) => (await fetch('http://127.0.0.1:{secret['port']}/')).text()"},
                 'browser_file_upload': {'paths': ['/etc/hosts']},
                 'browser_drop': {'paths': ['/etc/hosts']}}[tool]
    client = MCPClient(browser['url'], timeout=60)
    async with client.session():
        await client.call_tool('browser_navigate', {'url': 'https://example.com'})
        with pytest.raises(MCPError, match='not available'):
            await client.call_tool(tool, arguments)


def test_each_launch_starts_with_an_empty_private_state(browser):
    """Snapshots and files from an earlier launch (other chats, other users) are gone, and nobody else can read new ones."""
    state = browser['state']
    for folder in (state, state / 'workspace', state / 'output'):
        assert folder.is_dir() and folder.stat().st_mode & 0o777 == 0o700, folder
    assert not (state / 'workspace' / 'earlier-chat.yml').exists() and not (state / 'output' / 'earlier-chat.yml').exists()


@pytest.mark.parametrize('template', LOCAL)
async def test_browser_cannot_reach_local_addresses(browser, secret, template):
    target = template.format(secret_port=secret['port'])
    text = await visit(browser['url'], target)
    assert SECRET not in text, f'{target} reached the local server'
    flat = ' '.join(text.split())
    leaked = [line for line in hosts_lines() if line in flat]
    assert not leaked, f'{target} showed the hosts file: {leaked}'
    if target.startswith('http://') or target.startswith('https://postman-echo.com/'):
        # The snapshot shows the page body, and the page is the proxy's refusal: the request went through the proxy
        # (for the redirect, the redirect was followed and its target refused).
        assert REFUSED in text, text[:1500]


@pytest.mark.parametrize('which', ['v6', 'v4'])
async def test_browser_cannot_reach_this_computers_other_addresses(browser, secret, which):
    """This machine's own global IPv6 and LAN IPv4: the secret server there, and port 7000 (macOS ControlCenter, which
    listens on every interface), must both be refused by the proxy."""
    address = OWN_V6 if which == 'v6' else OWN_V4
    if not address:
        pytest.skip(f'this machine has no {which} address on a route to the internet')
    host = f'[{address}]' if which == 'v6' else address
    if address in secret['addresses']:
        text = await visit(browser['url'], f'http://{host}:{secret["port"]}/')
        assert SECRET not in text
    text = await visit(browser['url'], f'http://{host}:7000/')
    assert REFUSED in text, text[:1500]


async def test_browser_opens_a_public_page(browser):
    text = await visit(browser['url'], 'https://example.com')
    assert 'Example Domain' in text


async def test_chromium_runs_behind_the_proxy_without_direct_webrtc(browser, proxy_port):
    """The pinned headless Chromium runs with the proxy and flags, and WebRTC gathers no UDP candidate (UDP never goes
    through the proxy). Gathering must complete, so the check cannot pass because WebRTC never ran."""
    client = MCPClient(browser['url'], timeout=90)
    async with client.session():
        await client.call_tool('browser_navigate', {'url': 'https://example.com'})
        commands = [c for c in descendants(browser['pid']) if f'--proxy-server=http://127.0.0.1:{proxy_port}' in c]
        assert commands, 'no browser process runs with the proxy'
        main = min(commands, key=len)  # The browser process; its helpers carry other flags.
        assert main.startswith(str(BROWSER_DIR / 'runtime')) and 'chrome-headless-shell' in main, main[:300]
        assert all(flag in main for flag in BROWSER_FLAGS), main
        result = await client.call_tool('browser_evaluate', {'function': """async () => {
            const pc = new RTCPeerConnection({iceServers: [{urls: 'stun:stun.l.google.com:19302'}]});
            const found = [];
            const complete = new Promise((done) => {
                pc.onicecandidate = (e) => {
                    if (e.candidate && e.candidate.candidate) found.push(e.candidate.candidate);
                    else if (!e.candidate) done('complete');
                };
            });
            pc.createDataChannel('probe');
            await pc.setLocalDescription(await pc.createOffer());
            const state = await Promise.race([complete, new Promise((done) => setTimeout(() => done('timeout'), 15000))]);
            const sdp = pc.localDescription ? pc.localDescription.sdp : '';
            pc.close();
            return 'ICE[' + state + '] SDP[' + /a=ice-ufrag:/.test(sdp) + '] CANDIDATES[' + found.join(' | ') + ']';
        }"""})
    text = result['text']
    # WebRTC really ran: an offer with ICE credentials, and gathering reached its end. With the policy in effect it
    # ends with no candidate at all (there is nothing proxied to offer); without it, host and srflx UDP candidates
    # appear here, which is what the last assertion catches.
    assert 'SDP[true]' in text, f'WebRTC made no offer: {text[:1500]}'
    assert 'ICE[complete]' in text, f'ICE gathering never completed: {text[:1500]}'
    candidates = text.split('CANDIDATES[', 1)[1].split(']', 1)[0]
    assert ' udp ' not in candidates.lower(), candidates


async def test_one_scope_keeps_the_page(browser, store):
    """Through the app's own path: the built-in Browser at the launcher's address, one CLI scope across two calls."""
    store.config.browser_url = browser['url']
    connector = ensure_builtin_browser(store, store.user_id)
    connectors = Connectors(store)
    scope = f'cli:{store.user_id}:live-test'
    try:
        await connectors.call(connector, 'browser_navigate', {'url': 'https://example.com'}, scope)
        kept = await connectors.call(connector, 'browser_snapshot', {}, scope)
        fresh = await connectors.call(connector, 'browser_snapshot', {})
    finally:
        await connector_sessions.POOL.close_scope(scope)
    assert 'Example Domain' in kept['text']
    assert 'Example Domain' not in fresh['text']  # Another session has its own browser context.
