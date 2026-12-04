"""The server side of L.E.O.C.O.D.E: device login, model sync, usage reports, and device revocation."""
import time
import uuid

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.schemas import Connection, RunInput
from .conftest import add_provider


def anonymous(store):
    return TestClient(create_app(store.config, store))


def sign_in_device(client, store, name='laptop'):
    """Run the device flow: the CLI asks for a code, the signed-in user allows it, the CLI collects its token."""
    with anonymous(store) as cli:
        started = cli.post('/api/cli/device', json={'device_name': name}).json()
        assert cli.post('/api/cli/token', json={'device_code': started['device_code']}).json() == {'status': 'pending'}
        assert client.get(f"/api/cli/device/{started['user_code']}").json()['device_name'] == name
        assert client.post(f"/api/cli/device/{started['user_code']}", json={'approve': True}).status_code == 200
        token = cli.post('/api/cli/token', json={'device_code': started['device_code']}).json()
        assert token['status'] == 'approved' and len(token['token']) > 30
        assert cli.post('/api/cli/token', json={'device_code': started['device_code']}).json() == {'status': 'expired'}, 'single use'
    return started, token['token']


def test_device_login_shows_a_readable_code_and_link(client, store):
    with anonymous(store) as cli:
        started = cli.post('/api/cli/device', json={'device_name': 'macbook'}).json()
    code = started['user_code']
    assert len(code) == 9 and code[4] == '-' and not set(code) & set('01IO')
    assert started['verification_url'] == f'http://testserver/cli?code={code}' and started['expires_in'] == 600


def test_device_login_allow_then_sync_models_with_keys(client, store):
    add_provider(store, api_key='sk-local-test')
    _, token = sign_in_device(client, store)
    with anonymous(store) as cli:
        synced = cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {token}'}).json()
    [model] = synced['connections']
    assert model['api_key'] == 'sk-local-test' and model['model'] == 'test-model' and 'secret' not in model
    assert (model['score'], model['score_source']) == (55, 'guess')
    assert synced['device']['name'] == 'laptop' and synced['user']['username'] == 'testuser'
    assert synced['preferences']['routing'] and {s['id'] for s in synced['skills']} >= {'general', 'coding'}
    assert [d['name'] for d in client.get('/api/cli/devices').json()] == ['laptop']


def test_denied_and_expired_logins_give_no_token(client, store):
    with anonymous(store) as cli:
        denied = cli.post('/api/cli/device', json={'device_name': 'stranger'}).json()
        client.post(f"/api/cli/device/{denied['user_code']}", json={'approve': False})
        assert cli.post('/api/cli/token', json={'device_code': denied['device_code']}).json() == {'status': 'denied'}
        assert client.post(f"/api/cli/device/{denied['user_code']}", json={'approve': True}).status_code == 409
        late = cli.post('/api/cli/device', json={'device_name': 'slow'}).json()
        store.create_cli_login('unused-digest', 'WXYZ-2345', 'x', time.time() + 600)
        from backend.store import cli_logins
        from sqlalchemy import update
        with store.engine.begin() as db:
            db.execute(update(cli_logins).values(expires_at=time.time() - 1))
        assert cli.post('/api/cli/token', json={'device_code': late['device_code']}).json() == {'status': 'expired'}
        assert client.post(f"/api/cli/device/{late['user_code']}", json={'approve': True}).status_code == 404
        assert cli.post('/api/cli/token', json={'device_code': 'not-a-real-device-code'}).json() == {'status': 'expired'}


