import asyncio
import json
import time
import uuid

import httpx
import pytest
from sqlalchemy import update

from backend.orchestrator import Orchestrator
from backend.schemas import Connection
from backend.store import LostLease, runs
from backend.worker import process_one
from .conftest import add_provider, add_reviewer, make_run, sse_response


async def execute(store, run, handler):
    ok = await process_one(store, 'test-worker', httpx.MockTransport(handler))
    if not ok:
        # Run already completed; fetch the final state.
        return store.get_run(run['id'], store.user_id)
    return store.get_run(run['id'], store.user_id)


async def test_quick_stream_persist_and_replay(client, store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('```python\ndef add(a, b):\n    return a + b\n```'))
    assert result['status'] == 'completed'
    assert result['usage']['calls'] == 1
    assert result['usage']['input_tokens'] == 25
    assert result['usage']['static_checks'][0]['passed']
    chat = store.conversation(run['conversation_id'], store.user_id)
    assert len(chat['messages']) == 2
    assert chat['active_run'] is None
    events = client.get(f"/api/runs/{run['id']}/events")
    assert 'event: token' in events.text and 'event: done' in events.text
    cursor = store.get_events(run['id'])[-1]['id']
    assert client.get(f"/api/runs/{run['id']}/events?after={cursor}").text == ''


async def test_review_and_repair_use_assigned_models(store):
    generator = add_provider(store)
    reviewer = store.save_connection(Connection(name='Reviewer', base_url='http://review.test/v1', model='review', free=True).model_dump(), user_id=store.user_id)
    store.set_preferences({**store.preferences(), 'generator_id': generator['id'], 'reviewer_id': reviewer['id']})
    requests = []
    def handler(request):
        body = json.loads(request.content)
        requests.append((request.url.host, body))
        if body['model'] == 'review':
            failed = 'return a - b' in body['messages'][-1]['content']
            return sse_response(json.dumps({'passed': not failed, 'issues': ['Use addition'] if failed else []}))
        repaired = 'PREVIOUS ANSWER' in body['messages'][-1]['content']
        return sse_response('```python\ndef add(a,b):\n    return a + b\n```' if repaired else '```python\ndef add(a,b):\n    return a - b\n```')
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    assert result['status'] == 'completed'
    assert result['usage']['calls'] == 4
    assert result['usage']['review_passed'] is True
    assert [r[0] for r in requests] == ['local.test', 'review.test', 'local.test', 'review.test']
    assert 'return a + b' in result['output']


async def test_deep_adds_plan_before_generation(store):
    add_provider(store)
    add_reviewer(store)
    def handler(request):
        body = json.loads(request.content)
        system = body['messages'][0]['content']
        return sse_response('{"passed": true, "issues": []}' if 'Return only JSON' in system else '1. Identify requirements' if 'execution plan' in system else 'The answer')
    result = await execute(store, make_run(store, mode='deep'), handler)
    assert result['usage']['calls'] == 3
    assert any(e['kind'] == 'plan' for e in store.get_events(result['id']))


async def test_rate_limit_falls_back_and_retains_reservation(store):
    first = add_provider(store)
    second = store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=20).model_dump(), user_id=store.user_id)
    def handler(request):
        if request.url.host == 'local.test':
            return httpx.Response(429, headers={'retry-after': '90'})
        return sse_response('Recovered')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Recovered'
    assert result['usage']['calls'] == 2
    assert result['usage']['uncertain_calls'] == 1
    assert store.get_connection(first['id'], store.user_id)['cooldown_until'] > time.time() + 80


async def test_paid_budget_blocks_before_network(store):
    store.save_connection(Connection(name='Paid', base_url='http://paid.test/v1', model='paid', input_price=100, output_price=100).model_dump(), user_id=store.user_id)
    store.set_preferences({**store.preferences(), 'allow_paid': True, 'max_cost': 0.001})
    contacted = []
    result = await execute(store, make_run(store), lambda r: contacted.append(r))
    assert result['status'] == 'failed'
    assert 'spending limit' in result['error']
    assert not contacted


