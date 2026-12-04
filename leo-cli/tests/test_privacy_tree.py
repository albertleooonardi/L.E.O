"""Private projects through real sessions: only trusted services see the work, and nothing falls back past them."""
import asyncio
import json

from test_sessions import project  # noqa: F401 (fixture)
from test_tree import Team, delegate, members, run  # noqa: F401 (fixture)


def private(project, trusted):
    (project / '.leo-cli').mkdir(exist_ok=True)
    (project / '.leo-cli' / 'settings.json').write_text(json.dumps({'privacy': {'mode': 'private', 'trusted': trusted}}))


async def test_a_private_project_uses_only_trusted_services(members, project):
    private(project, ['strong-m'])
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']})
    await run(members(), project, team)
    assert {c['model'] for c in team.calls} == {'strong-m'}


async def test_a_private_project_fails_closed_and_asks(members, project):
    private(project, ['strong-m'])
    team = Team({'ROOT': ['done']}, fail_models=('strong-m',))
    sessions, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private'
    assert {c['model'] for c in team.calls} == {'strong-m'}
    sessions.answer(session, 'deny')
    await asyncio.wait_for(session.task, 30)
    assert 'no trusted model' in (session.run['error'] or '').lower()


async def test_trusted_services_without_a_model_pause_instead_of_crashing(members, project):
    private(project, ['Nobody'])
    team = Team({'ROOT': ['done']})
    _, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private' and not team.calls


async def test_unreadable_settings_fail_closed(members, project):
    (project / '.leo-cli').mkdir(exist_ok=True)
    (project / '.leo-cli' / 'settings.json').write_text('{"privacy": ')
    team = Team({'ROOT': ['done']})
    sessions, session = await run(members(), project, team)
    assert session.status == 'waiting' and not team.calls
    warnings = [e['data']['message'] for e in sessions.events(session) if e['kind'] == 'warning']
    assert sum('could not be read' in w for w in warnings) == 1, 'the owner is told why, once'


async def test_a_worker_falling_back_stays_on_trusted_services(members, project):
    private(project, ['strong-m', 'light-m'])
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']}, fail_models=('light-m',))
    await run(members(), project, team)
    assert 'standard-m' not in {c['model'] for c in team.calls}


async def test_no_at_the_root_after_work_stops_the_run(members, project):
    private(project, ['strong-m', 'light-m'])
    seen = []

    def after_the_worker(call):
        """The worker's call answers; every call after it fails, so the root, with work done, finds no trusted model."""
        if seen:
            return True
        if 'WORK-A' in call['task']:
            seen.append(call)
        return False

    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']}, fail_when=after_the_worker)
    sessions, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private'
    sessions.answer(session, 'deny')
    await asyncio.wait_for(session.task, 30)
    assert session.status == 'failed' and 'no trusted model' in session.run['error'].lower()


async def test_no_in_a_child_stops_the_whole_run(members, project):
    private(project, ['strong-m', 'light-m'])
    team = Team({'ROOT': [[delegate('WORK-A', size='small')], 'done'], 'WORK-A': ['done A']},
                fail_when=lambda call: 'WORK-A' in call['task'])
    sessions, session = await run(members(), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private'
    sessions.answer(session, 'deny')
    await asyncio.wait_for(session.task, 30)
    assert session.status == 'failed' and 'no trusted model' in session.run['error'].lower()


async def test_a_summary_with_no_trusted_model_asks_too(members, project):
    private(project, ['strong-m'])  # One level: the root works alone, and its long outputs need a summary.
    big = ('bash', {'command': 'yes x | head -c 6000'})
    team = Team({'ROOT': [[big]] * 6 + ['done']}, fail_when=lambda call: call['task'].startswith('WORK LOG'))
    _, session = await run(members(context_tokens=9000, max_output_tokens=1000), project, team)
    assert session.status == 'waiting' and session.approval['kind'] == 'private'
