import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx

from backend.router import STARTER_SKILLS, choose_mode, classify, rank
from backend.schemas import Connection
from .conftest import add_provider, make_run, sse_response
from .test_orchestrator import execute

SKILLS = [{**s, "enabled": True} for s in STARTER_SKILLS]
GEMINI = {'id': 'g', 'name': 'Gemini', 'model': 'gemini-flash', 'skills': ['frontend', 'design', 'general'], 'tier': 'standard', 'reasoning': False, 'local': False, 'free': True, 'priority': 20}
NEMOTRON = {'id': 'n', 'name': 'Nemotron', 'model': 'nemotron', 'skills': ['coding', 'backend', 'reasoning'], 'tier': 'standard', 'reasoning': True, 'local': False, 'free': True, 'priority': 10}
SMALL = {'id': 's', 'name': 'Ollama', 'model': 'llama-small', 'skills': ['general'], 'tier': 'light', 'reasoning': False, 'local': True, 'free': True, 'priority': 30}
BIG = {'id': 'b', 'name': 'Big', 'model': 'big-coder', 'skills': ['coding', 'backend'], 'tier': 'strong', 'reasoning': False, 'local': False, 'free': True, 'priority': 40}
PREFS = {'routing': 'local_first'}


def paid(id, input_price, output_price, **extra):
    return {**GEMINI, 'id': id, 'model': id, 'free': False, 'input_price': input_price, 'output_price': output_price, 'priority': 1, **extra}


def test_auto_routing_weighs_every_chosen_model_by_cost():
    haiku, opus = paid('haiku', 0.1, 0.5), paid('opus', 5, 25)
    ordered, reason = rank([opus, haiku, GEMINI], 'frontend', 'standard', {'routing': 'auto'})
    assert [c['id'] for c in ordered] == ['g', 'haiku', 'opus'], 'free first, then the cheaper paid model, despite priority'
    assert reason.endswith('free')
    ordered, reason = rank([opus, haiku], 'frontend', 'standard', {'routing': 'auto'})
    assert ordered[0]['id'] == 'haiku' and '$0.0010 per call' in reason


def test_auto_routing_prices_paid_models_from_their_own_token_use():
    # Same prices, but one model has used far more output tokens per call (e.g. long hidden thinking).
    verbose = paid('verbose', 1, 5, avg_input_tokens=3000, avg_output_tokens=9000)
    concise = paid('concise', 1, 5, avg_input_tokens=3000, avg_output_tokens=600)
    assert rank([verbose, concise], 'frontend', 'standard', {'routing': 'auto'})[0][0]['id'] == 'concise'


def test_auto_routing_still_puts_fit_before_cost():
    strong_paid = paid('opus', 5, 25, tier='strong', skills=['coding', 'backend'])
    assert rank([SMALL, strong_paid], 'coding', 'strong', {'routing': 'auto'})[0][0]['id'] == 'opus', 'a free model too light for the task loses'


def test_classify_skill_and_difficulty():
    simple = classify('What is the capital of France?', SKILLS)
    assert simple['skill'] == 'general' and simple['difficulty'] == 'light' and choose_mode(simple) == 'quick'
    site = classify('Create me a coffee shop website using HTML', SKILLS)
    assert site['skill'] == 'frontend' and site['difficulty'] == 'standard' and choose_mode(site) == 'quick', 'one page, one call'
    styled = classify('Create me a minimalist, clean dan informatic landing page about coffee', SKILLS)
    assert styled['skill'] == 'frontend' and 'single-page build' in styled['signals'] and choose_mode(styled) == 'quick'
    app = classify('Build a complete personal finance tracker app as a single HTML file', SKILLS)
    assert app['difficulty'] == 'strong' and 'build request' in app['signals'], 'an app or scope words keep the full treatment'
    full = classify('Build a coffee shop website with an order API and a database for orders', SKILLS)
    assert {'frontend', 'backend'} <= set(full['skills']) and choose_mode(full) == 'deep'
    assert classify('Create a website for my coffee shop', SKILLS)['skill'] == 'frontend'
    assert classify('Write an HTML hero section', SKILLS)['skill'] == 'frontend'
    assert classify('Build an API for a coffee shop website', SKILLS)['skill'] == 'backend'
    function = classify('Write a Python function that reverses a string', SKILLS)
    assert function['skill'] == 'coding' and function['difficulty'] == 'standard' and choose_mode(function) == 'quick'