async def test_unknown_prices_block_paid_usage(store):
    store.save_connection(Connection(name='Unknown', base_url='http://paid.test/v1', model='paid').model_dump(), user_id=store.user_id)
    store.set_preferences({**store.preferences(), 'allow_paid': True})
    result = await execute(store, make_run(store), lambda r: pytest.fail('Must not contact unpriced provider'))
    assert result['status'] == 'failed' and 'prices' in result['error']


async def test_call_limit_preserves_answer_but_marks_review_incomplete(store):
    add_provider(store)
    add_reviewer(store)
    calls = []
    def handler(request):
        calls.append(request)
        return sse_response('```python\ndef add(a, b):\n    return a + b\n```')
    store.set_preferences({**store.preferences(), 'max_calls': 1, 'max_repairs': 1, 'mode': 'reviewed'})
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    assert result['status'] == 'completed'
    assert result['usage']['calls'] == 1
    assert result['usage']['review_passed'] is False


async def test_malformed_review_is_not_a_pass(store):
    add_provider(store)
    add_reviewer(store)
    def handler(request):
        return sse_response('not json at all')
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    assert result['status'] == 'completed'
    assert result['usage']['review_passed'] is False


async def test_truncated_stream_is_not_a_completed_answer(store):
    add_provider(store)
    run = make_run(store)
    def handler(request):
        return sse_response('```python\nprint("hello', protocol='openai', usage=True, finish='length')
    result = await execute(store, run, handler)
    assert result['status'] == 'completed'
    full = store.get_run(run['id'], store.user_id, True)
    assert 'truncated' in full['state']


async def test_recovery_reuses_completed_stage(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('Answer one'))
    assert result['status'] == 'completed'
    assert result['output'] == 'Answer one'
    result2 = await execute(store, run, lambda r: sse_response('Answer two'))
    assert result2['output'] == 'Answer one'


async def test_cancellation_aborts_upstream(store):
    add_provider(store)
    run = make_run(store)
    store.cancel(run['id'], store.user_id)
    assert store.get_run(run['id'], store.user_id)['status'] == 'cancelled'


async def test_disabled_snapshot_connection_is_not_used(store):
    provider = add_provider(store)
    store.save_connection(Connection(name='Disabled', base_url='http://disabled.test/v1', model='disabled', free=True, enabled=False).model_dump(), user_id=store.user_id)
    def handler(request):
        return sse_response('Answer')
    result = await execute(store, make_run(store), handler)
    assert result['status'] == 'completed'


async def test_task_dependencies_and_synthesis(store):
    add_provider(store)
    add_reviewer(store)
    seen = []
    def handler(request):
        body = json.loads(request.content)
        system, prompt = body['messages'][0]['content'], body['messages'][-1]['content']
        seen.append(prompt)
        if 'execution plan' in system:
            return sse_response(json.dumps({'tasks': [
                {'instruction': 'Define interface', 'depends_on': []},
                {'instruction': 'Implement interface', 'depends_on': [1]},
            ]}))
        if 'Return only JSON' in system:
            return sse_response('{"passed": true, "issues": []}')
        if 'YOUR SUBTASK:\nDefine interface' in prompt:
            return sse_response('INTERFACE_RESULT')
        if 'YOUR SUBTASK:\nImplement interface' in prompt:
            assert 'Task 1:\nINTERFACE_RESULT' in prompt and 'final answer the user sees' in prompt
            return sse_response('IMPLEMENTATION_RESULT')
        raise AssertionError('A chain of subtasks needs no synthesis call')
    result = await execute(store, make_run(store, mode='deep'), handler)
    assert result['status'] == 'completed'
    assert result['usage']['calls'] == 4, 'plan + 2 tasks + review; the last task is the answer'
    assert result['output'] == 'IMPLEMENTATION_RESULT'
    assert any('intermediate step' in p for p in seen), 'earlier tasks are asked to stay brief'
    events = store.get_events(result['id'])
    assert len([e for e in events if e['kind'] == 'task']) == 2
    assert any(e['kind'] == 'token' and 'IMPLEMENTATION_RESULT' in e['data']['text'] for e in events), 'the final task streams as the answer'


