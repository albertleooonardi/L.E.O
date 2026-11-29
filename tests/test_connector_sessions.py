"""Run-scoped MCP sessions: a stateful connector (the agent browser) keeps one session per chat run or CLI process."""
import asyncio
import json
import socket
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import connector_sessions
from backend.api import create_app
from backend.connector_sessions import SessionPool
from backend.connectors import Connectors
from backend.mcp_client import MCPClient, MCPError, NeedsAuth, StaleSession
from backend.worker import process_one
from .conftest import add_provider, make_run
from .test_agent import tool_reply
from .test_cli_server import sign_in_device

URL = 'https://browser.example/mcp'
SCHEMA = {'type': 'object', 'properties': {'url': {'type': 'string'}}}


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))])


@pytest.fixture
def pool(monkeypatch):
    """A fresh process-wide pool for each test, so no session or lock outlives its event loop."""
    fresh = SessionPool()
    monkeypatch.setattr(connector_sessions, 'POOL', fresh)
    return fresh


class SessionServer:
    """An MCP server that issues a new Mcp-Session-Id per initialize, records DELETEs and answers 404 for unknown ids.
    Tool `bad` answers a JSON-RPC error, `slow` times out after the server got it, `broken` answers HTTP 500;
    `failing_inits` initializes answer HTTP 500 first."""

    def __init__(self):
        self.live, self.issued, self.deleted, self.calls, self.requests, self.failing_inits = set(), 0, [], [], 0, 0

    def __call__(self, request):
        self.requests += 1
        session = request.headers.get('mcp-session-id')
        if request.method == 'DELETE':
            self.deleted.append(session)
            if session not in self.live:
                return httpx.Response(404)
            self.live.discard(session)
            return httpx.Response(200)
        body = json.loads(request.content)
        if body['method'] == 'initialize':
            if self.failing_inits:
                self.failing_inits -= 1
                return httpx.Response(500)
            self.issued += 1
            session = f's{self.issued}'
            self.live.add(session)
            result = {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}}}
            return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': result}, headers={'mcp-session-id': session})
        if session not in self.live:
            return httpx.Response(404)
        if 'id' not in body:
            return httpx.Response(202)
        name = body['params']['name']
        self.calls.append((session, name))
        if name == 'bad':
            return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'error': {'code': -32602, 'message': 'Invalid params'}})
        if name == 'slow':
            raise httpx.ReadTimeout('slow page', request=request)
        if name == 'broken':
            return httpx.Response(500)
        text = f'{session}:{name}'
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': {'content': [{'type': 'text', 'text': text}]}})


def browser(connector_id='browser-1', url=URL, **extra):
    return {'id': connector_id, 'user_id': 'u1', 'name': 'Browser', 'url': url, 'auth': 'none', 'builtin': 'browser', **extra}


async def test_session_is_deleted_on_exit():
    server = SessionServer()
    client = MCPClient(URL, transport=httpx.MockTransport(server))
    async with client.session():
        assert (await client.call_tool('navigate', {}))['text'] == 's1:navigate'
    assert server.deleted == ['s1'] and not server.live

    def unreachable_on_delete(request):
        if request.method == 'DELETE':
            raise httpx.ConnectError('gone')
        return server(request)

    client = MCPClient(URL, transport=httpx.MockTransport(unreachable_on_delete))
    async with client.session():  # A failing DELETE is ignored.
        await client.call_tool('navigate', {})
    assert server.deleted == ['s1']


async def test_no_delete_without_a_session_id():
    seen = []

    def stateless(request):
        seen.append(request.method)
        body = json.loads(request.content)
        if 'id' not in body:
            return httpx.Response(202)
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': {}})

    async with MCPClient(URL, transport=httpx.MockTransport(stateless)).session():
        pass
    assert seen == ['POST', 'POST']


async def test_scope_reuses_one_session():
    server, pool = SessionServer(), SessionPool()
    transport = httpx.MockTransport(server)
    first = await pool.call(browser(), 'run:a', 'navigate', {'url': 'https://example.com'}, None, transport)
    second = await pool.call(browser(), 'run:a', 'snapshot', {}, None, transport)
    assert (first['text'], second['text']) == ('s1:navigate', 's1:snapshot')
    assert server.issued == 1 and server.deleted == []
    await pool.close_scope('run:a')