def test_rank_prefers_capable_specialist_then_cheapest_tier():
    models = [GEMINI, NEMOTRON, SMALL, BIG]
    assert rank(models, 'frontend', 'standard', PREFS)[0][0]['id'] == 'g'
    assert rank(models, 'backend', 'standard', PREFS)[0][0]['id'] == 'n', 'standard tier is enough; strong costs more'
    assert rank(models, 'backend', 'strong', PREFS)[0][0]['id'] == 'b'
    ordered, reason = rank(models, 'general', 'light', PREFS)
    assert ordered[0]['id'] == 's' and 'light tier (score 30, guess) fits light work' in reason
    assert rank(models, 'coding', 'light', PREFS)[0][0]['id'] != 'n', 'reasoning models are avoided for light work'
    assert rank([SMALL], 'frontend', 'strong', PREFS)[1].startswith('no model lists this skill')
    assert 'models with the frontend skill are too light for strong work' in rank([GEMINI, BIG], 'frontend', 'strong', PREFS)[1]


def test_rank_prefers_higher_score_within_a_tier():
    a = {**BIG, 'id': 'a', 'model': 'a', 'score_measured': 72, 'priority': 10}
    b = {**BIG, 'id': 'b', 'model': 'b', 'score_measured': 91, 'priority': 10}
    assert rank([a, b], 'coding', 'strong', PREFS)[0][0]['id'] == 'b'


def test_measured_score_moves_a_model_across_tiers():
    weak = {**BIG, 'id': 'w', 'model': 'w', 'skills': [], 'tier': 'strong', 'score_measured': 35, 'priority': 1}
    standard = {**GEMINI, 'id': 'std', 'model': 'std', 'skills': [], 'tier': 'standard', 'priority': 50}
    ordered, _ = rank([weak, standard], 'coding', 'standard', PREFS)
    assert ordered[0]['id'] == 'std'
    _, reason = rank([weak], 'coding', 'standard', PREFS)
    assert 'score 35' in reason


def test_existing_connections_rank_as_before():
    models = [GEMINI, NEMOTRON, SMALL, BIG]
    assert rank(models, 'frontend', 'standard', PREFS)[0][0]['id'] == 'g'
    assert rank(models, 'backend', 'standard', PREFS)[0][0]['id'] == 'n'
    assert rank(models, 'backend', 'strong', PREFS)[0][0]['id'] == 'b'
    assert rank(models, 'general', 'light', PREFS)[0][0]['id'] == 's'
    assert rank(models, 'coding', 'light', PREFS)[0][0]['id'] != 'n'
    assert [c['id'] for c in rank(models, 'general', 'standard', PREFS)[0]] == ['g', 'n', 'b', 's']


def test_connection_lists_include_score_and_source(client, store):
    add_provider(store)
    [listed] = client.get('/api/connections').json()
    assert listed['score'] == 55 and listed['score_source'] == 'guess'


async def test_deep_routes_each_subtask_to_its_specialist(store):
    store.save_connection(Connection(name='Gemini', base_url='http://gemini.test/v1', model='gemini-flash', free=True,
                                     skills=['frontend', 'design', 'general']).model_dump(), user_id=store.user_id)
    store.save_connection(Connection(name='Coder', base_url='http://coder.test/v1', model='coder', free=True,
                                     skills=['backend', 'coding']).model_dump(), user_id=store.user_id)
    seen = []
    def handler(request):
        body = json.loads(request.content)
        system, prompt = body['messages'][0]['content'], body['messages'][-1]['content']
        if 'execution plan' in system:
            seen.append(('plan', request.url.host))
            assert 'frontend (' in system, 'planner sees the skill catalog'
            return sse_response(json.dumps({'tasks': [
                {'instruction': 'Design the menu page look', 'depends_on': [], 'skill': 'design', 'difficulty': 'standard'},
                {'instruction': 'Write the order API', 'depends_on': [], 'skill': 'backend', 'difficulty': 'standard'},
            ]}))
        if 'Return only JSON' in system:
            seen.append(('review', request.url.host))
            return sse_response('{"passed": true, "issues": []}')
        if 'YOUR SUBTASK:\nDesign' in prompt:
            seen.append(('design', request.url.host))
            assert 'distinctive direction' in system, 'design skill instructions are added'
            return sse_response('Palette and layout')
        if 'YOUR SUBTASK:\nWrite the order API' in prompt:
            seen.append(('backend', request.url.host))
            return sse_response('API code')
        seen.append(('synthesis', request.url.host))
        assert 'single ```html block' in system, 'frontend instructions for the website'
        return sse_response('<html>site</html>')
    run = make_run(store, mode='auto', prompt='Build a coffee shop website with an order API')
    result = await execute(store, run, handler)
    assert result['status'] == 'completed'
    assert dict(seen)['design'] == 'gemini.test' and dict(seen)['backend'] == 'coder.test' and dict(seen)['synthesis'] == 'gemini.test'
    events = store.get_events(run['id'])
    route = next(e['data'] for e in events if e['kind'] == 'route')
    assert route['mode'] == 'deep' and route['auto'] is True
    models = [e['data'] for e in events if e['kind'] == 'model']
    assert any(m['skill'] == 'backend' and 'has the backend skill' in m['reason'] for m in models)
    assert result['usage']['route']['skill'] == 'frontend'


