"""Check the personal launcher's shell helpers against real local listeners."""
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
    for script in ('setup.sh', 'start.sh', 'deploy/lib.sh', 'deploy/searxng/install.sh'):
        assert subprocess.run(['bash', '-n', script], cwd=ROOT).returncode == 0, script