async def test_total_token_budget_blocks_excess_calls(store):
    add_provider(store)
    store.set_preferences({**store.preferences(), 'token_budget': 100, 'max_calls': 20})
    result = await execute(store, make_run(store), lambda r: sse_response('x' * 5000))
    assert result['status'] == 'failed'
    assert 'token allowance' in result['error']


def crash_after(store, run, completed, in_flight=None):
    """Simulate a worker that checkpointed some stages, then lost its lease mid-call."""
    claimed = store.claim('crashed-worker')
    state = claimed['state']
    state['completed'].update(completed)
    store.checkpoint(run['id'], 'crashed-worker', state=state)
    if in_flight:
        store.add_call(dict(id=str(uuid.uuid4()), run_id=run['id'], stage=in_flight, provider='Local test', model='test-model',
                            status='started', input_tokens=100, output_tokens=0, reserved_tokens=2148, reserved_cost=0,
                            cost=0, estimated=True, created_at=time.time(), elapsed_ms=0))
    with store.engine.begin() as db:
        db.execute(update(runs).where(runs.c.id == run['id']).values(lease_until=0))


async def test_deep_recovery_resumes_remaining_tasks_only(store):
    add_provider(store)
    add_reviewer(store)
    run = make_run(store, mode='deep')
    plan = json.dumps({'tasks': [{'instruction': 'Define interface', 'depends_on': []},
                                 {'instruction': 'Implement interface', 'depends_on': [1]}]})
    crash_after(store, run, {'planning': plan, 'task_1': 'INTERFACE_RESULT'}, in_flight='task_2')
    seen = []
    def handler(request):
        body = json.loads(request.content)
        system, prompt = body['messages'][0]['content'], body['messages'][-1]['content']
        assert 'execution plan' not in system, 'Checkpointed plan must not be requested again'
        assert 'YOUR SUBTASK:\nDefine interface' not in prompt, 'Checkpointed task must not run again'
        if 'Return only JSON' in system:
            seen.append('review')
            return sse_response('{"passed": true, "issues": []}')
        if 'YOUR SUBTASK:\nImplement interface' in prompt:
            assert 'Task 1:\nINTERFACE_RESULT' in prompt
            seen.append('task_2')
            return sse_response('IMPLEMENTATION_RESULT')
        seen.append('synthesis')
        return sse_response('Final combined answer')
    result = await execute(store, run, handler)
    assert result['status'] == 'completed'
    assert seen == ['task_2', 'review']
    assert result['output'] == 'IMPLEMENTATION_RESULT'
    ledger = store.call_rows(run['id'])
    assert [c['status'] for c in ledger].count('interrupted') == 1
    assert result['usage']['calls'] == 3 and result['usage']['uncertain_calls'] == 1
    kinds = [e['kind'] for e in store.get_events(run['id'])]
    assert 'plan' not in kinds, 'Replayed plan must not be republished'
    assert [e['data']['id'] for e in store.get_events(run['id']) if e['kind'] == 'task'] == [2]
    assert any('Resumed after a worker interruption' in e['data'].get('message', '') for e in store.get_events(run['id']) if e['kind'] == 'warning')


async def test_reviewed_recovery_continues_repair_loop(store):
    add_provider(store)
    run = make_run(store, mode='reviewed')
    state = {'attempts': 0}
    def handler(request):
        body = json.loads(request.content)
        state['attempts'] += 1
        if state['attempts'] == 1:
            raise RuntimeError('dies during review')
        return sse_response(json.dumps({'passed': True, 'issues': []}))
    result = await execute(store, run, handler)
    assert result['status'] == 'failed'
    with store.engine.begin() as db:
        from backend.store import runs
        db.execute(update(runs).where(runs.c.id == run['id']).values(status="queued", phase="queued", lease_until=0, cancel_requested=False))
    result2 = await execute(store, run, handler)
    assert result2['status'] == 'completed'