async def test_auto_mode_keeps_simple_requests_to_one_call(store):
    store.save_connection(Connection(name='Small', base_url='http://small.test/v1', model='small', free=True, local=True,
                                     skills=['general'], tier='light').model_dump(), user_id=store.user_id)
    store.save_connection(Connection(name='Thinker', base_url='http://think.test/v1', model='thinker', free=True,
                                     tier='strong', reasoning=True).model_dump(), user_id=store.user_id)
    hosts = []
    def handler(request):
        hosts.append(request.url.host)
        return sse_response('Paris')
    result = await execute(store, make_run(store, mode='auto', prompt='What is the capital of France?'), handler)
    assert result['status'] == 'completed' and result['usage']['calls'] == 1 and hosts == ['small.test']


def test_skills_api_and_route_preview(client, store):
    skills = client.get('/api/skills').json()
    assert {'general', 'frontend', 'backend', 'coding', 'design', 'reasoning'} <= {s['id'] for s in skills}
    created = client.post('/api/skills', json={'name': 'Data Science', 'keywords': ['Pandas', 'dataframe', ' '], 'instructions': 'Use pandas.'})
    assert created.status_code == 201 and created.json()['id'] == 'data-science' and created.json()['keywords'] == ['pandas', 'dataframe']
    bad = client.post('/api/connections', json=Connection(name='X', base_url='http://x.test/v1', model='x', free=True).model_dump() | {'skills': ['nope']})
    assert bad.status_code == 400 and 'Unknown skill' in bad.json()['detail']
    analyst = client.post('/api/connections', json=Connection(name='Analyst', base_url='http://x.test/v1', model='x', free=True, skills=['data-science']).model_dump()).json()
    preview = client.post('/api/route', json={'prompt': 'Clean this pandas dataframe and plot it'}).json()
    assert preview['skill'] == 'data-science' and preview['candidates'][0]['id'] == analyst['id'] and preview['mode'] == 'quick'
    assert client.delete('/api/skills/data-science').status_code == 200
    assert store.get_connection(analyst['id'], store.user_id)['skills'] == []


def test_auto_reviews_only_checkable_work():
    from backend.router import wants_review
    assert not wants_review({'auto': True, 'skill': 'frontend'}, 'deep'), 'design reviews are cosmetic: skip in Auto'
    assert wants_review({'auto': True, 'skill': 'backend'}, 'deep')
    assert wants_review({'auto': False, 'skill': 'frontend'}, 'deep'), 'a mode you pick yourself always reviews'
    assert wants_review({'auto': True, 'skill': 'design'}, 'reviewed')
    assert not wants_review({'auto': True, 'skill': 'coding'}, 'quick')


def test_simple_questions_are_light_and_general_work_goes_to_the_lightest_capable_model():
    assert classify('What is an API?', SKILLS)['difficulty'] == 'light' and classify('What is an API?', SKILLS)['skill'] == 'general'
    assert classify('Translate good morning to Indonesian', SKILLS)['difficulty'] == 'light'
    lite = {'id': 'l', 'name': 'Lite', 'model': 'flash-lite', 'skills': [], 'tier': 'light', 'reasoning': False, 'local': False, 'free': True, 'priority': 10}
    flash = {**GEMINI, 'skills': ['general', 'frontend']}
    ordered, reason = rank([flash, lite], 'general', 'light', PREFS)
    assert ordered[0]['id'] == 'l' and 'lightest capable' in reason


