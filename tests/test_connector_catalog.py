from fastapi.testclient import TestClient

from backend.api import create_app
from backend.connector_catalog import CATALOG

CONTEXT7 = 'https://mcp.context7.com/mcp'


def test_catalog_entries_are_well_formed():
    assert CATALOG
    assert len({e['id'] for e in CATALOG}) == len(CATALOG)
    assert len({e['url'] for e in CATALOG}) == len(CATALOG)
    for entry in CATALOG:
        assert set(entry) == {'id', 'name', 'url', 'auth', 'description', 'verified'}, entry
        assert entry['url'].startswith('https://'), entry
        assert entry['auth'] in {'none', 'oauth'}, entry
        assert entry['name'] and entry['description'], entry
        if entry['auth'] == 'oauth':
            assert entry['verified'] is False, entry
    assert any(e['url'] == CONTEXT7 and e['auth'] == 'none' for e in CATALOG)


def test_catalog_marks_what_the_user_added(client, store):
    assert not any(e['added'] for e in client.get('/api/connectors/catalog').json())
    store.create_connector(store.user_id, {'name': 'Context7', 'url': CONTEXT7, 'auth': 'none', 'enabled': True,
                                           'status': 'connected', 'error': None, 'tools': [], 'permissions': {}})
    listed = client.get('/api/connectors/catalog').json()
    assert [e['id'] for e in listed] == [e['id'] for e in CATALOG]
    assert {e['url']: e['added'] for e in listed} == {e['url']: e['url'] == CONTEXT7 for e in CATALOG}


def test_catalog_needs_sign_in(store):
    with TestClient(create_app(store.config, store)) as anonymous:
        assert anonymous.get('/api/connectors/catalog').status_code == 401
