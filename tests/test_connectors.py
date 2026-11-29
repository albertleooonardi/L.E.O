import base64
import hashlib
import json
import re
import socket
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.auth import Auth
from backend.connectors import tool_specs
from backend.mcp_client import result_text

MCP_URL = 'https://mcp.example.com/mcp'
CHALLENGE = 'Bearer resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource/mcp"'
TOOLS = [
    {'name': 'search_issues', 'description': 'Find issues', 'inputSchema': {'type': 'object', 'properties': {'q': {'type': 'string'}}},
     'annotations': {'readOnlyHint': True}},
    {'name': 'create_issue', 'description': 'Create an issue', 'inputSchema': {'type': 'object', 'properties': {'title': {'type': 'string'}}, 'required': ['title']}},
    {'name': 'odd', 'description': 'A tool with a schema providers reject', 'inputSchema': {'type': 'string'}},
]


class FakeMCP:
    """A remote MCP server (with paging, sessions, JSON or SSE answers) and its OAuth sign-in service."""

    def __init__(self, auth=None, sse=False, registration=True):
        self.auth, self.sse, self.registration = auth, sse, registration
        self.valid, self.calls, self.challenge, self.registered, self.refreshes = {'tok-123'}, [], None, [], 0

    def answer(self, ident, result, **headers):
        message = {'jsonrpc': '2.0', 'id': ident, 'result': result}
        if self.sse:
            return httpx.Response(200, text=f'event: message\ndata: {json.dumps(message)}\n\n', headers={'content-type': 'text/event-stream', **headers})
        return httpx.Response(200, json=message, headers=headers)

    def __call__(self, request):
        url, path = str(request.url), request.url.path
        if request.url.host == 'mcp.example.com':
            if path == '/.well-known/oauth-protected-resource/mcp':
                return httpx.Response(200, json={'resource': MCP_URL, 'authorization_servers': ['https://auth.example.com']})
            if self.auth and request.headers.get('authorization', '').removeprefix('Bearer ') not in self.valid:
                return httpx.Response(401, headers={'www-authenticate': CHALLENGE})
            body = json.loads(request.content)
            if body['method'] == 'initialize':
                assert body['params']['clientInfo']['name'] == 'L.E.O.'
                return self.answer(body['id'], {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}}}, **{'mcp-session-id': 'session-1'})
            assert request.headers['mcp-session-id'] == 'session-1'
            if 'id' not in body:
                return httpx.Response(202)
            if body['method'] == 'tools/list':
                cursor = body['params'].get('cursor')
                return self.answer(body['id'], {'tools': TOOLS[2:]} if cursor else {'tools': TOOLS[:2], 'nextCursor': 'page-2'})
            if body['method'] == 'tools/call':
                name, args = body['params']['name'], body['params']['arguments']
                self.calls.append((name, args))
                if name == 'create_issue':
                    return self.answer(body['id'], {'content': [{'type': 'text', 'text': f"Created LIN-7: {args['title']}"}]})
                return self.answer(body['id'], {'content': [{'type': 'text', 'text': '2 issues found'}, {'type': 'image', 'mimeType': 'image/png', 'data': 'AAA'}]})
        if request.url.host == 'auth.example.com':
            if path == '/.well-known/oauth-authorization-server':
                meta = {'issuer': 'https://auth.example.com', 'authorization_endpoint': 'https://auth.example.com/authorize',
                        'token_endpoint': 'https://auth.example.com/token', 'code_challenge_methods_supported': ['S256']}
                if self.registration:
                    meta['registration_endpoint'] = 'https://auth.example.com/register'
                return httpx.Response(200, json=meta)
            if path == '/register':
                self.registered.append(json.loads(request.content))
                return httpx.Response(201, json={'client_id': 'dynamic-client'})
            if path == '/token':
                form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
                assert form['resource'] == MCP_URL
                if form['grant_type'] == 'refresh_token':
                    assert form['refresh_token'] == 'refresh-1'
                    self.refreshes += 1
                    self.valid.add('access-2')
                    return httpx.Response(200, json={'access_token': 'access-2', 'expires_in': 3600})
                if base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'].encode()).digest()).rstrip(b'=').decode() != self.challenge:
                    return httpx.Response(400, json={'error': 'invalid_grant'})
                self.valid.add('access-1')
                return httpx.Response(200, json={'access_token': 'access-1', 'refresh_token': 'refresh-1', 'expires_in': 3600})
        return httpx.Response(404, json={'error': f'unexpected {url}'})


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """Public names resolve to a public address; intranet names to a private one."""
    def resolve(host, port, *args, **kwargs):
        address = '10.0.0.5' if host.endswith('.corp') else '169.254.169.254' if host == 'metadata.example.com' else '93.184.216.34'
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 0))]
    monkeypatch.setattr(socket, 'getaddrinfo', resolve)