async def test_concurrent_calls_share_one_session_and_close_waits_for_them():
    """Calls in one scope queue on its session; closing waits for the call in flight, and a call made after the close
    began gets a new session instead of the one being closed."""
    server, pool, gate, started = SessionServer(), SessionPool(), asyncio.Event(), asyncio.Event()

    async def gated(request):
        if request.method == 'POST' and b'"hold"' in request.content:
            started.set()
            await gate.wait()
        return server(request)

    transport = httpx.MockTransport(gated)
    held = asyncio.create_task(pool.call(browser(), 'run:a', 'hold', {}, None, transport))
    await started.wait()
    queued = asyncio.create_task(pool.call(browser(), 'run:a', 'queued', {}, None, transport))
    await asyncio.sleep(0)
    closing = asyncio.create_task(pool.close_scope('run:a'))
    await asyncio.sleep(0.05)
    assert not closing.done() and server.deleted == [], 'the close waits for the call in flight'
    later = asyncio.create_task(pool.call(browser(), 'run:a', 'later', {}, None, transport))
    assert (await later)['text'] == 's2:later', 'a call after the close began does not use the closing session'
    gate.set()
    assert (await held)['text'] == 's1:hold' and (await queued)['text'] == 's1:queued'
    await closing
    assert server.deleted == ['s1'] and server.calls == [('s2', 'later'), ('s1', 'hold'), ('s1', 'queued')]
    await pool.close_scope('run:a')
    assert server.deleted == ['s1', 's2'] and not pool.entries


async def test_a_cancelled_close_still_finishes():
    """A worker cancelled while closing a session does not cut the DELETE off or leak the httpx client."""
    server, pool, gate, deleting = SessionServer(), SessionPool(), asyncio.Event(), asyncio.Event()
    finished = []

    async def slow_delete(request):
        if request.method == 'DELETE':
            deleting.set()
            await gate.wait()
            finished.append(request.headers['mcp-session-id'])
        return server(request)

    await pool.call(browser(), 'run:a', 'navigate', {}, None, httpx.MockTransport(slow_delete))
    http = pool.entries[('browser-1', 'run:a')].client.http
    closing = asyncio.create_task(pool.close_scope('run:a'))
    await deleting.wait()
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    gate.set()
    for _ in range(20):
        await asyncio.sleep(0)
    assert finished == ['s1'] and server.deleted == ['s1'] and http.is_closed and not pool.entries


async def test_scopes_get_separate_sessions():
    server, pool = SessionServer(), SessionPool()
    transport = httpx.MockTransport(server)
    a = await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    b = await pool.call(browser(), 'run:b', 'navigate', {}, None, transport)
    assert (a['text'], b['text']) == ('s1:navigate', 's2:navigate')
    await pool.close_scope('run:a')
    await pool.close_scope('run:b')
    assert sorted(server.deleted) == ['s1', 's2']


async def test_stale_session_is_replaced_once():
    server, pool = SessionServer(), SessionPool()
    transport = httpx.MockTransport(server)
    await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    server.live.clear()  # The server forgot the session (it restarted, or expired it).
    again = await pool.call(browser(), 'run:a', 'snapshot', {}, None, transport)
    assert again['text'] == 's2:snapshot' and server.issued == 2 and server.deleted == ['s1']
    await pool.close_scope('run:a')


async def test_a_stale_session_is_retried_only_once():
    pool, opened = SessionPool(), []

    def forgetful(request):  # Issues a session, then never knows it.
        if request.method == 'DELETE':
            return httpx.Response(404)
        body = json.loads(request.content)
        if body['method'] == 'initialize':
            opened.append(1)
            return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': {}}, headers={'mcp-session-id': f'x{len(opened)}'})
        return httpx.Response(202) if 'id' not in body else httpx.Response(404)

    with pytest.raises(StaleSession):
        await pool.call(browser(), 'run:a', 'navigate', {}, None, httpx.MockTransport(forgetful))
    assert len(opened) == 2
    await pool.close_scope('run:a')
    assert not pool.entries


