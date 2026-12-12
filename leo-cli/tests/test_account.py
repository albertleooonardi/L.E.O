"""L.E.O.C.O.D.E's account against the real server app, in-process: device login, sync, usage reports, sign-out."""
import asyncio
import json
import os
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.auth import Auth
from backend.config import Config
from backend.schemas import Connection, RunInput
from backend.store import Store, calls
from leo_cli.account import Account, AccountError, SignedOut


@pytest.fixture
def server(tmp_path):
    """A L.E.O. server with one user who has a model with a key and a 9Router (Chat only) model."""
    store = Store(Config(data_dir=tmp_path / 'server'))
    user = store.create_user('ann', Auth.hash_password('ann-password'))
    store.save_connection(Connection(name='OpenRouter · free', base_url='https://openrouter.example/v1', model='m-free', free=True,
                                     tools=True, api_key='sk-or-1').model_dump(), user_id=user['id'])
    planner = store.save_connection(Connection(name='Strong', base_url='https://openrouter.example/v1', model='m-strong', free=False,
                                               api_key='sk-or-2').model_dump(), user_id=user['id'])
    store.set_preferences({**store.preferences(), 'planner_id': planner['id']})
    store.save_router(user['id'], 'http://leo-router-a:20128', 'p' * 24)
    store.save_connection(Connection(name='Codex', base_url='http://leo-router-a:20128/v1', model='cx/gpt', free=True, api_key='sk-9r').model_dump(),
                          user_id=user['id'])
    seen = []

    def router(request):  # The user's 9Router, which only the server can reach.
        seen.append(request)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              content=b'data: {"choices":[{"delta":{"content":"hi from codex"}}]}\n\ndata: [DONE]\n\n')

    app = create_app(store.config, store, relay_transport=httpx.MockTransport(router))
    browser = TestClient(app)
    browser.cookies.set('leo_session', Auth(store, store.config).create_session(user['id']))
    yield {'store': store, 'app': app, 'browser': browser, 'transport': httpx.ASGITransport(app=app), 'user': user, 'router_calls': seen}
    browser.close()
    store.engine.dispose()


@pytest.fixture
def account(tmp_path, monkeypatch, server):
    monkeypatch.setenv('LEO_CLI_KEYRING', 'file')
    return Account(tmp_path / 'cli-home', transport=server['transport'])


async def no_wait(seconds):
    pass


def approver(server, answer=True):
    def show(code, url):
        assert url.startswith(f'http://testserver/cli?code={code}&port=')
        assert server['browser'].post(f'/api/cli/device/{code}', json={'approve': answer}).status_code == 200
    return show


async def test_login_syncs_models_keys_and_preferences(account, server):
    summary = await account.login('http://testserver', 'test-laptop', show=approver(server), sleep=no_wait)
    assert summary == {'models': 3, 'relayed': 1, 'username': 'ann'}
    store = account.store()
    synced = {c['model']: c for c in store.list_connections(account.user_id, private=True)}
    assert set(synced) == {'m-free', 'm-strong', 'cx/gpt'}
    # The 9Router model is reached through the server, signed with the device token; the router key stays on the server.
    assert synced['cx/gpt']['base_url'].startswith('http://testserver/api/cli/relay/')
    assert store.decrypt(synced['cx/gpt']) == account.secrets.get('device-token')
    assert store.decrypt(synced['m-free']) == 'sk-or-1' and synced['m-free']['tools'] is True
    assert store.preferences()['planner_id'] == synced['m-strong']['id'], 'role choices follow the models to their local ids'
    if os.name != 'nt':  # Windows has no mode bits; the file sits in the user's own %APPDATA%.
        assert (account.home / 'secrets.json').stat().st_mode & 0o777 == 0o600
    database = (account.home / 'leo.db').read_bytes().decode('latin-1')
    assert 'sk-or-1' not in database and 'sk-9r' not in database, 'keys are encrypted at rest; the router key never comes down'


