"""One worker runs several runs at once, and one user cannot hold every slot (production review 3.3)."""
import asyncio
import time
import uuid

from sqlalchemy import update

from backend import worker
from backend.auth import Auth
from backend.schemas import Connection, RunInput
from backend.store import runs

from .conftest import add_provider


def second_user(store):
    other = store.create_user('other', Auth.hash_password('otherpass123'))
    store.save_connection(Connection(name='Other test', protocol='openai', base_url='http://local.test/v1', model='test-model',
                                     free=True, local=True).model_dump(), user_id=other['id'])
    return other['id']


def submit(store, user_id, prompt):
    return store.create_run(RunInput(prompt=prompt, mode='quick', request_id=str(uuid.uuid4())), user_id)['id']


def test_claim_holds_back_a_user_at_their_limit(store):
    add_provider(store)
    other = second_user(store)
    first = [submit(store, store.user_id, f'mine {n}') for n in range(3)]
    theirs = submit(store, other, 'theirs')

    claimed = [store.claim('w', per_user=2) for _ in range(3)]
    assert [run['id'] for run in claimed] == [first[0], first[1], theirs], 'the third run of the first user waits'
    assert store.claim('w', per_user=2) is None

    with store.writing.begin() as db:
        db.execute(update(runs).where(runs.c.id == first[0]).values(status='completed'))
    assert store.claim('w', per_user=2)['id'] == first[2], 'a finished run frees the slot'


def test_claim_counts_runs_held_by_other_workers(store):
    add_provider(store)
    first = [submit(store, store.user_id, f'mine {n}') for n in range(2)]
    assert store.claim('worker-a', per_user=1)['id'] == first[0]
    assert store.claim('worker-b', per_user=1) is None
    assert store.claim('worker-b')['id'] == first[1], 'without a limit nothing waits'


def test_claim_lets_a_lapsed_lease_be_resumed(store):
    add_provider(store)
    first = submit(store, store.user_id, 'interrupted')
    assert store.claim('worker-a', per_user=1)['id'] == first
    with store.writing.begin() as db:
        db.execute(update(runs).where(runs.c.id == first).values(lease_until=0))  # worker-a died
    assert store.claim('worker-b', per_user=1)['id'] == first


async def test_worker_runs_several_runs_at_once(store, monkeypatch):
    add_provider(store)
    other = second_user(store)
    for user_id in (store.user_id, store.user_id, other):
        submit(store, user_id, 'slow')
    store.config.worker_concurrency, store.config.worker_per_user = 3, 2
    running, peak, release = set(), [0], asyncio.Event()

    async def slow(store_, run, owner, transport=None, sandbox=None):
        running.add(run['id'])
        peak[0] = max(peak[0], len(running))
        await release.wait()
        running.discard(run['id'])

    monkeypatch.setattr(worker, 'execute', slow)
    serving = asyncio.create_task(worker.serve(store))
    try:
        async with asyncio.timeout(10):
            while len(running) < 3:
                await asyncio.sleep(0.05)
        assert peak[0] == 3, 'all three started before any finished'
    finally:
        release.set()
        serving.cancel()
        await asyncio.gather(serving, return_exceptions=True)


async def test_worker_keeps_to_its_slots(store, monkeypatch):
    add_provider(store)
    other = second_user(store)
    for n in range(3):
        submit(store, other if n == 2 else store.user_id, f'run {n}')
    store.config.worker_concurrency, store.config.worker_per_user = 2, 2
    started, release = [], asyncio.Event()

    async def slow(store_, run, owner, transport=None, sandbox=None):
        started.append(run['id'])
        await release.wait()

    monkeypatch.setattr(worker, 'execute', slow)
    serving = asyncio.create_task(worker.serve(store))
    try:
        async with asyncio.timeout(10):
            while len(started) < 2:
                await asyncio.sleep(0.05)
        await asyncio.sleep(1.2)  # More than two idle polls: a third claim would have happened by now.
        assert len(started) == 2
        release.set()
        async with asyncio.timeout(10):
            while len(started) < 3:
                await asyncio.sleep(0.05)
    finally:
        release.set()
        serving.cancel()
        await asyncio.gather(serving, return_exceptions=True)


async def test_a_failing_run_does_not_stop_the_worker(store, monkeypatch, caplog):
    add_provider(store)
    for n in range(2):
        submit(store, store.user_id, f'run {n}')
    store.config.worker_concurrency, store.config.worker_per_user = 1, 1
    seen = []

    async def flaky(store_, run, owner, transport=None, sandbox=None):
        seen.append(run['id'])
        with store_.writing.begin() as db:
            db.execute(update(runs).where(runs.c.id == run['id']).values(status='failed'))
        if len(seen) == 1:
            raise RuntimeError('boom')

    monkeypatch.setattr(worker, 'execute', flaky)
    serving = asyncio.create_task(worker.serve(store))
    try:
        async with asyncio.timeout(10):
            while len(seen) < 2:
                await asyncio.sleep(0.05)
    finally:
        serving.cancel()
        await asyncio.gather(serving, return_exceptions=True)
    assert 'A run failed in the worker' in caplog.text