async def test_connections_report_calls_and_average_tokens(store):
    from .test_orchestrator import add_provider
    provider = add_provider(store)
    unused = store.save_connection(Connection(name='Unused', base_url='http://unused.test/v1', model='unused', free=True, priority=90).model_dump(), user_id=store.user_id)
    await execute(store, make_run(store), lambda request: sse_response('hello'))
    rows = {c['id']: c for c in store.with_usage(store.list_connections(store.user_id))}
    assert rows[provider['id']]['calls'] == 1 and rows[provider['id']]['avg_output_tokens'] is not None
    assert rows[unused['id']]['calls'] == 0 and rows[unused['id']]['avg_output_tokens'] is None


def test_a_tier_orders_candidates_by_strength_then_stronger_then_weaker(store):
    from backend.orchestrator import Orchestrator
    for name, tier, tools in (('strong-a', 'strong', True), ('standard-untried', 'standard', None), ('standard-a', 'standard', True), ('light-a', 'light', True)):
        store.save_connection(Connection(name=name, base_url=f'http://{name}.test/v1', model=name, free=True, tier=tier, tools=tools).model_dump(),
                              user_id=store.user_id)
    run = make_run(store)
    engine = Orchestrator(store, store.get_run(run['id'], store.user_id, True), 'test-worker')

    def names(tier):
        return [c['model'] for c in engine.candidates('subagent', tools=True, tier=tier)[0]]

    assert names(tier='standard') == ['standard-a', 'standard-untried', 'strong-a', 'light-a']
    assert names(tier='light') == ['light-a', 'standard-a', 'standard-untried', 'strong-a']
    assert names(tier='strong') == ['strong-a', 'standard-a', 'standard-untried', 'light-a']


def pinned_engine(store):
    from backend.orchestrator import Orchestrator
    ids = {}
    for name, tier in (('strong-a', 'strong'), ('standard-a', 'standard'), ('light-a', 'light')):
        ids[name] = store.save_connection(Connection(name=name, base_url=f'http://{name}.test/v1', model=name, free=True, tier=tier, tools=True).model_dump(),
                                          user_id=store.user_id)['id']
    run = make_run(store)
    engine = Orchestrator(store, store.get_run(run['id'], store.user_id, True), 'test-worker')

    def names(tier=None, pin=None):
        return [c['model'] for c in engine.candidates('subagent', tools=True, tier=tier, pin=pin)[0]]
    return engine, ids, names


def test_a_pin_puts_that_connection_first_whatever_the_ranking(store):
    engine, ids, names = pinned_engine(store)
    assert names(tier='strong', pin=ids['light-a']) == ['light-a', 'strong-a', 'standard-a']  # The rest keep their order.
    assert engine.candidates('agent', tools=True, pin=ids['light-a'])[1] == 'kept for this agent'


def test_a_pin_on_an_ineligible_connection_is_ignored(store):
    engine, ids, names = pinned_engine(store)
    assert names(tier='strong', pin='no-such-id') == ['strong-a', 'standard-a', 'light-a']
    store.cooldown(ids['light-a'], 600)
    assert names(tier='strong', pin=ids['light-a']) == ['strong-a', 'standard-a']


def test_rerank_keeps_measured_and_override_scores(store):
    saved = store.save_connection(Connection(name='Scored', base_url='http://local.test/v1', model='scored-model').model_dump(), user_id=store.user_id)
    store.save_measurement(saved['id'], 64, {'coding': 70}, 1.0)
    store.set_score_override(saved['id'], 77, store.user_id)
    store.rerank(saved['id'], tier='strong')
    kept = store.get_connection(saved['id'])
    assert kept['score_measured'] == 64 and kept['skill_scores'] == {'coding': 70} and kept['measured_at'] == 1.0
    assert kept['tier'] == 'strong' and kept['score_override'] == 77


def test_save_measurement_sets_the_tier_unless_overridden(store):
    plain = store.save_connection(Connection(name='Plain', base_url='http://local.test/v1', model='plain', tier='strong').model_dump(), user_id=store.user_id)
    pinned = store.save_connection(Connection(name='Pinned', base_url='http://local.test/v1', model='pinned', tier='strong', score_override=80).model_dump(),
                                   user_id=store.user_id)
    store.save_measurement(plain['id'], 35, {}, 2.0)
    store.save_measurement(pinned['id'], 35, {}, 2.0)
    assert store.get_connection(plain['id'])['tier'] == 'light'
    assert store.get_connection(pinned['id'])['tier'] == 'strong' and store.get_connection(pinned['id'])['score_measured'] == 35


