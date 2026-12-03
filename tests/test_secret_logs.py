"""A connector's URL can carry a secret (the agent browser's: http://browser-relay:8931/<secret>/mcp in Docker), and
`docker compose logs worker` is what users are told to run and share. httpx logs every request's full URL at INFO, so
the worker (logging at INFO) and the API keep the HTTP client's request lines out of their logs."""
import logging
import secrets
import subprocess
import sys
from pathlib import Path

from backend.api import create_app

ROOT = Path(__file__).parents[1]

# A worker process as `python -m backend.worker` sets up its logging, making a connector call through MCPClient.
CALL = r'''
import asyncio, json, logging, sys
import httpx
from backend.mcp_client import MCPClient
from backend.worker import configure_logging

secret, mode = sys.argv[1], sys.argv[2]
if mode == 'worker':
    configure_logging()
else:
    logging.basicConfig(level=logging.INFO)  # The worker's logging before the fix.

def answer(request):
    if request.method == 'DELETE':
        return httpx.Response(200)
    body = json.loads(request.content)
    if 'id' not in body:
        return httpx.Response(202)
    result = ({'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}}} if body['method'] == 'initialize'
              else {'content': [{'type': 'text', 'text': 'Example Domain'}]})
    return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': result}, headers={'mcp-session-id': 's1'})

async def main():
    client = MCPClient(f'http://browser-relay:8931/{secret}/mcp', transport=httpx.MockTransport(answer))
    async with client.session():
        found = await client.call_tool('browser_navigate', {'url': 'https://example.com'})
    assert 'Example Domain' in found['text'], found
    logging.getLogger('leo.worker').info('connector call done')

asyncio.run(main())
'''


def worker_log(mode):
    secret = secrets.token_hex(32)
    result = subprocess.run([sys.executable, '-c', CALL, secret, mode], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return secret, result.stdout + result.stderr


def test_worker_logs_keep_the_connector_secret_out():
    secret, log = worker_log('worker')
    assert 'connector call done' in log, log  # INFO lines are still written...
    assert secret not in log, log             # ...but none with the connector's URL.


def test_without_it_httpx_would_log_the_secret():
    """The check above means something: with plain INFO logging, httpx prints the URL and its secret."""
    secret, log = worker_log('plain')
    assert f'/{secret}/mcp' in log and 'HTTP Request' in log, log


def test_api_keeps_http_request_lines_out_of_its_logs(store):
    for name in ('httpx', 'httpcore'):
        logging.getLogger(name).setLevel(logging.NOTSET)
    create_app(store.config, store)
    for name in ('httpx', 'httpcore'):
        assert logging.getLogger(name).level == logging.WARNING, name