def connector_client(store, server, session=None):
    client = TestClient(create_app(store.config, store, mcp_transport=httpx.MockTransport(server)))
    client.cookies.set('leo_session', session or store.user_session_token)
    return client


def navigation(page):
    return re.search(r'url=([^"]+)"', page.text)[1].replace('&amp;', '&')


@pytest.mark.parametrize('sse', [False, True])
def test_token_connector_lists_every_page_of_tools(store, sse):
    server = FakeMCP(auth='token', sse=sse)
    with connector_client(store, server) as client:
        made = client.post('/api/connectors', json={'name': 'Linear', 'url': MCP_URL, 'auth': 'token', 'token': 'tok-123'}).json()
    assert made['status'] == 'connected' and made['signed_in'] and 'secret' not in made and 'tok-123' not in json.dumps(made)
    assert [t['name'] for t in made['tools']] == ['search_issues', 'create_issue', 'odd']
    assert made['tools'][0]['read_only'] and not made['tools'][1]['read_only']
    assert made['permissions'] == {'search_issues': 'ask', 'create_issue': 'ask', 'odd': 'ask'}


def test_a_rejected_token_is_saved_with_an_error(store):
    with connector_client(store, FakeMCP(auth='token')) as client:
        made = client.post('/api/connectors', json={'name': 'Linear', 'url': MCP_URL, 'auth': 'token', 'token': 'wrong'}).json()
        assert made['status'] == 'error' and 'refused the token' in made['error']
        assert client.put(f"/api/connectors/{made['id']}", json={'token': 'tok-123'}).status_code == 200
        assert client.post(f"/api/connectors/{made['id']}/refresh").json()['status'] == 'connected'


def test_connector_addresses_must_be_public_https(store):
    with connector_client(store, FakeMCP()) as client:
        for url in ('http://mcp.example.com/mcp', 'https://wiki.corp/mcp', 'https://metadata.example.com/mcp', 'https://user:pw@mcp.example.com/mcp'):
            assert client.post('/api/connectors', json={'name': 'X', 'url': url}).status_code == 400, url
    store.config.mcp_allow_private = True
    with connector_client(store, FakeMCP()) as client:
        assert client.post('/api/connectors', json={'name': 'Wiki', 'url': 'http://wiki.corp/mcp'}).status_code == 201


def test_oauth_connector_registers_signs_in_and_refreshes(store):
    server = FakeMCP(auth='oauth')
    with connector_client(store, server) as client:
        made = client.post('/api/connectors', json={'name': 'Notion', 'url': MCP_URL, 'auth': 'oauth'}).json()
        assert made['status'] == 'sign_in' and not made['signed_in']
        start = client.get(f"/api/connectors/{made['id']}/oauth/start", follow_redirects=False)
        assert start.status_code == 307
        query = parse_qs(urlsplit(start.headers['location']).query)
        assert start.headers['location'].startswith('https://auth.example.com/authorize?')
        assert query['client_id'] == ['dynamic-client'] and query['resource'] == [MCP_URL] and query['code_challenge_method'] == ['S256']
        assert query['redirect_uri'] == ['http://testserver/api/connectors/oauth/callback']
        assert server.registered[0]['redirect_uris'] == ['http://testserver/api/connectors/oauth/callback']
        server.challenge = query['code_challenge'][0]
        # The provider's redirect carries no SameSite=Strict session cookie; the encrypted sign-in cookie identifies the user.
        client.cookies.delete('leo_session')
        page = client.get('/api/connectors/oauth/callback', params={'code': 'c0de', 'state': query['state'][0]})
        assert navigation(page) == f"/?settings=connectors&connected={made['id']}"
        client.cookies.set('leo_session', store.user_session_token)
        listed = client.get('/api/connectors').json()[0]
    assert listed['status'] == 'connected' and listed['signed_in'] and len(listed['tools']) == 3
    # An access token the server stops accepting is refreshed once, transparently.
    server.valid.discard('access-1')
    with connector_client(store, server) as client:
        assert client.post(f"/api/connectors/{made['id']}/refresh").json()['status'] == 'connected'
    assert server.refreshes == 1