def test_model_usage_counts_ok_and_failed_but_not_limited(store):
    add_provider(store)
    run = make_run(store)
    for status, tokens in (('completed', 100), ('failed', 900), ('limited', 900)):
        store.add_call(dict(id=str(uuid.uuid4()), run_id=run['id'], stage='answer', provider='p', model='m', status=status, input_tokens=tokens,
                            output_tokens=tokens, reserved_tokens=0, reserved_cost=0, cost=0, estimated=False, created_at=1.0))
    usage = store.model_usage()['m']
    assert usage['ok'] == 1 and usage['failed'] == 1
    assert usage['calls'] == 1 and usage['avg_input_tokens'] == 100 and usage['avg_output_tokens'] == 100, 'averages stay over completed calls'
    store.add_call(dict(id=str(uuid.uuid4()), run_id=run['id'], stage='answer', provider='p', model='only-failed', status='failed', input_tokens=5,
                        output_tokens=5, reserved_tokens=0, reserved_cost=0, cost=0, estimated=False, created_at=1.0))
    assert store.model_usage()['only-failed'] == {'calls': 0, 'ok': 0, 'failed': 1, 'avg_input_tokens': None, 'avg_output_tokens': None}


def test_with_usage_gives_zero_counts_for_unused_models(store):
    saved = store.save_connection(Connection(name='Unused', base_url='http://local.test/v1', model='unused').model_dump(), user_id=store.user_id)
    [c] = [c for c in store.with_usage(store.list_connections(store.user_id)) if c['id'] == saved['id']]
    assert c['ok'] == 0 and c['failed'] == 0


def test_planner_and_explicit_tier_use_effective_skill_strength(store):
    from backend.orchestrator import Orchestrator

    weak = add_provider(store, tier="strong", score_measured=82, skill_scores={"coding": 30})
    strong = store.save_connection(Connection(name="Stronger", base_url="http://other.test/v1", model="m",
                                             free=True, tier="light", score_measured=80).model_dump(), user_id=store.user_id)
    run = make_run(store)
    engine = Orchestrator(store, store.get_run(run["id"], store.user_id, True), "test-worker")
    ordered, reason = engine.candidates("planner", skill="coding")
    assert [c["id"] for c in ordered] == [strong["id"], weak["id"]]
    assert "score 80, measured" in reason
    ordered, _ = engine.candidates("subagent", skill="coding", tier="strong")
    assert ordered[0]["id"] == strong["id"]


def test_concurrent_connection_changes_preserve_independent_scores(store):
    body = dict(name="Concurrent", model="same", base_url="https://example.test/v1")
    saved = store.save_connection(Connection(**body).model_dump(), user_id=store.user_id)
    cid = saved["id"]
    barrier = Barrier(3)

    def measure():
        barrier.wait(timeout=5)
        store.save_measurement(cid, 62, {"coding": 67}, 1.0)

    def override():
        barrier.wait(timeout=5)
        store.set_score_override(cid, 85, store.user_id)

    def edit():
        barrier.wait(timeout=5)
        store.save_connection({**body, "name": "Edited"}, cid, store.user_id)

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(work) for work in (measure, override, edit)]
        for future in futures:
            future.result(timeout=10)
    result = store.get_connection(cid)
    assert (result["name"], result["score_measured"], result["skill_scores"], result["score_override"], result["tier"]) == (
        "Edited", 62, {"coding": 67}, 85, "strong")


def quota_engine(store, tier='standard'):
    """Two free accounts of the same strength: `a` (first by priority) and `b`, each its own quota group."""
    from backend.orchestrator import Orchestrator
    ids = {}
    for name, priority in (('a', 1), ('b', 50)):
        ids[name] = store.save_connection(Connection(name=name.upper(), base_url=f'http://{name}.test/v1', model=f'{name}-model:free', free=True,
                                                     tier=tier, tools=True, priority=priority).model_dump(), user_id=store.user_id)['id']
    run = make_run(store)
    engine = Orchestrator(store, store.get_run(run['id'], store.user_id, True), 'test-worker')

    def first(**options):
        return engine.candidates('subagent', tools=True, tier=tier, **options)[0][0]['model']
    return engine, ids, first


def test_a_group_with_two_requests_left_loses_first_place_to_a_group_with_room(store):
    engine, ids, first = quota_engine(store)
    assert first() == 'a-model:free'
    store.note_quota('a.test:free', 2, 0)  # A known limit of 2 requests a day, none used yet; not blocked.
    assert first() == 'b-model:free'
    assert [c['model'] for c in engine.candidates('generator')[0]] == ['b-model:free', 'a-model:free'], 'also without a tier'


def test_unknown_limits_change_nothing(store):
    engine, ids, first = quota_engine(store)
    store.note_quota('a.test:free', None, 0)  # Hit once, limit never said.
    assert first() == 'a-model:free' and first(pin=ids['a']) == 'a-model:free'


