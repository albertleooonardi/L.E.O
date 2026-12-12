"""Run with `python -m backend.worker`; jobs outlive API connections."""
import asyncio
import functools
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import connector_sessions
from .config import Config
from .mcp_client import quiet_http_logs
from .orchestrator import Orchestrator
from .sandbox import Sandbox
from .store import LEASE_SECONDS, LostLease, Store

logger = logging.getLogger("leo.worker")

# The store is synchronous and SQLite can make a call wait for a lock. These calls run on a small fixed set of threads so
# that waiting never freezes the event loop (token streams, cancellation, other runs' heartbeats).
DB_THREADS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="leo-db")
# A worker that has not renewed its lease for this long must assume another worker may take the run over, and stops.
LEASE_MARGIN = 5


async def blocking(function, *args, **kwargs):
    return await asyncio.get_running_loop().run_in_executor(DB_THREADS, functools.partial(function, *args, **kwargs))


async def process_one(store, owner, transport=None, sandbox=None, run_id=None):
    run = await blocking(store.claim, owner, run_id=run_id)
    if not run:
        return False
    return await execute(store, run, owner, transport, sandbox)


async def execute(store, run, owner, transport=None, sandbox=None):
    """Work on a claimed run until it ends, is cancelled, or runs out of time."""
    user_id = run.get("user_id")
    engine = Orchestrator(store, run, owner, transport, sandbox)
    task = asyncio.create_task(engine.execute())
    renewed = time.monotonic()  # When the store last confirmed this worker's lease.
    try:
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=0.5)
            if done:
                break
            # A store call that hangs must not outlast the lease: past it, another worker may own the run, so stop.
            budget = LEASE_SECONDS - LEASE_MARGIN - (time.monotonic() - renewed)
            try:
                current, held = await asyncio.wait_for(blocking(_renew, store, run["id"], owner, user_id), max(budget, 0.01))
            except asyncio.TimeoutError:
                current, held = None, False
            if not current or not held:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                break
            renewed = time.monotonic()
            if current["cancel_requested"]:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await finish_stopped(store, current, owner, transport)
                return True
            # Agent runs count their time from the last approval, since waiting for the owner is not work.
            if time.time() - max(run["created_at"], run["state"].get("resumed_at") or 0) > engine.limits()[3]:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                engine = Orchestrator(store, current, owner, transport)
                await blocking(store.finish, run["id"], owner, "failed", error="Run time limit reached", usage=await blocking(engine.usage), user_id=user_id)
                return True
        if task.cancelled():
            return True
        await asyncio.gather(task, return_exceptions=False)
    except asyncio.CancelledError:
        # Closing the CLI can interrupt its worker between recording Esc and the next heartbeat.
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        current = await blocking(store.get_run, run["id"], user_id, True)
        if current and current["status"] == "running" and current["lease_owner"] == owner and current["cancel_requested"]:
            try:
                await finish_stopped(store, current, owner, transport)
            except LostLease:
                pass
        raise
    except LostLease:
        # The engine can settle the run while cancellation or timeout is being handled.
        pass
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await close_sessions(store, run["id"], user_id)
    return True


async def finish_stopped(store, run, owner, transport):
    engine = Orchestrator(store, run, owner, transport)
    await blocking(store.finish, run["id"], owner, "cancelled", error="Stopped by user",
                   usage=await blocking(engine.usage), user_id=run.get("user_id"))


def _renew(store, run_id, owner, user_id):
    """The run as stored and whether this worker still holds its lease (renewed by the call)."""
    current = store.get_run(run_id, user_id, True)
    return current, bool(current and store.heartbeat(run_id, owner, user_id))


async def close_sessions(store, run_id, user_id):
    """Close the run's connector sessions, unless it is waiting for an approval: its browser page must survive that."""
    try:
        current = await blocking(store.get_run, run_id, user_id, True)
        if not current or current["status"] != "waiting":
            await connector_sessions.POOL.close_scope(f"run:{run_id}")
    except Exception:  # noqa: BLE001 - never let cleanup hide how the run ended.
        logger.exception("Closing the run's connector sessions failed")


async def maintain_history(store):
    while True:
        try:
            await asyncio.to_thread(store.prune_history)
        except Exception:
            logger.exception("History cleanup failed")
        await asyncio.sleep(60)


async def serve(store=None):
    config = store.config if store else Config()
    store = store or Store(config)
    sandbox = Sandbox(config.sandbox_url, config.sandbox_token) if config.sandbox_url else None
    owner = str(uuid.uuid4())
    slots, per_user = config.worker_concurrency, min(config.worker_per_user, config.worker_concurrency)
    logger.info(f"Worker ready: up to {slots} runs at once, {per_user} per user"
                + ("" if sandbox else "; agent mode is off (LEO_SANDBOX_URL is not set)"))
    maintenance = asyncio.create_task(maintain_history(store))
    active = {}  # task -> run id
    try:
        while True:
            if len(active) >= slots:
                await asyncio.wait(set(active), return_when=asyncio.FIRST_COMPLETED)
                continue
            try:
                run = await blocking(store.claim, owner, per_user=per_user, skip=set(active.values()))
            except Exception:
                logger.exception("Claiming a run failed")
                await asyncio.sleep(1)
                continue
            if not run:
                await asyncio.sleep(0.5)
                continue
            task = asyncio.create_task(execute(store, run, owner, sandbox=sandbox))
            active[task] = run["id"]
            task.add_done_callback(lambda done: (active.pop(done, None), _report(done)))
    finally:
        # Stopping: the runs' leases lapse within 30 s and another worker (or this one, restarted) resumes them.
        for task in list(active):
            task.cancel()
        maintenance.cancel()
        await asyncio.gather(maintenance, *list(active), return_exceptions=True)


def _report(task):
    if not task.cancelled() and task.exception():
        logger.error("A run failed in the worker", exc_info=task.exception())


def configure_logging():
    """INFO logs for L.E.O., without the HTTP client's request lines: httpx logs every request's full URL at INFO, and a
    connector's URL can carry a secret (the agent browser's is http://browser-relay:8931/<secret>/mcp in Docker)."""
    logging.basicConfig(level=logging.INFO)
    quiet_http_logs()


if __name__ == "__main__":
    configure_logging()
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