async def test_open_session_picks_up_server_changes_before_queuing_a_task(account, server, tmp_path, monkeypatch):
    from leo_cli.sessions import Sessions

    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    sessions = Sessions(account, tmp_path)
    session = await sessions.open()
    await sessions.mcp.start()
    monkeypatch.setattr(sessions, 'start', lambda session: None)

    server['store'].save_connection(Connection(name='New model', base_url='https://models.example/v1', model='new',
                                               free=True).model_dump(), user_id=server['user']['id'])
    connector = server['store'].create_connector(server['user']['id'], {
        'name': 'Example', 'url': 'https://mcp.example/mcp', 'enabled': True, 'auth': 'none', 'status': 'connected',
        'tools': [{'name': 'list_items', 'description': 'List items', 'input_schema': {'type': 'object'}}],
    })
    account.save(synced_at=0)
    run = await sessions.send(session, 'Use the latest settings')
    saved_run = sessions.store.get_run(run['id'], sessions.uid, True)
    assert 'new' in {provider['model'] for provider in saved_run['state']['providers']}
    await sessions.mcp.start()
    assert sessions.mcp.describe('example__list_items') is not None

    server['store'].delete_connector(connector['id'], server['user']['id'])
    await account.sync()
    await sessions.mcp.start()
    assert sessions.mcp.describe('example__list_items') is None
    await sessions.close()


async def test_auto_sync_keeps_cached_models_and_backs_off_on_server_error(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    account.save(synced_at=1)
    requests = []

    def unavailable(request):
        requests.append(request.url.path)
        return httpx.Response(503, text='Service unavailable')

    account.transport = httpx.MockTransport(unavailable)
    with pytest.raises(AccountError, match='HTTP 503'):
        await account.sync_if_due()
    assert await account.sync_if_due() is None
    assert requests == ['/api/cli/sync']
    assert account.config()['synced_at'] == 1
    assert len(account.store().list_connections(account.user_id)) == 3


async def test_chat_connectors_come_down_and_run_through_the_server(tmp_path, monkeypatch, server):
    """Chat's connectors: their tools come down for the CLI's agent and /mcp; each call is made by the server, which keeps
    the sign-in. Tokens never reach the laptop, and a tool Chat denies cannot be called."""
    import socket
    from backend.mcp_client import MCPError
    from leo_cli.mcp import chat_connectors
    monkeypatch.setenv('LEO_CLI_KEYRING', 'file')
    monkeypatch.setattr(socket, 'getaddrinfo', lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))])
    seen = []

    def linear(request):
        body = json.loads(request.content)
        if 'id' not in body:
            return httpx.Response(202)
        if body['method'] == 'initialize':
            result = {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}}}
        else:
            seen.append((body['params']['name'], body['params']['arguments'], request.headers['authorization']))
            result = {'content': [{'type': 'text', 'text': 'Created LIN-7'}]}
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': result})

    schema = {'type': 'object', 'properties': {'title': {'type': 'string'}}}
    server['store'].create_connector(server['user']['id'], {
        'name': 'Linear', 'url': 'https://mcp.linear.example/mcp', 'enabled': True, 'auth': 'token', 'status': 'connected',
        'tools': [{'name': 'create_issue', 'description': 'New issue', 'input_schema': schema, 'read_only': False},
                  {'name': 'delete_all', 'description': 'Delete everything', 'input_schema': schema, 'read_only': False}],
        'permissions': {'create_issue': 'ask', 'delete_all': 'deny'}}, secret={'token': 'lin-secret-token'})
    app = create_app(server['store'].config, server['store'], mcp_transport=httpx.MockTransport(linear))
    account = Account(tmp_path / 'cli-home-2', transport=httpx.ASGITransport(app=app))
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    [found] = chat_connectors(account.home)
    assert found['name'] == 'Linear' and found['status'] == 'connected' and found['signed_in'] is True
    assert [t['name'] for t in found['tools']] == ['create_issue', 'delete_all'] and found['tools'][0]['input_schema'] == schema
    assert 'lin-secret-token' not in (account.home / 'chat-connectors.json').read_text()
    assert await account.call_connector(found['id'], 'create_issue', {'title': 'Bug'}) == {'text': 'Created LIN-7', 'is_error': False}
    assert seen == [('create_issue', {'title': 'Bug'}, 'Bearer lin-secret-token')], 'the server signs the call'
    with pytest.raises(MCPError, match='not allowed'):
        await account.call_connector(found['id'], 'delete_all', {})
    await account.logout()
    assert chat_connectors(account.home) is None, 'signing out removes them'


async def test_connector_calls_carry_one_scope_per_account(tmp_path, monkeypatch):
    """Every connector call from one CLI process names the same scope, so a stateful connector keeps its session."""
    monkeypatch.setenv('LEO_CLI_KEYRING', 'file')
    bodies = []

    def server(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={'text': 'ok', 'is_error': False})

    account = Account(tmp_path / 'cli-home', transport=httpx.MockTransport(server))
    account.save(server='http://testserver')
    account.secrets.set('device-token', 'device-token')
    await account.call_connector('c1', 'navigate', {'url': 'https://example.com'})
    await account.call_connector('c1', 'click', {})
    scope = account.connector_scope
    assert len(scope) == 32 and [b['scope'] for b in bodies] == [scope, scope]
    assert Account(tmp_path / 'cli-home', transport=httpx.MockTransport(server)).connector_scope != scope, 'one per process'


