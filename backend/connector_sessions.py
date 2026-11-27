"""MCP sessions kept open across tool calls, for connectors whose server keeps state per session.

The agent browser gives each MCP session its own browser context, so a page opened in one call must still be there in
the next. A chat run (scope `run:<run id>`) or a CLI process (scope `cli:<user id>:<scope>`) keeps one session per
connector here until the run ends, the scope is closed, or the session sits idle too long.
"""
import asyncio
import contextlib
import logging
import time

from .mcp_client import MCPClient, MCPError, NeedsAuth

logger = logging.getLogger("leo.connector_sessions")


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
        """Call `tool` in this scope's session for the connector, opening it on first use. A failed call (other than
        the server asking for a sign-in) drops the session and is tried once more on a fresh one."""
        await self._close_idle()
        key = (connector["id"], scope)
        while True:
            entry = self.entries.setdefault(key, _Entry())
            async with entry.lock:
                if entry.closed:  # Closed while this call waited for it; open a new one.
                    continue
                try:
                    return await self._call(entry, connector, tool, arguments, token, transport)
                finally:
                    entry.used = time.monotonic()

    async def close_scope(self, scope: str) -> None:
        """Close every session of this scope: the run ended, or the CLI process is done."""
        for key in [key for key in self.entries if key[1] == scope]:
            await self._close(self.entries.pop(key))

    async def _call(self, entry, connector, tool, arguments, token, transport):
        for attempt in range(2):
            try:
                if entry.client is None:
                    await self._open(entry, connector, token, transport)
                entry.client.token = token  # A refreshed token is used on the open session.
                return await entry.client.call_tool(tool, arguments)
            except NeedsAuth:  # The session stays: the caller may refresh the token and call again on it.
                raise
            except MCPError:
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
            try:
                await stack.aclose()
            except Exception:  # noqa: BLE001 - a session that fails to close is gone all the same.
                logger.warning("Closing an MCP session failed", exc_info=True)

    async def _close(self, entry):
        async with entry.lock:
            entry.closed = True
            await self._shut(entry)

    async def _close_idle(self):
        """Close sessions nobody has used for idle_seconds. Busy entries (a call in flight or waiting) are skipped."""
        now = time.monotonic()
        idle = [(key, entry) for key, entry in self.entries.items() if now - entry.used >= self.idle_seconds]
        for key, entry in idle:
            # Re-checked after each await: the entry may have been used, replaced or closed meanwhile.
            if self.entries.get(key) is entry and not entry.lock.locked() and now - entry.used >= self.idle_seconds:
                del self.entries[key]
                await self._close(entry)


POOL = SessionPool()