def test_the_requests_a_task_needs_set_the_threshold(store):
    engine, ids, first = quota_engine(store)
    store.note_quota('a.test:free', 8, 0)
    assert first(need=5) == 'a-model:free'
    assert first(need=10) == 'b-model:free'


def test_a_pinned_model_moves_when_its_group_runs_out_but_stays_when_all_are_low(store):
    engine, ids, first = quota_engine(store)
    store.note_quota('a.test:free', 2, 0)
    ordered, reason = engine.candidates('subagent', tools=True, tier='standard', pin=ids['a'])
    assert ordered[0]['model'] == 'b-model:free' and 'requests left' in reason
    store.note_quota('b.test:free', 1, 0)  # Nowhere better to go: keep the pin.
    assert first(pin=ids['a']) == 'a-model:free'


def test_low_quota_never_puts_a_weaker_model_first(store):
    from backend.orchestrator import Orchestrator
    strong = store.save_connection(Connection(name='S', base_url='http://s.test/v1', model='s:free', free=True, tier='strong', tools=True).model_dump(),
                                   user_id=store.user_id)
    store.save_connection(Connection(name='L', base_url='http://l.test/v1', model='l:free', free=True, tier='light', tools=True).model_dump(),
                          user_id=store.user_id)
    store.note_quota('s.test:free', 2, 0)
    engine = Orchestrator(store, store.get_run(make_run(store)['id'], store.user_id, True), 'test-worker')
    assert engine.candidates('subagent', tools=True, tier='strong')[0][0]['id'] == strong['id']


def test_codex_windows_steer_cx_models(store):
    import time
    from backend.orchestrator import Orchestrator
    for name, model, priority in (('Codex', 'cx/gpt-5', 1), ('Other', 'other-model', 50)):
        store.save_connection(Connection(name=name, base_url=f'http://{name.lower()}.test/v1', model=model, free=True, tools=True,
                                         priority=priority).model_dump(), user_id=store.user_id)
    run = make_run(store)
    engine = Orchestrator(store, store.get_run(run['id'], store.user_id, True), 'test-worker')

    def first():
        return engine.candidates('subagent', tools=True, tier='standard')[0][0]['model']

    assert first() == 'cx/gpt-5'
    engine.state['codex_quota'] = [{'window': 'Session', 'percent_left': 40, 'reset_at': None}]
    assert first() == 'cx/gpt-5'
    engine.state['codex_quota'] = [{'window': 'Session', 'percent_left': 40, 'reset_at': None},
                                   {'window': 'Weekly', 'percent_left': 2, 'reset_at': time.time() + 3600}]
    assert first() == 'other-model'
    engine.state['codex_quota'] = [{'window': 'Weekly', 'percent_left': 2, 'reset_at': time.time() - 60}]  # Already reset.
    assert first() == 'cx/gpt-5'


def test_low_quota_does_not_promote_a_paid_backup(store):
    engine, ids, first = quota_engine(store)
    store.save_connection(Connection(name='Paid', base_url='http://paid.test/v1', model='paid', free=False, tier='standard', tools=True,
                                     priority=0).model_dump(), user_id=store.user_id)
    engine.prefs.update(routing='free_first', allow_paid=True)
    store.note_quota('a.test:free', 2, 0)
    store.note_quota('b.test:free', 2, 0)
    assert first() in ('a-model:free', 'b-model:free')


def test_short_single_skill_requests_skip_planning_and_review():
    todo = classify('Build a todo app in Python', SKILLS)
    assert todo['short'] and todo['difficulty'] == 'strong' and choose_mode(todo) == 'quick', 'one call, still on a strong model'
    tracker = classify('Build a complete personal finance tracker app as a single HTML file', SKILLS)
    assert choose_mode(tracker) == 'quick'
    two_skills = classify('Build a coffee shop website with an order API and a database for orders', SKILLS)
    assert choose_mode(two_skills) == 'deep', 'two skills keep the plan'
    checkable = classify('Write a Python function that must raise ValueError on invalid input and only accept ASCII digits', SKILLS)
    assert checkable['checkable'] and choose_mode(checkable) == 'reviewed', 'stated rules keep the review'
    long_build = classify('Build a complete inventory app in Python. ' + 'It tracks stock levels, suppliers and orders for a small shop. ' * 5, SKILLS)
    assert not long_build['short'] and choose_mode(long_build) != 'quick'
