"""deploy/browser/relay.js, the TCP relay between the API/worker and the agent browser in Docker (compose.browser.yaml):
it listens only at the address its listen name resolves to, passes bytes (the Host header included) unchanged, and
refuses bad arguments. The Docker networks around it are covered by tests/test_browser_docker.py."""
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

RELAY = Path(__file__).parents[1] / 'deploy/browser/relay.js'

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='needs Node.js')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        data = f'{self.path} {self.headers["Host"]}'.encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def upstream():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def relay(upstream):
    port = free_port()
    process = subprocess.Popen(['node', str(RELAY), f'localhost:{port}', f'localhost:{upstream}'],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = process.stdout.readline()
    if not line:
        pytest.fail(f'relay.js exited with {process.wait()}: {process.stderr.read()}')
    yield port, line.strip()
    process.terminate()
    process.wait(timeout=10)


def test_relay_passes_requests_and_their_host_header_unchanged(relay):
    port, line = relay
    assert line.startswith(f'Browser relay: 127.0.0.1:{port} -> localhost:')
    answer = httpx.get(f'http://127.0.0.1:{port}/secret-path/mcp', headers={'Host': 'browser-relay:8931'}, trust_env=False)
    assert answer.text == '/secret-path/mcp browser-relay:8931'


def test_relay_listens_only_at_the_resolved_address(relay):
    port, _ = relay
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(('192.0.2.1', 9))  # Picks the outgoing interface; sends nothing.
            own = probe.getsockname()[0]
        except OSError:
            own = '127.0.0.1'
    if own.startswith('127.'):
        pytest.skip('this computer has no non-loopback IPv4 address')
    with pytest.raises(OSError):
        socket.create_connection((own, port), timeout=2).close()


@pytest.mark.parametrize('args', [[], ['8931', 'browser:8931'], ['0.0.0.0', 'browser:8931'], ['x:8931', 'browser'],
                                  ['x:0', 'browser:8931'], ['x:8931', 'browser:70000'], ['X:8931', 'browser:8931'],
                                  ['x:8931', 'http://browser:8931'], ['x:8931', 'browser:8931', 'extra']])
def test_relay_refuses_bad_arguments(args):
    result = subprocess.run(['node', str(RELAY), *args], capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and 'Usage' in result.stderr, result
