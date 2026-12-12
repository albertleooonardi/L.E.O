"""Model connections cannot reach the server's internal network on a shared server (production review 3.4)."""
import socket

import httpx
import pytest

from backend import model_urls
from backend.config import Config
from backend.model_urls import BlockedURL, check_model_url
from backend.worker import process_one

from .conftest import add_provider, make_run, sse_response

PUBLIC = '93.184.215.14'
NAMES = {'api.example.com': PUBLIC, 'rebind.example.com': '10.0.0.7', 'local.test': '127.0.0.1',
         '2852039166': '169.254.169.254', 'leo-router-u1': '172.20.0.5'}


def resolver(host, port, *args, **kwargs):
    if host not in NAMES:
        raise socket.gaierror('unknown host')
    family = socket.AF_INET6 if ':' in NAMES[host] else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, '', (NAMES[host], 0))]


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    monkeypatch.setattr(model_urls.socket, 'getaddrinfo', resolver)


@pytest.mark.parametrize('url', [
    'http://127.0.0.1:11434/v1', 'http://localhost:8100', 'http://sandboxd:8100', 'http://postgres:5432',
    'http://[fd00:ec2::254]/v1', 'http://[::1]:20128/v1', 'http://2852039166/latest', 'http://169.254.169.254/v1',
    'http://rebind.example.com/v1', 'http://10.1.2.3/v1', 'http://[::ffff:127.0.0.1]/v1'])
async def test_private_and_unresolvable_addresses_are_blocked(url):
    with pytest.raises(BlockedURL, match='public addresses'):
        await check_model_url(url, allow_private=False)


async def test_public_addresses_pass():
    await check_model_url('https://api.example.com/v1', allow_private=False)
    await check_model_url(f'http://{PUBLIC}/v1', allow_private=False)


async def test_the_users_own_router_and_the_private_switch_pass():
    await check_model_url('http://leo-router-u1:20128/v1', False, trusted=('http://leo-router-u1:20128', None))
    with pytest.raises(BlockedURL):
        await check_model_url('http://leo-router-u1:20129/v1', False, trusted=('http://leo-router-u1:20128',))
    await check_model_url('http://127.0.0.1:11434/v1', allow_private=True)


def test_private_models_are_allowed_by_default_only_on_loopback_installs(tmp_path, monkeypatch):
    monkeypatch.delenv('LEO_ALLOW_PRIVATE_MODELS', raising=False)
    assert Config(data_dir=tmp_path).allow_private_models is True
    assert Config(data_dir=tmp_path, api_token='owner-token').allow_private_models is False
    monkeypatch.setenv('LEO_ALLOW_PRIVATE_MODELS', '1')
    assert Config(data_dir=tmp_path, api_token='owner-token').allow_private_models is True
    monkeypatch.setenv('LEO_ALLOW_PRIVATE_MODELS', '0')
    assert Config(data_dir=tmp_path).allow_private_models is False


def connection(base_url):
    return {'name': 'Mine', 'protocol': 'openai', 'base_url': base_url, 'model': 'm', 'free': True}


def test_api_refuses_to_save_or_call_a_private_model_address(client, store):
    store.config.allow_private_models = False
    refused = client.post('/api/connections', json=connection('http://sandboxd:8100'))
    assert refused.status_code == 400 and 'public addresses' in refused.json()['detail']
    saved = client.post('/api/connections', json=connection('https://api.example.com/v1'))
    assert saved.status_code == 201, saved.text
    edited = client.put(f"/api/connections/{saved.json()['id']}", json=connection('http://127.0.0.1:5432'))
    assert edited.status_code == 400

    # Saved before this check existed (or while private addresses were allowed): the server still will not call it.
    store.config.allow_private_models = True
    old = client.post('/api/connections', json=connection('http://10.0.0.9/v1')).json()
    store.config.allow_private_models = False
    for path in ('test', 'discover'):
        response = client.post(f"/api/connections/{old['id']}/{path}")
        assert response.status_code == 400 and 'public addresses' in response.json()['detail'], path


def test_api_allows_the_users_own_router(client, store):
    store.config.allow_private_models = False
    store.save_router(store.user_id, 'http://leo-router-u1:20128', 'p' * 24)
    assert client.post('/api/connections', json=connection('http://leo-router-u1:20128/v1')).status_code == 201


async def test_a_run_never_calls_a_private_model_address(store):
    add_provider(store)  # http://local.test/v1, which resolves to 127.0.0.1 here
    store.config.allow_private_models = False
    run = make_run(store)
    called = []

    def handler(request):
        called.append(str(request.url))
        return sse_response('hello')

    await process_one(store, 'w1', httpx.MockTransport(handler))
    result = store.get_run(run['id'], store.user_id)
    assert not called
    assert result['status'] == 'failed' and 'public addresses' in result['error'], result['error']


async def test_a_run_calls_a_public_model_address(store):
    add_provider(store)
    store.config.allow_private_models = False
    NAMES['local.test'] = PUBLIC
    try:
        run = make_run(store)
        await process_one(store, 'w1', httpx.MockTransport(lambda request: sse_response('hello')))
    finally:
        NAMES['local.test'] = '127.0.0.1'
    assert store.get_run(run['id'], store.user_id)['status'] == 'completed'