async def test_a_failed_open_is_retried_once():
    server, pool = SessionServer(), SessionPool()
    server.failing_inits = 1
    assert (await pool.call(browser(), 'run:a', 'navigate', {}, None, httpx.MockTransport(server)))['text'] == 's1:navigate'
    server.failing_inits = 2
    with pytest.raises(MCPError, match='HTTP 500'):
        await pool.call(browser(), 'run:b', 'navigate', {}, None, httpx.MockTransport(server))
    assert server.issued == 1
    await pool.close_scope('run:a')
    await pool.close_scope('run:b')


@pytest.mark.parametrize('tool, error', [('bad', 'Invalid params'), ('slow', 'did not answer in time'), ('broken', 'HTTP 500')])
async def test_other_errors_keep_the_session_and_are_not_repeated(tool, error):
    """A JSON-RPC error, a timeout or a server error is the caller's to handle: the page stays and nothing is sent twice."""
    server, pool = SessionServer(), SessionPool()
    transport = httpx.MockTransport(server)
    await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    with pytest.raises(MCPError, match=error) as raised:
        await pool.call(browser(), 'run:a', tool, {}, None, transport)
    assert not isinstance(raised.value, StaleSession)
    again = await pool.call(browser(), 'run:a', 'snapshot', {}, None, transport)
    assert again['text'] == 's1:snapshot' and server.issued == 1 and server.deleted == []
    assert server.calls == [('s1', 'navigate'), ('s1', tool), ('s1', 'snapshot')], 'the failed call was sent once'
    await pool.close_scope('run:a')


async def test_a_refused_token_keeps_the_session_for_a_retry():
    """A 401 is not retried by the pool; the session stays, so a refreshed token continues on the same page."""
    server, pool = SessionServer(), SessionPool()

    def guarded(request):
        if request.headers.get('authorization') == 'Bearer old' and request.method == 'POST' and b'tools/call' in request.content:
            return httpx.Response(401)
        return server(request)

    transport = httpx.MockTransport(guarded)
    with pytest.raises(NeedsAuth):
        await pool.call(browser(), 'run:a', 'navigate', {}, 'old', transport)
    again = await pool.call(browser(), 'run:a', 'navigate', {}, 'new', transport)
    assert again['text'] == 's1:navigate' and server.issued == 1 and server.deleted == []
    await pool.close_scope('run:a')


async def test_close_scope_deletes_the_session():
    server, pool = SessionServer(), SessionPool()
    transport = httpx.MockTransport(server)
    await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    await pool.call(browser(), 'run:b', 'navigate', {}, None, transport)
    await pool.close_scope('run:a')
    assert server.deleted == ['s1'] and list(pool.entries) == [('browser-1', 'run:b')]
    await pool.close_scope('run:a')  # Closing twice, or a scope with nothing open, is harmless.
    await pool.close_scope('run:b')
    assert server.deleted == ['s1', 's2'] and not pool.entries


async def test_idle_cli_entries_are_closed_but_runs_keep_theirs():
    """A CLI process can exit without a word, so its idle session closes; a run waiting for approval keeps its page."""
    server, pool = SessionServer(), SessionPool(idle_seconds=0)
    transport = httpx.MockTransport(server)
    await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    await pool.call(browser(), 'cli:u1:x', 'navigate', {}, None, transport)
    await pool.call(browser(), 'cli:u1:y', 'navigate', {}, None, transport)
    assert server.deleted == ['s2'] and set(pool.entries) == {('browser-1', 'run:a'), ('browser-1', 'cli:u1:y')}
    assert (await pool.call(browser(), 'run:a', 'snapshot', {}, None, transport))['text'] == 's1:snapshot'
    await pool.close_scope('run:a')
    await pool.close_scope('cli:u1:y')


