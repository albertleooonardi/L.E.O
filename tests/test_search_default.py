def test_empty_search_url_falls_back_to_the_builtin(store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    assert store.preferences()['search_url'] == 'http://127.0.0.1:8888'
    assert store.preferences(effective=False)['search_url'] == ''


def test_user_search_url_wins_and_clearing_returns_to_builtin(store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    prefs = store.preferences(effective=False)
    store.set_preferences({**prefs, 'search_url': 'http://search.example:8080'})
    assert store.preferences()['search_url'] == 'http://search.example:8080'
    store.set_preferences({**prefs, 'search_url': ''})
    assert store.preferences()['search_url'] == 'http://127.0.0.1:8888'


def test_settings_api_reports_default_without_saving_it(client, store):
    store.config.default_search_url = 'http://127.0.0.1:8888'
    body = client.get('/api/settings').json()
    assert body['search_url'] == '' and body['default_search_url'] == 'http://127.0.0.1:8888'
    body.pop('default_search_url')
    assert client.put('/api/settings', json=body).status_code == 200
    assert store.preferences(effective=False)['search_url'] == ''


def test_settings_round_trip_with_the_default_is_accepted_but_never_saved(client, store):
    """An older cached page sends back everything GET returned, default_search_url included: ignored, never stored."""
    store.config.default_search_url = 'http://127.0.0.1:8888'
    body = client.get('/api/settings').json()
    saved = client.put('/api/settings', json={**body, 'default_search_url': 'http://evil.example', 'allow_paid': True})
    assert saved.status_code == 200 and saved.json()['allow_paid'] is True and 'default_search_url' not in saved.json()
    assert 'default_search_url' not in store.preferences(effective=False)
    assert store.preferences()['search_url'] == 'http://127.0.0.1:8888'
    assert client.put('/api/settings', json={**body, 'something_else': 1}).status_code == 422, 'other unknown fields still fail'


def test_no_builtin_means_search_stays_off(store):
    assert store.preferences()['search_url'] == ''