def test_oauth_without_registration_asks_for_a_client_id(store):
    server = FakeMCP(auth='oauth', registration=False)
    with connector_client(store, server) as client:
        made = client.post('/api/connectors', json={'name': 'Corp', 'url': MCP_URL, 'auth': 'oauth'}).json()
        page = client.get(f"/api/connectors/{made['id']}/oauth/start", follow_redirects=False)
        assert navigation(page) == '/?settings=connectors&error=needs_client'
        assert client.get('/api/connectors').json()[0]['needs_client'] is True
        client.put(f"/api/connectors/{made['id']}", json={'client_id': 'pasted-id', 'client_secret': 'pasted-secret'})
        start = client.get(f"/api/connectors/{made['id']}/oauth/start", follow_redirects=False)
        assert parse_qs(urlsplit(start.headers['location']).query)['client_id'] == ['pasted-id']


def test_a_forged_connector_callback_is_refused(store):
    with connector_client(store, FakeMCP(auth='oauth')) as client:
        made = client.post('/api/connectors', json={'name': 'Notion', 'url': MCP_URL, 'auth': 'oauth'}).json()
        client.get(f"/api/connectors/{made['id']}/oauth/start", follow_redirects=False)
        page = client.get('/api/connectors/oauth/callback', params={'code': 'c0de', 'state': 'forged'})
        assert navigation(page) == '/?settings=connectors&error=failed'
        assert client.get('/api/connectors').json()[0]['signed_in'] is False


def test_permissions_and_isolation(store):
    server = FakeMCP()
    with connector_client(store, server) as client:
        made = client.post('/api/connectors', json={'name': 'Linear', 'url': MCP_URL}).json()
        edited = client.put(f"/api/connectors/{made['id']}", json={'permissions': {'search_issues': 'allow', 'odd': 'deny'}}).json()
        assert edited['permissions'] == {'search_issues': 'allow', 'create_issue': 'ask', 'odd': 'deny'}
        assert client.put(f"/api/connectors/{made['id']}", json={'permissions': {'nope': 'allow'}}).status_code == 400
    other = store.create_user('colleague', Auth.hash_password('colleague-pass'))
    with connector_client(store, server, Auth(store, store.config).create_session(other['id'])) as stranger:
        assert stranger.get('/api/connectors').json() == []
        assert stranger.put(f"/api/connectors/{made['id']}", json={'enabled': False}).status_code == 404
        assert stranger.delete(f"/api/connectors/{made['id']}").status_code == 404
        assert stranger.post('/api/runs', json={'prompt': 'hi', 'connectors': [made['id']], 'request_id': 'stranger-run'}).status_code == 400


def test_tool_specs_namespace_and_skip_denied_or_unusable_tools(store):
    with connector_client(store, FakeMCP()) as client:
        made = client.post('/api/connectors', json={'name': 'Linear Prod!', 'url': MCP_URL}).json()
        client.put(f"/api/connectors/{made['id']}", json={'permissions': {'search_issues': 'deny'}})
    specs, index, skipped = tool_specs([store.get_connector(made['id'], store.user_id)])
    assert [s['name'] for s in specs] == ['linear_prod__create_issue'] and specs[0]['description'].startswith('[Linear Prod!]')
    assert index == {'linear_prod__create_issue': (made['id'], 'create_issue')} and skipped == ['Linear Prod! · odd']


def test_tool_results_become_text():
    assert result_text({'content': [{'type': 'text', 'text': 'hi'}, {'type': 'image', 'mimeType': 'image/png'}]}) == 'hi\n[image (image/png) omitted]'
    assert result_text({'content': [], 'structuredContent': {'n': 1}}) == '{"n": 1}'
    assert result_text({'content': [{'type': 'text', 'text': 'x' * 30000}]}).endswith('[10000 characters omitted]')