async def test_sweep_closes_idle_cli_sessions_without_another_call():
    """A CLI process that exits without a word loses its browser after the idle time, even if nothing calls again."""
    server, pool = SessionServer(), SessionPool(idle_seconds=0.05)
    transport = httpx.MockTransport(server)
    await pool.call(browser(), 'run:a', 'navigate', {}, None, transport)
    await pool.call(browser(), 'cli:u1:x', 'navigate', {}, None, transport)
    sweeper = asyncio.create_task(pool.sweep(every=0.02))
    try:
        for _ in range(100):
            if server.deleted:
                break
            await asyncio.sleep(0.02)
    finally:
        sweeper.cancel()
        await asyncio.gather(sweeper, return_exceptions=True)
    assert server.deleted == ['s2'] and list(pool.entries) == [('browser-1', 'run:a')], 'runs are never swept'
    await pool.close_all()
    assert server.deleted == ['s2', 's1'] and not pool.entries


def test_api_sweeps_idle_cli_sessions_and_closes_the_rest_on_shutdown(client, store, pool, monkeypatch):
    monkeypatch.setattr(connector_sessions, 'SWEEP_SECONDS', 0.02)
    store.config.browser_url = URL
    tools = [{'name': 'navigate', 'description': 'Open a page', 'input_schema': SCHEMA, 'read_only': False}]
    connector = store.create_connector(store.user_id, {'name': 'Browser', 'url': URL, 'auth': 'none', 'enabled': True, 'status': 'connected',
                                                       'builtin': 'browser', 'tools': tools, 'permissions': {'navigate': 'allow'}})
    _, token = sign_in_device(client, store)
    server = SessionServer()
    headers = {'Authorization': f'Bearer {token}'}
    path = f"/api/cli/connectors/{connector['id']}/call"
    with TestClient(create_app(store.config, store, mcp_transport=httpx.MockTransport(server))) as cli:
        pool.idle_seconds = 0.05
        assert cli.post(path, json={'tool': 'navigate', 'scope': 'gone'}, headers=headers).json()['text'] == 's1:navigate'
        for _ in range(100):
            if server.deleted:
                break
            time.sleep(0.02)
        assert server.deleted == ['s1'] and not pool.entries, 'swept with no later call'
        pool.idle_seconds = 900
        assert cli.post(path, json={'tool': 'navigate', 'scope': 'open'}, headers=headers).json()['text'] == 's2:navigate'
    assert server.deleted == ['s1', 's2'] and not pool.entries, 'closed on shutdown'


async def test_remote_connectors_are_not_pooled(store, pool):
    store.config.browser_url = URL
    server = SessionServer()
    connectors = Connectors(store, httpx.MockTransport(server))
    remote = {**browser(), 'builtin': None}
    await connectors.call(remote, 'navigate', {}, scope='run:a')
    await connectors.call(remote, 'navigate', {}, scope='run:a')
    await connectors.call(browser(), 'navigate', {})  # No scope: a fresh session, as before.
    assert server.issued == 3 and server.deleted == ['s1', 's2', 's3'] and not pool.entries


async def test_browser_connector_keeps_its_session_across_connectors_instances(store, pool):
    store.config.browser_url = URL
    server = SessionServer()
    transport = httpx.MockTransport(server)
    await Connectors(store, transport).call(browser(), 'navigate', {}, scope='run:a')
    again = await Connectors(store, transport).call(browser(), 'snapshot', {}, scope='run:a')
    assert again['text'] == 's1:snapshot' and server.issued == 1 and list(pool.entries) == [('browser-1', 'run:a')]
    await pool.close_scope('run:a')


async def test_pooled_calls_still_check_the_url(store, pool):
    server = SessionServer()
    store.config.mcp_allow_private = False
    with pytest.raises(MCPError, match='not running'):  # No browser from the launcher: the built-in has nowhere to go.
        await Connectors(store, httpx.MockTransport(server)).call(browser(url='http://127.0.0.1:8931/mcp'), 'navigate', {}, scope='run:a')
    assert server.requests == 0 and not pool.entries


async def test_pooled_session_moves_when_the_browser_address_changes(store, pool):
    """The launcher's address is read at each call; an open session at an old address is replaced, not reused."""
    server = SessionServer()
    transport = httpx.MockTransport(server)
    store.config.browser_url = URL
    await Connectors(store, transport).call(browser(), 'navigate', {}, scope='run:a')
    store.config.browser_url = 'https://browser.example/other/mcp'
    again = await Connectors(store, transport).call(browser(), 'snapshot', {}, scope='run:a')
    assert again['text'] == 's2:snapshot' and server.deleted == ['s1'] and pool.entries[('browser-1', 'run:a')].url == store.config.browser_url
    await pool.close_scope('run:a')


