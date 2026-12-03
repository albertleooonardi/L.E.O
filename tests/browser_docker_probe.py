"""Run inside a helper container on one of the agent browser's Docker networks (tests/test_browser_docker.py pipes it
to `python -`); talks to the browser's MCP endpoint the way the API does and prints one JSON object. With
"worker_logging", it logs as the worker does (backend.worker.configure_logging), so its stderr is what
`docker compose logs worker` would show.

    python - '{"url": "http://browser-relay:8931/<secret>/mcp", "visit": ["https://example.com", ...]}'
"""
import asyncio
import json
import socket
import sys

import httpx

from backend.mcp_client import MCPClient, MCPError

INITIALIZE = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
              'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'probe', 'version': '1'}}}


async def tools(url):
    client = MCPClient(url, timeout=30)
    async with client.session():
        return [tool['name'] for tool in await client.list_tools()]


async def visit(url, target):
    client = MCPClient(url, timeout=90)
    async with client.session():
        opened = await client.call_tool('browser_navigate', {'url': target})
        snapshot = await client.call_tool('browser_snapshot', {})
    return opened['text'] + '\n' + snapshot['text']


async def blocked(url, tool):
    arguments = {'browser_run_code_unsafe': {'code': "async (page) => (await fetch('http://api:8000/')).text()"},
                 'browser_file_upload': {'paths': ['/etc/passwd']}, 'browser_drop': {'paths': ['/etc/passwd']}}[tool]
    client = MCPClient(url, timeout=60)
    async with client.session():
        try:
            result = await client.call_tool(tool, arguments)
        except MCPError as error:
            return f'refused: {error}'
    return f'ran: {result}'


def status(url, headers=None):
    try:
        answer = httpx.post(url, json=INITIALIZE, timeout=10, trust_env=False,
                            headers={'Accept': 'application/json, text/event-stream', **(headers or {})})
    except httpx.HTTPError as error:
        return f'error: {type(error).__name__}'
    return answer.status_code


def tcp(host, port):
    try:
        socket.create_connection((host, port), timeout=4).close()
        return 'connected'
    except OSError as error:
        return f'{type(error).__name__}: {error}'


async def main(request):
    url = request['url']
    out = {}
    if request.get('worker_logging'):
        from backend.worker import configure_logging
        configure_logging()
    if request.get('wait'):
        for _ in range(120):
            try:
                await tools(url)
                break
            except MCPError:
                await asyncio.sleep(0.5)
    if request.get('tools'):
        out['tools'] = await tools(url)
    for name, (target, headers) in (request.get('status') or {}).items():
        out.setdefault('status', {})[name] = status(target, headers)
    for tool in request.get('blocked') or []:
        out.setdefault('blocked', {})[tool] = await blocked(url, tool)
    for target in request.get('visit') or []:
        try:
            out.setdefault('visit', {})[target] = await visit(url, target)
        except MCPError as error:
            out.setdefault('visit', {})[target] = f'MCPError: {error}'
    for target in request.get('direct') or []:
        try:
            out.setdefault('direct', {})[target] = httpx.get(target, timeout=10, trust_env=False).text
        except httpx.HTTPError as error:
            out.setdefault('direct', {})[target] = f'error: {type(error).__name__}'
    for host, port in request.get('tcp') or []:
        out.setdefault('tcp', {})[f'{host}:{port}'] = tcp(host, port)
    print(json.dumps(out))


if __name__ == '__main__':
    asyncio.run(main(json.loads(sys.argv[1])))