async def test_the_device_can_ask_for_account_sign_in(account, server):
    """The sign-in routes of Settings → Models answer a device token too; this server has no sandbox, and says so."""
    with pytest.raises(SignedOut):
        await account.model_accounts()
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    offered = await account.model_accounts()
    assert offered['available'] is False and 'sandbox service' in offered['error'] and {'codex', 'github'} <= {p['id'] for p in offered['providers']}
    with pytest.raises(AccountError, match='sandbox service'):
        await account.start_sign_in('kimi')


async def test_chatgpt_models_on_the_server_work_through_the_relay(account, server):
    """A model call from the laptop goes to the server, which signs it with the router key and streams the answer back."""
    from backend import providers
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    store = account.store()
    codex = next(c for c in store.list_connections(account.user_id, private=True) if c['model'] == 'cx/gpt')
    text = ''
    async for chunk in providers.stream(codex, store.decrypt(codex), [{'role': 'user', 'content': 'hi'}], 100, 30, server['transport']):
        text += chunk.text
    assert text == 'hi from codex'
    [call] = server['router_calls']
    assert str(call.url) == 'http://leo-router-a:20128/v1/chat/completions' and call.headers['authorization'] == 'Bearer sk-9r'


async def test_the_relay_starts_a_stopped_router_and_still_answers(tmp_path, monkeypatch, server):
    """The router container stopped (Docker restarted, or it crashed): the relay starts it again and the call goes through."""
    from backend import providers
    from backend.sandbox import SandboxError
    monkeypatch.setenv('LEO_CLI_KEYRING', 'file')
    started = []

    class Sandboxd:
        def __init__(self, fails=False):
            self.fails = fails

        async def ensure_router(self, user_id, password, adopt_legacy=False):
            if self.fails:
                raise SandboxError('Cannot reach the sandbox service; is the sandboxd container running?')
            started.append((user_id, password))
            return 'http://leo-router-a:20128'

    def router(request):  # Refuses connections until sandboxd has started it.
        if not started:
            raise httpx.ConnectError('Connection refused', request=request)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              content=b'data: {"choices":[{"delta":{"content":"hi again"}}]}\n\ndata: [DONE]\n\n')

    for fails in (False, True):
        started.clear()
        app = create_app(server['store'].config, server['store'], sandbox=Sandboxd(fails), relay_transport=httpx.MockTransport(router))
        account = Account(tmp_path / f'home-{fails}', transport=httpx.ASGITransport(app=app))
        with TestClient(app) as browser:
            browser.cookies.set('leo_session', Auth(server['store'], server['store'].config).create_session(server['user']['id']))

            def allow(code, url):
                assert browser.post(f'/api/cli/device/{code}', json={'approve': True}).status_code == 200
            await account.login('http://testserver', show=allow, sleep=no_wait)
            codex = next(c for c in account.store().list_connections(account.user_id, private=True) if c['model'] == 'cx/gpt')
            request = providers.stream(codex, account.store().decrypt(codex), [{'role': 'user', 'content': 'hi'}], 100, 30, account.transport)
            if not fails:
                assert ''.join([chunk.text async for chunk in request]) == 'hi again'
                assert started == [(server['user']['id'], 'p' * 24)], 'started once, with the password it was created with'
            else:
                with pytest.raises(providers.ProviderError) as found:
                    [chunk async for chunk in request]
                assert 'starting it again failed: Cannot reach the sandbox service' in str(found.value) and found.value.unreachable