# ---------------- the built-in browser (Playwright MCP that start.sh runs on this computer) ----------------

# As start.sh makes it: a new secret in the path at every launch. Only the redacted form may ever be shown or stored.
SECRET = 'a1' * 32
BROWSER_URL = f'http://127.0.0.1:8931/{SECRET}/mcp'
SHOWN_URL = 'http://127.0.0.1:8931/…/mcp'
BROWSER_TOOLS = ['browser_navigate', 'browser_snapshot', 'browser_take_screenshot', 'browser_click', 'browser_type', 'browser_evaluate']


class FakeBrowser:
    """Playwright MCP on loopback: a session and a tool list."""

    def __init__(self, tools=BROWSER_TOOLS):
        self.tools, self.lists, self.urls = tools, 0, []

    def __call__(self, request):
        assert request.url.host == '127.0.0.1', request.url
        self.urls.append(str(request.url))
        body = json.loads(request.content)
        if 'id' not in body:
            return httpx.Response(202)
        if body['method'] == 'initialize':
            result = {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}}}
            return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': result}, headers={'mcp-session-id': 'browser-1'})
        if body['method'] == 'tools/list':
            self.lists += 1
            tools = [{'name': name, 'description': name, 'inputSchema': {'type': 'object', 'properties': {}}} for name in self.tools]
            return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': {'tools': tools}})
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': {'content': [{'type': 'text', 'text': 'ok'}]}})


def test_builtin_browser_appears_for_every_user(store):
    store.config.browser_url = BROWSER_URL
    server = FakeBrowser()
    with connector_client(store, server) as client:
        [browser] = client.get('/api/connectors').json()
        assert len(client.get('/api/connectors').json()) == 1, 'listing twice does not add a second browser'
    assert browser['name'] == 'Browser' and browser['builtin'] == 'browser' and browser['url'] == SHOWN_URL
    assert browser['auth'] == 'none' and browser['enabled'] and browser['status'] == 'connected'
    assert [t['name'] for t in browser['tools']] == BROWSER_TOOLS and server.lists == 1
    other = store.create_user('colleague', Auth.hash_password('colleague-pass'))
    with connector_client(store, server, Auth(store, store.config).create_session(other['id'])) as colleague:
        [theirs] = colleague.get('/api/connectors').json()
    assert theirs['builtin'] == 'browser' and theirs['id'] != browser['id']


def test_builtin_browser_that_cannot_be_reached_is_listed_with_an_error(store):
    store.config.browser_url = BROWSER_URL
    with connector_client(store, lambda request: httpx.Response(503)) as client:
        [browser] = client.get('/api/connectors').json()
    assert browser['builtin'] == 'browser' and browser['status'] == 'error' and browser['error'] and browser['tools'] == []


def test_builtin_browser_follows_a_new_url(store):
    store.config.browser_url = BROWSER_URL
    with connector_client(store, FakeBrowser()) as client:
        [before] = client.get('/api/connectors').json()
        store.config.browser_url = f"http://127.0.0.1:9100/{'b2' * 32}/mcp"
        [after] = client.get('/api/connectors').json()
    assert after['id'] == before['id'] and after['url'] == 'http://127.0.0.1:9100/…/mcp' and after['tools'] == before['tools']


