"""MCP sessions kept open across tool calls, for connectors whose server keeps state per session.

The agent browser gives each MCP session its own browser context, so a page opened in one call must still be there in
the next. A chat run (scope `run:<run id>`) or a CLI process (scope `cli:<user id>:<scope>`) keeps one session per
connector here until the run ends or the scope is closed; a CLI scope's session also closes when it sits idle too long
(a CLI process can exit without saying so, while a run waiting for approval must keep its page however long it waits).
"""
import asyncio
import contextlib
import logging
import time

from .mcp_client import MCPClient, MCPError, NeedsAuth, StaleSession

logger = logging.getLogger("leo.connector_sessions")


def _report(closing):
    """Log a failed close; a session that fails to close is gone all the same."""
    if not closing.cancelled() and closing.exception() is not None:
        logger.warning("Closing an MCP session failed", exc_info=closing.exception())


async def _finish(closing):
    """Run a close to the end in its own task. If the caller is cancelled (a worker stopping a run), the close still
    finishes (DELETE sent, httpx client closed) instead of being cut off and leaking the client. Errors are logged."""
    task = asyncio.ensure_future(closing)
    task.add_done_callback(_report)
    try:
        await asyncio.shield(task)
    except Exception:  # noqa: BLE001 - logged by _report.
        pass


class _Entry:
    """One open session. Its lock serializes calls, and closing waits for the call in flight."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.stack = self.client = None
        self.used = time.monotonic()
        self.closed = False


class SessionPool:
    def __init__(self, idle_seconds: float = 900):
        self.idle_seconds = idle_seconds
        self.entries = {}  # (connector id, scope) -> _Entry

    async def call(self, connector: dict, scope: str, tool: str, arguments: dict, token: str | None, transport) -> dict:
        """Call `tool` in this scope's session for the connector, opening it on first use.

        Only a session the server no longer knows (StaleSession), or a failure to open one, is retried, once, on a fresh
        session. Any other error (a timeout, a JSON-RPC error, a sign-in) is raised with the session kept and the call
        not repeated: the server may already have acted on it, and the page must survive one bad call."""
        await self._close_idle()
        key = (connector["id"], scope)
        while True:
            entry = self.entries.setdefault(key, _Entry())
            async with entry.lock:
                # Defensive: entries leave `entries` before they are closed, and asyncio.Lock wakes waiters in order, so
                # a call queued on this entry runs before the close does. Never use a closed entry all the same.
                if entry.closed:
                    continue
                try:
                    return await self._call(entry, connector, tool, arguments, token, transport)
                finally:
                    entry.used = time.monotonic()

    async def close_scope(self, scope: str) -> None:
        """Close every session of this scope: the run ended, or the CLI process is done."""
        for key in [key for key in self.entries if key[1] == scope]:
            await _finish(self._close(self.entries.pop(key)))

    async def _call(self, entry, connector, tool, arguments, token, transport):
        for attempt in range(2):
            if entry.client is None:
                try:
                    await self._open(entry, connector, token, transport)
                except NeedsAuth:
                    raise
                except MCPError:
                    if attempt:
                        raise
                    continue
            entry.client.token = token  # A refreshed token is used on the open session.
            try:
                return await entry.client.call_tool(tool, arguments)
            except StaleSession:
                await self._shut(entry)
                if attempt:
                    raise

    @staticmethod
    async def _open(entry, connector, token, transport):
        stack = contextlib.AsyncExitStack()
        client = MCPClient(connector["url"], token, transport)
        await stack.enter_async_context(client.session())
        entry.stack, entry.client = stack, client

    @staticmethod
    async def _shut(entry):
        """End the entry's session (sending DELETE), leaving the entry ready to open a new one."""
        stack, entry.stack, entry.client = entry.stack, None, None
        if stack:
            await _finish(stack.aclose())

    async def _close(self, entry):
        async with entry.lock:
            entry.closed = True
            await self._shut(entry)

    async def _close_idle(self):
        """Close CLI sessions nobody has used for idle_seconds. Busy entries (a call in flight or waiting) are skipped.
        Run scopes are never swept: the worker closes them when the run ends, and a waiting run keeps its page."""
        now = time.monotonic()
        idle = [(key, entry) for key, entry in self.entries.items()
                if key[1].startswith("cli:") and now - entry.used >= self.idle_seconds]
        for key, entry in idle:
            # Re-checked after each await: the entry may have been used, replaced or closed meanwhile.
            if self.entries.get(key) is entry and not entry.lock.locked() and now - entry.used >= self.idle_seconds:
                del self.entries[key]
                await _finish(self._close(entry))


POOL = SessionPool()