async def test_the_relay_only_reaches_the_users_own_router_and_only_for_model_calls(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    token = account.secrets.get('device-token')
    ids = {c['model']: c['id'] for c in server['store'].list_connections(server['user']['id'])}
    async with httpx.AsyncClient(transport=server['transport'], base_url='http://testserver') as http:
        signed = {'Authorization': f'Bearer {token}'}
        assert (await http.post(f"/api/cli/relay/{ids['cx/gpt']}/chat/completions", json={})).status_code == 401, 'device token required'
        assert (await http.post(f"/api/cli/relay/{ids['cx/gpt']}/v1/admin", json={}, headers=signed)).status_code == 404, 'model calls only'
        assert (await http.post(f"/api/cli/relay/{ids['m-free']}/chat/completions", json={}, headers=signed)).status_code == 404,             'only models on the 9Router; others are called directly'
        other = server['store'].create_user('bob', Auth.hash_password('bob-password'))
        theirs = server['store'].save_connection(Connection(name='x', base_url='http://leo-router-a:20128/v1', model='cx/x').model_dump(),
                                                 user_id=other['id'])
        assert (await http.post(f"/api/cli/relay/{theirs['id']}/chat/completions", json={}, headers=signed)).status_code == 404
    assert server['router_calls'] == []


async def test_a_model_added_in_the_cli_is_saved_on_the_account(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    await account.add_connection({'name': 'Groq · llama', 'base_url': 'https://api.groq.com/openai/v1', 'model': 'llama', 'api_key': 'gsk-1',
                                  'free': True, 'tools': True})
    on_server = {c['model']: c for c in server['store'].list_connections(server['user']['id'], private=True)}
    assert server['store'].decrypt(on_server['llama']) == 'gsk-1', 'like Settings → Models: the website sees it too'
    assert 'llama' in {c['model'] for c in account.store().list_connections(account.user_id)}, 'and it is synced down at once'


async def test_the_browser_coming_back_ends_the_wait_at_once(account, server):
    """After Allow, the page sends the browser to the terminal's listener on 127.0.0.1; no poll interval to wait out."""
    pages, returns = [], []

    async def never(seconds):
        await asyncio.sleep(3600)

    async def come_back(port):
        reader, writer = await asyncio.open_connection('127.0.0.1', port)
        writer.write(b'GET /callback?status=approved HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
        pages.append(await reader.read())
        writer.close()

    def show(code, url):
        assert server['browser'].post(f'/api/cli/device/{code}', json={'approve': True}).status_code == 200
        returns.append(asyncio.ensure_future(come_back(int(url.rsplit('port=', 1)[1]))))

    summary = await asyncio.wait_for(account.login('http://testserver', show=show, sleep=never), 10)
    await returns[0]
    assert summary['username'] == 'ann'
    assert pages[0].startswith(b'HTTP/1.1 200') and b'L.E.O.C.O.D.E is signed in' in pages[0]


async def test_a_denied_login_saves_nothing(account, server):
    with pytest.raises(AccountError, match='denied'):
        await account.login('http://testserver', show=approver(server, answer=False), sleep=no_wait)
    assert account.secrets.get('device-token') is None and account.server is None


async def test_sync_after_revocation_says_to_sign_in_again(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    [device] = server['browser'].get('/api/cli/devices').json()
    server['browser'].delete(f"/api/cli/devices/{device['id']}")
    with pytest.raises(SignedOut, match='leocode login'):
        await account.sync()


async def test_usage_is_reported_once_with_totals_only(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    store = account.store()
    run = store.create_run(RunInput(prompt='secret plan', mode='quick', request_id=str(uuid.uuid4())), account.user_id)
    with store.engine.begin() as db:
        for tokens in (100, 300):
            db.execute(calls.insert().values(id=str(uuid.uuid4()), run_id=run['id'], stage='generating', provider='OpenRouter · free', model='m-free',
                                             status='completed', input_tokens=tokens, output_tokens=10, reserved_tokens=0, reserved_cost=0,
                                             cost=0.001, estimated=False, created_at=time.time(), elapsed_ms=5))
    assert await account.report_usage() == 2
    assert await account.report_usage() == 0, 'nothing is sent twice'
    report = server['browser'].get('/api/usage').json()['cli']
    assert report['totals'] == {'calls': 2, 'input_tokens': 400, 'output_tokens': 20, 'cost': 0.002}


async def test_logout_revokes_the_device_and_removes_local_keys(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    await account.logout()
    assert account.store().list_connections(account.user_id) == [] and account.secrets.get('device-token') is None
    assert server['browser'].get('/api/cli/devices').json() == []


async def test_new_device_accepts_old_sync_and_falls_back_for_usage(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    live = server['transport']
    uploads = []

    async def old_server(request):
        response = await live.handle_async_request(request)
        if request.url.path == '/api/cli/sync':
            await response.aread()
            data = response.json()
            data.pop('allowances', None)
            data['codex_quota'] = [{'window': 'Session', 'percent_left': 68, 'reset_at': None}]
            return httpx.Response(response.status_code, json=data)
        if request.url.path == '/api/allowances':
            return httpx.Response(404)
        if request.url.path == '/api/usage':
            return httpx.Response(401)
        if request.url.path == '/api/cli/usage':
            uploads.append(json.loads(request.content))
        return response

    from leo_cli.ui import models_table
    account.transport = httpx.MockTransport(old_server)
    await account.sync()
    assert account.config()['allowances'] is None
    assert await account.read_allowances() is None and await account.account_usage('today') is None
    assert models_table(account.store(), account.user_id, synced=account.config()).synced['codex_quota'][0]['percent_left'] == 68
    store = account.store()
    run = store.create_run(RunInput(prompt='hello', mode='quick', request_id=str(uuid.uuid4())), account.user_id)
    store.add_call(dict(id=str(uuid.uuid4()), run_id=run['id'], stage='generating', provider='Test', model='one',
                        status='completed', input_tokens=3, output_tokens=2, reserved_tokens=0, reserved_cost=0,
                        cost=0, estimated=False, created_at=time.time(), elapsed_ms=1))
    assert await account.report_usage() == 1
    [upload] = uploads
    assert list(upload) == ['entries'] and 'entry_id' not in upload['entries'][0]


def add_call(account, status='completed', at=None, run=None):
    store = account.store()
    run = run or store.create_run(RunInput(prompt='hello', mode='quick', request_id=str(uuid.uuid4())), account.user_id)
    call_id = str(uuid.uuid4())
    store.add_call(dict(id=call_id, run_id=run['id'], stage='generating', provider='Test', model='one', status=status, input_tokens=3,
                        output_tokens=2, reserved_tokens=0, reserved_cost=0, cost=0, estimated=False, created_at=at or time.time(), elapsed_ms=1))
    return call_id, run


async def test_queued_usage_is_never_uploaded_to_the_next_account(account, server, tmp_path):
    # Ann signs in, makes calls while the server is unreachable, and signs out.
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    live = server['transport']
    uploads = []

    def offline(request):
        raise httpx.ConnectError('down')
    account.transport = httpx.MockTransport(offline)
    ann_call, run = add_call(account)
    assert await account.report_usage() == 0
    await account.logout()  # Still offline: the queue stays.
    account.transport = live
    unbound, _ = add_call(account, run=run)  # Made signed out: it belongs to nobody.
    bob = server['store'].create_user('bob', Auth.hash_password('bob-password'))
    server['store'].save_connection(Connection(name='B', base_url='https://openrouter.example/v1', model='m-b', free=True, api_key='k').model_dump(), user_id=bob['id'])
    # Bob signs in on the same device.
    browser = TestClient(server['app'])
    browser.cookies.set('leo_session', Auth(server['store'], server['store'].config).create_session(bob['id']))

    async def spy(request):
        if request.url.path == '/api/cli/usage':
            uploads.append(json.loads(request.content))
        return await live.handle_async_request(request)
    account.transport = httpx.MockTransport(spy)
    await account.login('http://testserver', show=lambda code, url: browser.post(f'/api/cli/device/{code}', json={'approve': True}), sleep=no_wait)
    bob_call, _ = add_call(account, run=run)
    assert await account.report_usage() == 1
    sent = [e['entry_id'] for u in uploads for e in u['entries']]
    assert sent == [bob_call] and ann_call not in sent and unbound not in sent
    assert server['browser'].get('/api/usage').json()['cli']['totals']['calls'] == 0, "Ann's account received nothing from Bob's session"
    # Ann signs back in later and her queued call finally reaches her.
    await account.logout()
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    assert await account.report_usage() == 1
    assert [e['entry_id'] for e in uploads[-1]['entries']] == [ann_call]
    browser.close()


async def test_a_call_left_running_does_not_hold_back_later_usage(account, server):
    await account.login('http://testserver', show=approver(server), sleep=no_wait)
    stuck, _ = add_call(account, status='started', at=time.time())
    done, _ = add_call(account, at=time.time() + 1)
    assert await account.report_usage() == 1
    assert await account.report_usage() == 0, 'acknowledged calls are not sent again'
    settled = server['browser'].get('/api/usage').json()['cli']['totals']['calls']
    assert settled == 1
    with account.store().engine.begin() as db:
        db.execute(calls.update().where(calls.c.id == stuck).values(status='interrupted'))
    assert await account.report_usage() == 1
    assert await account.report_usage() == 0
    assert server['browser'].get('/api/usage').json()['cli']['totals']['calls'] == 2