def test_claim_skips_runs_this_worker_is_still_working_on(store):
    add_provider(store)
    first = submit(store, store.user_id, 'long')
    assert store.claim('w', per_user=2)['id'] == first
    with store.writing.begin() as db:
        db.execute(update(runs).where(runs.c.id == first).values(lease_until=0))  # the loop was blocked past the lease
    assert store.claim('w', per_user=2, skip={first}) is None
    assert store.claim('other-worker', per_user=2)['id'] == first


class SlowStore:
    """A store whose calls block like a SQLite write lock; the real store is behind it."""

    def __init__(self, store, delay, beat=True):
        self.store, self.delay, self.beat = store, delay, beat

    def get_run(self, *args, **kwargs):
        time.sleep(self.delay)
        return self.store.get_run(*args, **kwargs)

    def heartbeat(self, *args, **kwargs):
        return self.beat and self.store.heartbeat(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.store, name)


class Looping:
    """An engine that keeps dispatching work (a step every 0.05 s) until it is cancelled."""
    steps = 0

    def __init__(self, *args, **kwargs):
        pass

    async def execute(self):
        while True:
            Looping.steps += 1
            await asyncio.sleep(0.05)

    def limits(self):
        return (0, 0, 0, 10 ** 9)

    def usage(self):
        return {}


async def test_a_blocked_store_call_leaves_the_event_loop_responsive(store, monkeypatch):
    add_provider(store)
    run_id = submit(store, store.user_id, 'long')
    monkeypatch.setattr(worker, 'Orchestrator', Looping)
    Looping.steps = 0
    ticks = []

    async def ticker():
        while True:
            ticks.append(time.monotonic())
            await asyncio.sleep(0.05)

    watcher = asyncio.create_task(ticker())
    running = asyncio.create_task(worker.process_one(SlowStore(store, 0.8), 'w', run_id=run_id))
    try:
        await asyncio.sleep(1.6)  # The loop's store calls block for 0.8 s each.
    finally:
        store.cancel(run_id, store.user_id)
        await asyncio.wait_for(running, 10)
        watcher.cancel()
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert max(gaps) < 0.4, 'a store call waiting on a lock does not freeze other tasks'
    assert Looping.steps > 20


async def test_a_worker_stops_dispatching_once_it_loses_its_lease(store, monkeypatch):
    add_provider(store)
    run_id = submit(store, store.user_id, 'long')
    monkeypatch.setattr(worker, 'Orchestrator', Looping)
    Looping.steps = 0
    await asyncio.wait_for(worker.process_one(SlowStore(store, 0, beat=False), 'w', run_id=run_id), 10)
    stopped_at = Looping.steps
    await asyncio.sleep(0.3)
    assert 0 < stopped_at and Looping.steps == stopped_at, 'no more steps after the heartbeat is refused'


async def test_a_store_call_that_outlasts_the_lease_stops_the_run(store, monkeypatch):
    add_provider(store)
    run_id = submit(store, store.user_id, 'long')
    monkeypatch.setattr(worker, 'Orchestrator', Looping)
    monkeypatch.setattr(worker, 'LEASE_SECONDS', 2)
    monkeypatch.setattr(worker, 'LEASE_MARGIN', 1)
    Looping.steps = 0
    await asyncio.wait_for(worker.process_one(SlowStore(store, 3), 'w', run_id=run_id), 10)
    stopped_at = Looping.steps
    await asyncio.sleep(0.3)
    assert Looping.steps == stopped_at and stopped_at > 0


async def test_worker_shutdown_finishes_a_requested_stop(store, monkeypatch):
    add_provider(store)
    run_id = submit(store, store.user_id, "long")
    entered = asyncio.Event()

    class RunningEngine(Looping):
        async def execute(self):
            entered.set()
            await asyncio.Future()

    monkeypatch.setattr(worker, "Orchestrator", RunningEngine)
    driving = asyncio.create_task(worker.process_one(store, "w", run_id=run_id))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert store.cancel(run_id, store.user_id)
    finally:
        driving.cancel()
        await asyncio.gather(driving, return_exceptions=True)

    assert store.get_run(run_id, store.user_id)["status"] == "cancelled"
    assert len(store.events_of(run_id, "done")) == 1


def test_stop_settles_a_run_with_an_expired_worker_lease(store):
    add_provider(store)
    run_id = submit(store, store.user_id, "long")
    store.claim("w", run_id=run_id)
    assert store.cancel(run_id, store.user_id)
    with store.writing.begin() as db:
        db.execute(update(runs).where(runs.c.id == run_id).values(lease_until=0))
    assert store.cancel(run_id, store.user_id)
    assert store.get_run(run_id, store.user_id)["status"] == "cancelled"
    assert len(store.events_of(run_id, "done")) == 1