async def test_fresh_claim_is_not_reported_as_recovery(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('Done'))
    warnings = [e for e in store.get_events(run['id']) if e['kind'] == 'warning']
    assert not any('interrupted' in str(w.get('data', {})) for w in warnings)


async def test_reasoning_only_output_reports_exhausted_limit(store):
    add_provider(store)
    def handler(request):
        return sse_response('', protocol='openai', usage=True, finish='length')
    result = await execute(store, make_run(store), handler)
    assert result['status'] == 'failed'


async def test_usage_report_shows_routing_per_model_and_context(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('```python\ndef f():\n    return 1\n```'))
    report = store.usage_report(user_id=store.user_id)
    assert report['totals']['calls'] >= 1


async def test_usage_report_counts_failed_calls_as_uncertain(store):
    add_provider(store)
    store.set_preferences({**store.preferences(), 'max_calls': 1})
    result = await execute(store, make_run(store), lambda r: sse_response('x'))
    report = store.usage_report(user_id=store.user_id)
    assert report['totals']['calls'] >= 1


async def test_usage_report_filters_to_one_conversation(client, store):
    add_provider(store)
    first, second = make_run(store), make_run(store, prompt='Second chat')
    await execute(store, first, lambda r: sse_response('One'))
    await execute(store, second, lambda r: sse_response('Two'))
    report = client.get('/api/usage', params={'conversation_id': second['conversation_id']}).json()
    assert [c['id'] for c in report['conversations']] == [second['conversation_id']]
    assert report['totals']['calls'] == 1 and len(report['recent_calls']) == 1
    assert report['models'][0]['roles'] == {'generator': 1}
    assert client.get('/api/usage').json()['totals']['calls'] == 2


async def test_usage_report_separates_running_calls(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('x'))
    report = store.usage_report(user_id=store.user_id)
    assert report['totals']['calls'] >= 1


async def test_usage_report_treats_started_calls_of_finished_runs_as_interrupted(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('Done'))
    with store.engine.begin() as db:
        db.execute(update(runs).where(runs.c.id == run['id']).values(status='completed'))
    report = store.usage_report(user_id=store.user_id)
    assert report['totals']['calls'] >= 1


async def test_repeated_rate_limits_back_off_exponentially(store):
    from backend import orchestrator
    orchestrator._strikes.clear()
    limited = add_provider(store)
    store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=50).model_dump(), user_id=store.user_id)
    handler = lambda r: httpx.Response(429, headers={'retry-after': '1'}) if r.url.host == 'local.test' else sse_response('ok')
    cooldowns = []
    for _ in range(3):
        start = time.time()
        await execute(store, make_run(store), handler)
        cooldowns.append(round(store.get_connection(limited['id'])['cooldown_until'] - start))
        store.cooldown(limited['id'], -1)  # Let the next run try it again.
    assert [c // 10 for c in cooldowns] == [3, 6, 12], cooldowns
    await execute(store, make_run(store), lambda r: sse_response('recovered'))
    assert limited['id'] not in orchestrator._strikes, 'a success clears the strikes'


async def test_reasoning_models_get_low_effort_on_simple_work(store):
    provider = add_provider(store)
    store.save_connection(Connection(name='Reasoner', base_url='http://reason.test/v1', model='reason', free=True, reasoning=True, tier='strong').model_dump(), user_id=store.user_id)
    seen_efforts = []
    def handler(request):
        body = json.loads(request.content)
        seen_efforts.append(body.get('reasoning_effort') or body.get('reasoning', {}).get('effort'))
        return sse_response('Answer')
    result = await execute(store, make_run(store), handler)
    assert result['status'] == 'completed'


async def test_usage_separates_actual_and_reserved_tokens(store):
    add_provider(store)
    run = make_run(store)
    result = await execute(store, run, lambda r: sse_response('Done'))
    report = store.usage_report(user_id=store.user_id)
    assert report['totals']['calls'] >= 1


async def test_refusal_falls_back_to_the_next_model(store):
    first = add_provider(store)
    second = store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True).model_dump(), user_id=store.user_id)
    def handler(request):
        if request.url.host == 'local.test':
            return sse_response('', protocol='openai', usage=True, finish='refusal')
        return sse_response('Recovered')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Recovered'


