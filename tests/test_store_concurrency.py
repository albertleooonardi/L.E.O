"""SQLite under concurrent writers: the API and the worker share one file in local installs, the CLI, and one-container
Railway mode. Writes must wait for the lock, never fail with "database is locked" (production review 2.2)."""
import threading
import uuid

from backend.config import Config
from backend.schemas import RunInput
from backend.store import Store

from .conftest import add_provider


def test_concurrent_run_submissions_never_hit_database_is_locked(store, tmp_path):
    add_provider(store)
    worker = Store(Config(data_dir=tmp_path))  # A second engine on the same file, as the worker process has.
    start, errors, created = threading.Barrier(21), [], []

    def submit(n):
        start.wait()
        try:
            for i in range(3):
                created.append(store.create_run(RunInput(prompt=f'task {n}.{i}', mode='quick', request_id=str(uuid.uuid4())),
                                                store.user_id)["id"])
        except Exception as exc:  # noqa: BLE001 - any failure is the bug under test.
            errors.append(repr(exc))

    def work():
        start.wait()
        try:
            for _ in range(30):
                run = worker.claim('worker-1', store.user_id)
                if run:
                    worker.heartbeat(run['id'], 'worker-1', store.user_id)
                    worker.event(run['id'], 'status', {'message': 'working'})
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=submit, args=(n,)) for n in range(20)] + [threading.Thread(target=work)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    worker.engine.dispose()
    assert not errors, errors[:3]
    assert len(created) == 60 and len(set(created)) == 60


def test_reads_do_not_take_the_write_lock(store):
    """A read transaction holds no write lock, so a writer can commit while a reader is still open."""
    add_provider(store)
    with store.engine.connect() as reader:
        reader.exec_driver_sql('SELECT count(*) FROM runs').scalar()
        store.create_run(RunInput(prompt='while reading', mode='quick', request_id=str(uuid.uuid4())), store.user_id)