async def test_waiting_run_keeps_its_browser_session(store, pool):
    """A page opened before an approval is still there after it; the session closes when the run ends."""
    store.config.browser_url = URL  # The built-in browser is only there while the launcher runs one.
    add_provider(store, tools=True)
    tools = [{'name': 'navigate', 'description': 'Open a page', 'input_schema': SCHEMA, 'read_only': False},
             {'name': 'click', 'description': 'Click', 'input_schema': SCHEMA, 'read_only': False}]
    connector = store.create_connector(store.user_id, {'name': 'Browser', 'url': URL, 'auth': 'none', 'enabled': True, 'status': 'connected',
                                                       'builtin': 'browser', 'tools': tools, 'permissions': {'navigate': 'allow', 'click': 'ask'}})
    run = make_run(store, prompt='Open example.com and click the link', connectors=[connector['id']])
    server = SessionServer()

    def model(body):
        done = [m for m in body['messages'] if m['role'] == 'tool']
        if not done:
            return tool_reply([('call_1', 'browser__navigate', {'url': 'https://example.com'})])
        if len(done) == 1:
            return tool_reply([('call_2', 'browser__click', {'url': 'More information'})])
        return tool_reply(text=' | '.join(m['content'] for m in done))

    transport = httpx.MockTransport(lambda request: server(request) if request.url.host == 'browser.example' else model(json.loads(request.content)))
    await process_one(store, 'w1', transport, None)
    waiting = store.get_run(run['id'], store.user_id, True)
    assert waiting['status'] == 'waiting' and server.calls == [('s1', 'navigate')]
    assert server.deleted == [] and list(pool.entries) == [(connector['id'], f"run:{run['id']}")], 'kept while waiting'
    store.resolve_approval(run['id'], waiting['state']['pending_approval']['id'], True, store.user_id)
    await process_one(store, 'w1', transport, None)
    done = store.get_run(run['id'], store.user_id, True)
    assert done['status'] == 'completed' and done['output'] == 's1:navigate | s1:click'
    assert server.issued == 1 and server.deleted == ['s1'] and not pool.entries, 'closed when the run ends'


def test_cli_call_passes_scope(client, store, pool, monkeypatch):
    seen = []

    async def call(connector, scope, tool, arguments, token, transport, url=None):
        seen.append((connector['id'], scope, tool, arguments, url))
        return {'text': 'ok', 'is_error': False}

    monkeypatch.setattr(pool, 'call', call)
    store.config.browser_url = URL
    tools = [{'name': 'navigate', 'description': 'Open a page', 'input_schema': SCHEMA, 'read_only': False}]
    connector = store.create_connector(store.user_id, {'name': 'Browser', 'url': URL, 'auth': 'none', 'enabled': True, 'status': 'connected',
                                                       'builtin': 'browser', 'tools': tools, 'permissions': {'navigate': 'ask'}})
    _, token = sign_in_device(client, store)
    server = SessionServer()
    with TestClient(create_app(store.config, store, mcp_transport=httpx.MockTransport(server))) as cli:
        headers = {'Authorization': f'Bearer {token}'}
        path = f"/api/cli/connectors/{connector['id']}/call"
        assert cli.post(path, json={'tool': 'navigate', 'arguments': {'url': 'x'}, 'scope': 'abc'}, headers=headers).json() == {'text': 'ok', 'is_error': False}
        assert cli.post(path, json={'tool': 'navigate', 'scope': 'x' * 65}, headers=headers).status_code == 422
        assert cli.post(path, json={'tool': 'navigate'}, headers=headers).json()['text'] == 's1:navigate', 'no scope: not pooled'
    assert seen == [(connector['id'], f'cli:{store.user_id}:abc', 'navigate', {'url': 'x'}, URL)] and server.deleted == ['s1']