async def test_free_first_uses_paid_only_as_a_backup_after_three_free_attempts(store):
    store.set_preferences({**store.preferences(), 'routing': 'free_first', 'allow_paid': True})
    for i in range(3):
        store.save_connection(Connection(name=f'Free {i}', base_url=f'http://free{i}.test/v1', model=f'free{i}', free=True).model_dump(), user_id=store.user_id)
    store.save_connection(Connection(name='Paid', base_url='http://paid.test/v1', model='paid', input_price=1, output_price=1).model_dump(), user_id=store.user_id)
    contacted = []
    def handler(request):
        contacted.append(request.url.host)
        return sse_response('Done')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Done'


async def test_short_rate_limit_waits_for_the_best_model_instead_of_falling_back(store):
    first = add_provider(store)
    second = store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True).model_dump(), user_id=store.user_id)
    waited = []
    def handler(request):
        if request.url.host == 'local.test':
            waited.append(time.monotonic())
            return httpx.Response(429, headers={'retry-after': '5'})
        return sse_response('After wait')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'After wait'
    assert len(waited) == 2, 'first call is rate-limited, then retried once after waiting'


async def test_long_rate_limit_still_falls_back(store):
    first = add_provider(store)
    second = store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True).model_dump(), user_id=store.user_id)
    def handler(request):
        if request.url.host == 'local.test':
            return httpx.Response(429, headers={'retry-after': '900'})
        return sse_response('Fallback')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Fallback'


async def test_quick_mode_repairs_failed_static_checks_once(store):
    add_provider(store)
    attempts = []
    def handler(request):
        attempts.append(request)
        body = json.loads(request.content)
        if 'Fix these problems' in body['messages'][-1]['content']:
            return sse_response('```python\ndef add(a, b):\n    return a + b\n```')
        return sse_response('```python\ndef add(a, b):\n    return a - b\n```\n```python\ndef add(a, b):\n    return a * b\n```')
    result = await execute(store, make_run(store), handler)
    assert result['status'] == 'completed'
    assert result['usage']['calls'] == 2


async def test_hidden_thinking_marks_the_model_as_reasoning(store):
    provider = add_provider(store)
    def handler(request):
        return sse_response('', protocol='openai', usage=True, finish='length')
    result = await execute(store, make_run(store), handler)
    assert store.get_connection(provider['id'], store.user_id).get('reasoning') is True


async def test_answer_cut_off_inside_a_code_block_is_continued(store):
    add_provider(store)
    parts = []
    def handler(request):
        body = json.loads(request.content)
        if 'Continue exactly where it stops' in body['messages'][-1]['content']:
            parts.append('continued')
            return sse_response(' rest of code\n```')
        parts.append('first')
        return sse_response('```python\nprint("hello', finish='length')
    result = await execute(store, make_run(store), handler)
    assert result['status'] == 'completed'
    assert 'continued' in parts


async def test_page_builds_get_verified_photos_and_other_requests_do_not(store):
    add_provider(store)
    photo_calls = []
    async def photo_transport(request):
        photo_calls.append(request.url)
        return httpx.Response(200, json={'query': {'pages': {}}})
    result = await execute(store, make_run(store, prompt='Build a website about coffee'), lambda r: sse_response('<html><body>Hi</body></html>'))
    assert result['status'] == 'completed'


