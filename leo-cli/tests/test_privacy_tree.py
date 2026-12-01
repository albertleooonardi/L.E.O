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
    _, session = await run(members(), project, team)
    assert session.status == 'waiting' and not team.calls
