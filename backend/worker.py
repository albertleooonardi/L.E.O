"""Run with `python -m backend.worker`; jobs outlive API connections."""
import asyncio
import logging
import time
import uuid

from . import connector_sessions
from .config import Config
from .mcp_client import quiet_http_logs
from .orchestrator import Orchestrator
from .sandbox import Sandbox
from .store import Store

logger = logging.getLogger("leo.worker")


async def process_one(store, owner, transport=None, sandbox=None, run_id=None, codex_quota=None):
    run = store.claim(owner, run_id=run_id)
    if not run:
        return False
    user_id = run.get("user_id")
    if codex_quota is not None:
        run["state"]["codex_quota"] = codex_quota
        store.checkpoint(run["id"], owner, user_id, state=run["state"])
    engine = Orchestrator(store, run, owner, transport, sandbox)
    task = asyncio.create_task(engine.execute())
    try:
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=0.5)
            if done:
                break
            current = store.get_run(run["id"], user_id, True)
            if not current or not store.heartbeat(run["id"], owner, user_id):
                task.cancel()
                break
            if current["cancel_requested"]:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                engine = Orchestrator(store, current, owner, transport)
                store.finish(run["id"], owner, "cancelled", error="Stopped by user", usage=engine.usage(), user_id=user_id)
                return True
            # Agent runs count their time from the last approval, since waiting for the owner is not work.
            if time.time() - max(run["created_at"], run["state"].get("resumed_at") or 0) > engine.limits()[3]:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                engine = Orchestrator(store, current, owner, transport)
                store.finish(run["id"], owner, "failed", error="Run time limit reached", usage=engine.usage(), user_id=user_id)
                return True
        await asyncio.gather(task, return_exceptions=False)
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await close_sessions(store, run["id"], user_id)
    return True


async def close_sessions(store, run_id, user_id):
    """Close the run's connector sessions, unless it is waiting for an approval: its browser page must survive that."""
    try:
        current = store.get_run(run_id, user_id, True)
        if not current or current["status"] != "waiting":
            await connector_sessions.POOL.close_scope(f"run:{run_id}")
    except Exception:  # noqa: BLE001 - never let cleanup hide how the run ended.
        logger.exception("Closing the run's connector sessions failed")


async def serve(store=None):
    config = store.config if store else Config()
    store = store or Store(config)
    sandbox = Sandbox(config.sandbox_url, config.sandbox_token) if config.sandbox_url else None
    owner = str(uuid.uuid4())
    logger.info("Worker ready" + ("" if sandbox else "; agent mode is off (LEO_SANDBOX_URL is not set)"))
    while True:
        try:
            if not await process_one(store, owner, sandbox=sandbox):
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Worker iteration failed")
            await asyncio.sleep(1)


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