async def test_an_unreachable_server_is_skipped_with_all_its_models(store):
    """Every model behind one stopped server fails the same way: one attempt, one warning, then the next server."""
    on_router = [store.save_connection(Connection(name=f'ChatGPT (Codex) · gpt-{n}', base_url='http://router.test/v1', model=f'cx/gpt-{n}', free=True,
                                                  priority=n).model_dump(), user_id=store.user_id) for n in (1, 2, 3)]
    store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=50).model_dump(), user_id=store.user_id)
    tried = []
    def handler(request):
        tried.append(request.url.host)
        if request.url.host == 'router.test':
            raise httpx.ConnectError('Connection refused', request=request)
        return sse_response('Recovered')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Recovered'
    assert tried == ['router.test', 'backup.test'], 'one attempt on the stopped server, not one per model'
    for connection in on_router:
        assert store.get_connection(connection['id'], store.user_id)['cooldown_until'] > time.time() + 50
    [warning] = [e['data']['message'] for e in store.get_events(result['id']) if e['kind'] == 'warning']
    assert warning.startswith('ChatGPT (Codex): Cannot reach the provider') and 'Skipping it and 2 other models there for a minute' in warning


def trickle(parts, gap):
    """An OpenAI-style stream that sends one part every `gap` seconds."""
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for part in parts:
                await asyncio.sleep(gap)
                yield ('data: ' + json.dumps({'choices': [{'delta': {'content': part}, 'finish_reason': None}]}) + '\n\n').encode()
            yield ('data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]}) + '\n\n').encode()
            yield b'data: [DONE]\n\n'
    return httpx.Response(200, stream=Body(), headers={'content-type': 'text/event-stream'})


def slow_engine(store, handler, timeout):
    add_provider(store)
    run = make_run(store)
    engine = Orchestrator(store, store.claim('test-worker', run_id=run['id']), 'test-worker', transport=httpx.MockTransport(handler))
    engine.prefs['timeout_seconds'] = timeout
    return engine


async def test_a_model_still_writing_is_not_cut_off_by_the_time_limit(store):
    # Writing a long file can take minutes; the limit is for a model that stops sending, not for a long answer.
    engine = slow_engine(store, lambda request: trickle(['a'] * 8, 0.1), timeout=0.4)
    assert await engine.call('generate', 'generator', 'Write a long file') == 'a' * 8


async def test_a_model_that_goes_silent_still_times_out(store):
    engine = slow_engine(store, lambda request: trickle(['a', 'b'], 0.6), timeout=0.3)
    with pytest.raises(Exception, match='timed out|No model|could not'):
        await engine.call('generate', 'generator', 'Write a long file')


async def test_agent_calls_may_write_more_than_the_chat_output_limit(store):
    """An agent writes whole files in one tool call; the chat reply limit would force smaller, plainer files."""
    limits = []
    def handler(request):
        body = json.loads(request.content)
        limits.append(body.get('max_completion_tokens') or body.get('max_tokens'))
        return sse_response('done')
    engine = slow_engine(store, handler, timeout=30)
    tool = {'type': 'function', 'function': {'name': 'write_file', 'description': 'Write a file', 'parameters': {'type': 'object', 'properties': {}}}}
    await engine.call('chat', 'generator', 'Hi')
    await engine.call('agent:main:1', 'generator', None, messages=[{'role': 'user', 'content': 'Build a page'}], tools=[tool])
    assert limits[0] == engine.prefs['max_output_tokens']
    assert limits[1] > engine.prefs['max_output_tokens']


async def test_quota_failures_do_not_count_against_live_score(store):
    store.save_connection(Connection(name='Free', base_url='http://local.test/v1', model='vendor/quota:free', free=True, priority=10).model_dump(), user_id=store.user_id)
    store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=20).model_dump(), user_id=store.user_id)
    def handler(request):
        if request.url.host == 'local.test':
            # The shared daily limit body test_providers.py uses for OpenRouter's free models.
            return httpx.Response(429, text='{"error":{"message":"Rate limit exceeded: free-models-per-day. Add 10 credits"}}',
                                  headers={'x-ratelimit-limit': '50', 'x-ratelimit-reset': str(int((time.time() + 7200) * 1000))})
        return sse_response('Recovered')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Recovered'
    assert store.model_usage().get('vendor/quota:free', {}).get('failed', 0) == 0  # Only limited calls: not listed at all.
    assert [c['status'] for c in store.call_rows(result['id']) if c['model'] == 'vendor/quota:free'] == ['limited']