async def test_builtin_browser_after_a_restart_works_without_listing_first(store):
    """Each launch makes a new secret. A chat run or a CLI call made before anything lists connectors again (a tab left
    open, a CLI synced before the restart) still reaches the browser: its address comes from the config at call time."""
    from types import SimpleNamespace

    from backend import connector_sessions
    from backend.chat_tools import run_tool
    from backend.connectors import Connectors
    from .test_cli_server import sign_in_device

    store.config.browser_url = BROWSER_URL
    server = FakeBrowser()
    with connector_client(store, server) as client:
        [browser] = client.get('/api/connectors').json()
        _, token = sign_in_device(client, store)
    restarted = f"http://127.0.0.1:8931/{'c3' * 32}/mcp"
    store.config.browser_url = restarted  # ./start.sh again: no list, no sync in between.
    server.urls.clear()

    stored = store.get_connector(browser['id'], store.user_id)
    hub = Connectors(store, httpx.MockTransport(server))
    assert (await hub.call(stored, 'browser_snapshot', {}))['text'] == 'ok'
    assert (await hub.call(stored, 'browser_snapshot', {}, scope='run:restart'))['text'] == 'ok'
    await connector_sessions.POOL.close_scope('run:restart')

    run = SimpleNamespace(store=store, user_id=store.user_id, id='restart-run', transport=httpx.MockTransport(server),
                          status=lambda *args: None)
    index = {'browser__browser_snapshot': (browser['id'], 'browser_snapshot')}
    outcome = await run_tool(run, 'answer', {'id': 'c1', 'name': 'browser__browser_snapshot', 'arguments': {}}, index)
    await connector_sessions.POOL.close_scope('run:restart-run')
    assert outcome['status'] == 'done' and outcome['text'] == 'ok'

    with TestClient(create_app(store.config, store, mcp_transport=httpx.MockTransport(server))) as cli:
        headers = {'Authorization': f'Bearer {token}'}
        path = f"/api/cli/connectors/{browser['id']}/call"
        assert cli.post(path, headers=headers, json={'tool': 'browser_snapshot'}).json()['text'] == 'ok'
        assert cli.post(path, headers=headers, json={'tool': 'browser_snapshot', 'scope': 'p1'}).json()['text'] == 'ok'
    assert server.urls and all(url == restarted for url in server.urls), 'every call went to the new address'

    # A connector of the user's own at the new address does not borrow the built-in's exception.
    from backend.mcp_client import MCPError
    impostor = store.create_connector(store.user_id, {'name': 'Browser', 'url': restarted, 'auth': 'none', 'enabled': True,
                                                      'tools': stored['tools'], 'permissions': {'browser_snapshot': 'allow'}})
    server.urls.clear()
    for scope in (None, 'run:impostor'):
        with pytest.raises(MCPError, match='must start with https://'):
            await hub.call(impostor, 'browser_snapshot', {}, scope=scope)
    with TestClient(create_app(store.config, store, mcp_transport=httpx.MockTransport(server))) as cli:
        called = cli.post(f"/api/cli/connectors/{impostor['id']}/call", headers={'Authorization': f'Bearer {token}'},
                          json={'tool': 'browser_snapshot', 'scope': 'p2'})
        assert called.status_code == 502 and 'must start with https://' in called.json()['detail']
    assert server.urls == []


def test_browser_secret_is_never_stored_or_shown(store):
    from .test_cli_server import anonymous, sign_in_device

    store.config.browser_url = BROWSER_URL
    server = FakeBrowser()
    with connector_client(store, server) as client:
        listed = client.get('/api/connectors')
        [browser] = listed.json()
        _, token = sign_in_device(client, store)
        edited = client.put(f"/api/connectors/{browser['id']}", json={'permissions': {'browser_click': 'allow'}})
        refreshed = client.post(f"/api/connectors/{browser['id']}/refresh")
        catalog = client.get('/api/connectors/catalog')
    with anonymous(store) as cli:
        synced = cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {token}'})
    for response in (listed, edited, refreshed, catalog, synced):
        assert response.status_code == 200 and SECRET not in response.text, response.request.url
    [shown] = [c for c in synced.json()['connectors'] if c['id'] == browser['id']]
    assert shown['url'] == SHOWN_URL
    assert SECRET not in store.get_connector(browser['id'], store.user_id)['url'], 'not stored either'


def test_builtin_browser_saved_with_an_old_secret_is_cleaned_up(store):
    """Installs from before this change stored the launch's full address; it is never shown and is overwritten on sight."""
    from backend.connectors import ensure_builtin_browser, public

    old = f"http://127.0.0.1:8931/{'d4' * 32}/mcp"
    store.config.browser_url = BROWSER_URL
    browser = ensure_builtin_browser(store, store.user_id)
    store.update_connector(browser['id'], store.user_id, config={'url': old})
    assert public(store.get_connector(browser['id'], store.user_id))['url'] == SHOWN_URL
    with connector_client(store, FakeBrowser()) as client:
        [listed] = client.get('/api/connectors').json()
    assert listed['url'] == SHOWN_URL and store.get_connector(browser['id'], store.user_id)['url'] == SHOWN_URL