def test_a_device_token_only_opens_the_cli_endpoints(client, store):
    _, token = sign_in_device(client, store)
    with anonymous(store) as cli:
        bearer = {'Authorization': f'Bearer {token}'}
        assert cli.get('/api/conversations', headers=bearer).status_code == 401
        assert cli.get('/api/auth/me', headers=bearer).status_code == 401
        assert cli.get('/api/cli/sync').status_code == 401
        assert cli.get('/api/cli/sync', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    # A browser session is not a device either.
    assert client.get('/api/cli/sync').status_code == 401


def test_per_user_router_models_are_relayed_without_their_key(client, store, monkeypatch):
    from backend.ninerouter import NineRouter

    expected_quota = [{"window": "Session", "percent_left": 62, "reset_at": None}]

    async def codex_quota(router):
        assert router.url == 'http://leo-router-x:20128'
        return expected_quota

    monkeypatch.setattr(NineRouter, 'codex_quota', codex_quota)
    store.save_router(store.user_id, 'http://leo-router-x:20128', 'p' * 24)
    store.save_connection(Connection(name='ChatGPT (Codex) · gpt-5', base_url='http://leo-router-x:20128/v1', model='cx/gpt-5', free=True,
                                     api_key='sk-9r').model_dump(), user_id=store.user_id)
    add_provider(store, api_key='sk-local-test')
    _, token = sign_in_device(client, store)
    with anonymous(store) as cli:
        synced = cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {token}'}).json()
    assert [c['model'] for c in synced['connections']] == ['test-model']
    [relayed] = synced['relayed']
    # Called through /api/cli/relay/<id>: neither the router's address nor its key goes to the laptop.
    assert relayed['model'] == 'cx/gpt-5' and 'base_url' not in relayed and 'api_key' not in relayed and 'secret' not in relayed
    assert synced['codex_quota'] == expected_quota
    assert 'sk-9r' not in str(synced)


def test_usage_reports_reach_the_usage_page(client, store):
    _, token = sign_in_device(client, store)
    entry = {'session': 's1', 'model': 'gpt-x', 'connection': 'OpenRouter', 'calls': 3, 'input_tokens': 900, 'output_tokens': 120,
             'cost': 0.004, 'estimated': False, 'at': time.time()}
    with anonymous(store) as cli:
        assert cli.post('/api/cli/usage', json={'entries': [entry]}, headers={'Authorization': f'Bearer {token}'}).json() == {'ok': True, 'received': 1}
    cli_usage = client.get('/api/usage').json()['cli']
    assert cli_usage['totals'] == {'calls': 3, 'input_tokens': 900, 'output_tokens': 120, 'cost': 0.004}
    assert cli_usage['models'][0]['model'] == 'gpt-x'


def test_revoking_a_device_signs_it_out(client, store):
    _, token = sign_in_device(client, store)
    [device] = client.get('/api/cli/devices').json()
    assert client.delete(f"/api/cli/devices/{device['id']}").status_code == 200
    with anonymous(store) as cli:
        refused = cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {token}'})
        assert refused.status_code == 401 and 'leocode login' in refused.json()['detail']
    _, second = sign_in_device(client, store, 'desktop')
    with anonymous(store) as cli:
        assert cli.post('/api/cli/logout', headers={'Authorization': f'Bearer {second}'}).status_code == 200
        assert cli.get('/api/cli/sync', headers={'Authorization': f'Bearer {second}'}).status_code == 401
    assert client.get('/api/cli/devices').json() == []


def test_cli_rerank_skips_scored_models(client, store):
    """A model with a measured or chosen score keeps the tier that score gives, whatever its name suggests."""
    store.save_router(store.user_id, 'http://leo-router-x:20128', 'p' * 24)
    measured = store.save_connection(Connection(name='Measured', base_url='http://leo-router-x:20128/v1', model='cx/gpt-6-sol', free=True,
                                                tier='standard', api_key='k').model_dump(), user_id=store.user_id)
    store.save_measurement(measured['id'], 35, {}, 1.0)
    pinned = store.save_connection(Connection(name='Pinned', base_url='http://leo-router-x:20128/v1', model='cx/gpt-6-pro', free=True,
                                              tier='standard', score_override=50, api_key='k').model_dump(), user_id=store.user_id)
    named = store.save_connection(Connection(name='Named', base_url='http://leo-router-x:20128/v1', model='cx/gpt-6-max', free=True,
                                             tier='standard', api_key='k').model_dump(), user_id=store.user_id)
    _, token = sign_in_device(client, store)
    score(store, token, 'cx/gpt-6-max', 10)
    score(store, token, 'cx/gpt-6-max', None)
    with anonymous(store) as cli:
        answer = cli.post('/api/cli/connections/rerank', headers={'Authorization': f'Bearer {token}'})
    assert answer.status_code == 200 and answer.json()['changed'] == 1
    tiers = {c['id']: c['tier'] for c in store.list_connections(store.user_id)}
    assert tiers[measured['id']] == 'light' and tiers[pinned['id']] == 'standard' and tiers[named['id']] == 'strong'
    assert score(store, token, 'cx/gpt-6-max', None).json()['score'] == 75


def score(store, token, search, value):
    with anonymous(store) as cli:
        return cli.post('/api/cli/connections/score', json={'search': search, 'score': value}, headers={'Authorization': f'Bearer {token}'})


def add_model(store, name, model, tier='standard', **extra):
    return store.save_connection(Connection(name=name, base_url='http://example.test/v1', model=model, free=True, tier=tier, api_key='k',
                                            **extra).model_dump(), user_id=store.user_id)


def test_score_override_sets_and_reports(client, store):
    sol = add_model(store, 'Sol', 'gpt-5.6-sol')
    _, token = sign_in_device(client, store)
    answer = score(store, token, 'SOL', 85)
    assert answer.status_code == 200 and answer.json() == {'model': 'gpt-5.6-sol', 'score': 85, 'score_source': 'override'}
    stored = store.get_connection(sol['id'])
    assert stored['score_override'] == 85 and stored['tier'] == 'strong'
    assert score(store, token, 'sol', 101).status_code == 422, 'out of range is refused, not clamped'


def test_score_auto_clears_the_override(client, store):
    sol = add_model(store, 'Sol', 'gpt-5.6-sol', tier='light')
    _, token = sign_in_device(client, store)
    assert score(store, token, 'sol', 20).json()['score'] == 20
    answer = score(store, token, 'sol', None)
    assert answer.status_code == 200 and answer.json() == {'model': 'gpt-5.6-sol', 'score': 30, 'score_source': 'guess'}
    stored = store.get_connection(sol['id'])
    assert stored.get('score_override') is None and stored['tier'] == 'light'


def test_score_prefers_an_exact_match_over_longer_names(client, store):
    """The full id picks the plain model even though its variants contain it; a part shared by all three is still ambiguous."""
    plain = add_model(store, 'Codex · gpt-5.6-sol', 'cx/gpt-5.6-sol')
    long = add_model(store, 'Codex · gpt-5.6-sol[1m]', 'cx/gpt-5.6-sol[1m]')
    add_model(store, 'Codex · gpt-5.6-sol-review', 'cx/gpt-5.6-sol-review')
    _, token = sign_in_device(client, store)
    assert score(store, token, 'gpt-5.6-sol', 80).json()['model'] == 'cx/gpt-5.6-sol'
    assert score(store, token, 'CX/GPT-5.6-SOL', 81).json()['model'] == 'cx/gpt-5.6-sol', 'the whole id, any case'
    assert score(store, token, 'sol[1m]', 60).json()['model'] == 'cx/gpt-5.6-sol[1m]'
    assert score(store, token, 'sol', 50).status_code == 409
    assert store.get_connection(plain['id'])['score_override'] == 81 and store.get_connection(long['id'])['score_override'] == 60


def test_score_auto_restores_the_tier_from_before_the_override(client, store):
    """Two overrides in a row, then auto: the model is back to the guess for the tier it had before either."""
    sol = add_model(store, 'Sol', 'gpt-5.6-sol', tier='standard')
    _, token = sign_in_device(client, store)
    assert score(store, token, 'sol', 20).json()['score'] == 20
    assert score(store, token, 'sol', 90).json()['score'] == 90
    assert store.get_connection(sol['id'])['tier'] == 'strong'
    answer = score(store, token, 'sol', None)
    assert answer.status_code == 200 and answer.json() == {'model': 'gpt-5.6-sol', 'score': 55, 'score_source': 'guess'}
    stored = store.get_connection(sol['id'])
    assert stored['tier'] == 'standard' and stored.get('score_override') is None and stored.get('tier_before_override') is None


def test_score_auto_on_a_measured_model_uses_the_measurement(client, store):
    sol = add_model(store, 'Sol', 'gpt-5.6-sol', tier='standard')
    store.save_measurement(sol['id'], 80, {}, 1.0)
    _, token = sign_in_device(client, store)
    score(store, token, 'sol', 10)
    assert store.get_connection(sol['id'])['tier'] == 'light'
    answer = score(store, token, 'sol', None)
    assert answer.json() == {'model': 'gpt-5.6-sol', 'score': 80, 'score_source': 'measured'}
    assert store.get_connection(sol['id'])['tier'] == 'strong'


def test_editing_a_model_keeps_the_tier_from_before_its_override(client, store):
    sol = add_model(store, 'Sol', 'gpt-5.6-sol', tier='standard')
    _, token = sign_in_device(client, store)
    score(store, token, 'sol', 20)
    edited = {**store.get_connection(sol['id']), 'name': 'Sol 2'}
    store.save_connection(Connection(**{k: v for k, v in edited.items() if k in Connection.model_fields}).model_dump(), sol['id'], store.user_id)
    assert score(store, token, 'sol', None).json() == {'model': 'gpt-5.6-sol', 'score': 55, 'score_source': 'guess'}


def test_score_needs_exactly_one_match(client, store):
    add_model(store, 'Sol', 'gpt-5.6-sol')
    add_model(store, 'Luna', 'gpt-5.6-luna')
    other = store.create_user('someone-else', 'x' * 12)
    store.save_connection(Connection(name='Sun', base_url='http://example.test/v1', model='gpt-5.6-sun', free=True, api_key='k').model_dump(),
                          user_id=other['id'])
    _, token = sign_in_device(client, store)
    both = score(store, token, 'gpt', 50)
    assert both.status_code == 409 and 'Sol' in both.json()['detail'] and 'Luna' in both.json()['detail']
    missing = score(store, token, 'nope', 50)
    assert missing.status_code == 404 and missing.json()['detail'] == "No model matches 'nope'"
    assert score(store, token, 'sun', 50).status_code == 404, "another user's models are not found"


def test_auto_and_settings_share_owner_scoped_live_scoring(client, store, monkeypatch):
    from backend import scoring

    model = "ranked-model"
    body = dict(name="Ranked", model=model, base_url="http://example.test/v1", free=True, tier="strong")
    saved = client.post("/api/connections", json=body).json()
    path = "/api/connections/" + saved["id"]
    other = store.create_user("other", "")
    store.save_connection(Connection(**body).model_dump(), user_id=other["id"])
    for uid, status in ((store.user_id, "failed"), (other["id"], "completed")):
        run = store.create_run(RunInput(prompt="Example", request_id=str(uuid.uuid4())), uid)
        for _ in range(5):
            store.add_call(dict(id=str(uuid.uuid4()), run_id=run["id"], stage="answer", provider="Ranked", model=model,
                                status=status, input_tokens=0, output_tokens=0, reserved_tokens=0, reserved_cost=0, cost=0,
                                estimated=False, created_at=1.0))
    monkeypatch.setattr(scoring, "_rankings", {model: 50})
    assert client.put(path, json={**body, "score_override": 90}).json()["tier"] == "strong"
    _, token = sign_in_device(client, store)
    assert score(store, token, model, None).json() == {"model": model, "score": 35, "score_source": "ranking+live"}
    assert store.get_connection(saved["id"])["tier"] == "light"
    scoped = client.get("/api/connections").json()[0]
    assert (scoped["ok"], scoped["failed"], scoped["score"]) == (0, 5, 35)
    preview = client.post("/api/route", json={"prompt": "What is an API?"}).json()
    assert preview["candidates"][0]["tier"] == "light"
    monkeypatch.setattr(scoring, "_rankings", {})
    cleared = client.put(path, json={**body, "tier": "light", "score_override": None}).json()
    assert (cleared["tier"], cleared["score"], cleared["score_source"]) == ("standard", 60, "guess+live")
    assert score(store, token, model, None).json()["score"] == 60
