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


def test_no_builtin_means_search_stays_off(store):
    assert store.preferences()['search_url'] == ''