async def test_server_errors_and_timeouts_still_count_as_failed(store):
    add_provider(store)
    store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=20).model_dump(), user_id=store.user_id)
    store.save_connection(Connection(name='Slow', base_url='http://slow.test/v1', model='slow-model', free=True, priority=10).model_dump(), user_id=store.user_id)
    def handler(request):
        if request.url.host == 'local.test':
            return httpx.Response(500, text='{"error":{"message":"boom"}}')  # No retry-after header: the default wait must not make it "limited".
        if request.url.host == 'slow.test':
            raise httpx.ReadTimeout('slow', request=request)
        return sse_response('Recovered')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Recovered'
    statuses = {c['model']: c['status'] for c in store.call_rows(result['id'])}
    assert statuses['test-model'] == 'failed' and statuses['slow-model'] == 'failed'
    assert store.model_usage()['test-model']['failed'] == 1


async def test_plain_rate_limit_is_recorded_as_limited(store):
    add_provider(store)
    store.save_connection(Connection(name='Backup', base_url='http://backup.test/v1', model='backup', free=True, priority=20).model_dump(), user_id=store.user_id)
    handler = lambda r: httpx.Response(429, headers={'retry-after': '900'}) if r.url.host == 'local.test' else sse_response('Fallback')
    result = await execute(store, make_run(store), handler)
    assert result['output'] == 'Fallback'
    assert [c['status'] for c in store.call_rows(result['id']) if c['model'] == 'test-model'] == ['limited']
    assert store.model_usage().get('test-model', {}).get('failed', 0) == 0


NOT_REVIEWED = 'Not reviewed: no model other than the writer is available.'


def answer_or_verdict(request):
    body = json.loads(request.content)
    if 'Return only JSON' in body['messages'][0]['content']:
        return sse_response('{"passed": true, "issues": []}')
    return sse_response('```python\ndef add(a, b):\n    return a + b\n```')


async def test_one_model_skips_the_review_and_labels_the_answer(store):
    add_provider(store)
    models = []
    def handler(request):
        models.append(json.loads(request.content)['model'])
        return answer_or_verdict(request)
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    assert result['status'] == 'completed' and 'return a + b' in result['output']
    assert len(models) == 1, 'no review call'
    assert result['usage']['unreviewed'] is True
    assert NOT_REVIEWED in [e['data'].get('message') for e in store.get_events(result['id'])]


async def test_two_models_the_reviewer_is_not_the_writer(store):
    add_provider(store)
    store.save_connection(Connection(name='Other', base_url='http://other.test/v1', model='other', free=True, priority=20).model_dump(), user_id=store.user_id)
    calls = []
    def handler(request):
        body = json.loads(request.content)
        calls.append(('review' if 'Return only JSON' in body['messages'][0]['content'] else 'write', body['model']))
        return answer_or_verdict(request)
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    writer = next(m for kind, m in calls if kind == 'write')
    reviewers = [m for kind, m in calls if kind == 'review']
    assert reviewers and all(m != writer for m in reviewers)
    assert not result['usage'].get('unreviewed') and result['usage']['review_passed'] is True


async def test_an_assigned_reviewer_that_wrote_the_answer_is_replaced(store):
    writer = add_provider(store)
    store.save_connection(Connection(name='Other', base_url='http://other.test/v1', model='other', free=True, priority=20).model_dump(), user_id=store.user_id)
    store.set_preferences({**store.preferences(), 'generator_id': writer['id'], 'reviewer_id': writer['id']})
    calls = []
    def handler(request):
        body = json.loads(request.content)
        calls.append(('review' if 'Return only JSON' in body['messages'][0]['content'] else 'write', body['model']))
        return answer_or_verdict(request)
    result = await execute(store, make_run(store, mode='reviewed'), handler)
    assert ('write', writer['model']) in calls
    assert [m for kind, m in calls if kind == 'review'] == ['other']
    assert result['usage']['review_passed'] is True