def test_builtin_browser_cannot_be_deleted_but_can_be_disabled(store):
    store.config.browser_url = BROWSER_URL
    with connector_client(store, FakeBrowser()) as client:
        [browser] = client.get('/api/connectors').json()
        refused = client.delete(f"/api/connectors/{browser['id']}")
        assert refused.status_code == 400 and refused.json()['detail'] == 'The built-in browser can be switched off but not removed'
        assert client.put(f"/api/connectors/{browser['id']}", json={'enabled': False}).status_code == 200
        [listed] = client.get('/api/connectors').json()
    assert listed['id'] == browser['id'] and listed['enabled'] is False, 'switched off stays off'


def test_builtin_browser_hidden_without_browser_url(store):
    from types import SimpleNamespace

    from backend.chat_tools import active_connectors
    from .test_cli_server import anonymous, sign_in_device

    store.config.browser_url = BROWSER_URL
    with connector_client(store, FakeBrowser()) as client:
        [browser] = client.get('/api/connectors').json()
        _, token = sign_in_device(client, store)
    run = SimpleNamespace(store=store, user_id=store.user_id, state={'connectors': [browser['id']]})
    assert [c['id'] for c in active_connectors(run)] == [browser['id']]
    with anonymous(store) as cli:
        assert [c['id'] for c in cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {token}'}).json()['connectors']] == [browser['id']]

    store.config.browser_url = ''
    with connector_client(store, FakeBrowser()) as client:
        assert client.get('/api/connectors').json() == []
    assert active_connectors(run) == []
    with anonymous(store) as cli:
        headers = {'Authorization': f'Bearer {token}'}
        assert cli.get('/api/cli/sync', headers=headers).json()['connectors'] == []
        called = cli.post(f"/api/cli/connectors/{browser['id']}/call", headers=headers, json={'tool': 'browser_snapshot'})
        assert called.status_code == 404


async def test_private_url_allowed_only_for_the_configured_browser(store):
    from backend.connectors import Connectors, ensure_builtin_browser
    from backend.mcp_client import MCPError

    store.config.browser_url = BROWSER_URL
    assert not store.config.mcp_allow_private
    hub = Connectors(store, httpx.MockTransport(FakeBrowser()))
    builtin = ensure_builtin_browser(store, store.user_id)
    await hub.check(builtin)
    assert (await hub.call(builtin, 'browser_snapshot', {}))['text'] == 'ok'
    assert (await hub.call(builtin, 'browser_snapshot', {}, scope='run:browser-test'))['text'] == 'ok'
    from backend import connector_sessions
    await connector_sessions.POOL.close_scope('run:browser-test')
    # The same address on a connector the user made, even one called Browser, is refused like any private address.
    impostor = store.create_connector(store.user_id, {'name': 'Browser', 'url': BROWSER_URL, 'auth': 'none', 'enabled': True})
    with pytest.raises(MCPError):
        await hub.check(impostor)
    with pytest.raises(MCPError, match='Blocked'):
        await hub.check({**impostor, 'url': 'https://127.0.0.1:8931/mcp'})
    # The built-in connects only to the configured address, whatever URL a row holds.
    assert await hub.check({**builtin, 'url': 'https://127.0.0.1:9999/mcp'}) == BROWSER_URL
    store.config.browser_url = ''
    with pytest.raises(MCPError, match='not running'):
        await hub.check(builtin)
    # Nobody can mark their own connector as built-in.
    with connector_client(store, FakeBrowser()) as client:
        made = client.post('/api/connectors', json={'name': 'Browser', 'url': MCP_URL, 'builtin': 'browser'})
        assert made.status_code == 422
        assert client.put(f"/api/connectors/{impostor['id']}", json={'builtin': 'browser'}).status_code == 422


async def test_browser_tool_permissions_default_by_kind(store):
    from backend.connectors import BROWSER_ALLOW, Connectors, default_permission, ensure_builtin_browser

    assert {'browser_navigate', 'browser_snapshot', 'browser_take_screenshot'} <= BROWSER_ALLOW
    assert not BROWSER_ALLOW & {'browser_click', 'browser_type', 'browser_evaluate', 'browser_run_code_unsafe', 'browser_file_upload'}
    store.config.browser_url = BROWSER_URL
    hub = Connectors(store, httpx.MockTransport(FakeBrowser()))
    builtin = ensure_builtin_browser(store, store.user_id)
    store.update_connector(builtin['id'], store.user_id, config={'permissions': {'browser_snapshot': 'deny'}})
    refreshed = await hub.refresh_tools(store.get_connector(builtin['id'], store.user_id))
    assert refreshed['permissions'] == {'browser_navigate': 'allow', 'browser_snapshot': 'deny', 'browser_take_screenshot': 'allow',
                                        'browser_click': 'ask', 'browser_type': 'ask', 'browser_evaluate': 'ask'}
    assert default_permission({'name': 'Browser', 'url': BROWSER_URL}, {'name': 'browser_snapshot'}) == 'ask', 'only the built-in'


async def test_blocked_browser_tools_are_never_listed_or_callable(store):
    """Running code in the browser server and handing local files to a page stay off the built-in browser, even if a
    stored tool list or a saved "allow" says otherwise (defence in depth behind deploy/browser/server.js)."""
    from backend import connector_sessions
    from backend.connectors import BROWSER_BLOCK, Connectors, ensure_builtin_browser, tool_specs
    from backend.mcp_client import MCPError
    from .test_cli_server import anonymous, sign_in_device

    assert BROWSER_BLOCK == {'browser_run_code_unsafe', 'browser_file_upload', 'browser_drop'}
    store.config.browser_url = BROWSER_URL
    server = FakeBrowser(BROWSER_TOOLS + sorted(BROWSER_BLOCK))
    with connector_client(store, server) as client:
        [listed] = client.get('/api/connectors').json()
        _, token = sign_in_device(client, store)
        assert not {t['name'] for t in listed['tools']} & BROWSER_BLOCK and not set(listed['permissions']) & BROWSER_BLOCK
        refused = client.put(f"/api/connectors/{listed['id']}", json={'permissions': {'browser_run_code_unsafe': 'allow'}})
        assert refused.status_code == 400
    stored = store.get_connector(listed['id'], store.user_id)
    assert not {t['name'] for t in stored['tools']} & BROWSER_BLOCK

    # A connector saved before the block (or edited in the database) with the tools listed and allowed.
    tools = stored['tools'] + [{'name': name, 'description': name, 'input_schema': {'type': 'object'}, 'read_only': False,
                                'destructive': True} for name in sorted(BROWSER_BLOCK)]
    permissions = {**stored['permissions'], **{name: 'allow' for name in BROWSER_BLOCK}}
    store.update_connector(stored['id'], store.user_id, config={'tools': tools, 'permissions': permissions})
    forced = store.get_connector(stored['id'], store.user_id)
    specs, index, _ = tool_specs([forced])
    assert not {tool for _, tool in index.values()} & BROWSER_BLOCK
    with connector_client(store, server) as client:
        [listed] = client.get('/api/connectors').json()
    assert not {t['name'] for t in listed['tools']} & BROWSER_BLOCK and not set(listed['permissions']) & BROWSER_BLOCK

    hub = Connectors(store, httpx.MockTransport(server))
    for name in BROWSER_BLOCK:
        with pytest.raises(MCPError, match='not available'):
            await hub.call(forced, name, {})
        with pytest.raises(MCPError, match='not available'):
            await hub.call(forced, name, {}, scope='run:blocked-test')
    await connector_sessions.POOL.close_scope('run:blocked-test')
    assert (await hub.call(forced, 'browser_snapshot', {}))['text'] == 'ok'

    with anonymous(store) as cli:
        headers = {'Authorization': f'Bearer {token}'}
        synced = cli.get('/api/cli/sync', headers=headers).json()['connectors']
        assert not {t['name'] for c in synced for t in c['tools']} & BROWSER_BLOCK
        for name in BROWSER_BLOCK:
            called = cli.post(f"/api/cli/connectors/{forced['id']}/call", headers=headers, json={'tool': name, 'scope': 's'})
            assert called.status_code == 403
