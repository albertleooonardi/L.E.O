"""Each user's connectors (remote MCP servers): connecting with a token or an OAuth sign-in, listing and calling tools.

Used by the API (Settings → Connectors) and by the worker, whose sub-agents call connector tools during a run.
"""
import re
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from . import connector_sessions, extras, mcp_auth
from .mcp_client import MCPClient, MCPError, NeedsAuth, check_url

PERMISSIONS = ("ask", "allow", "deny")

# The built-in agent browser: Playwright MCP that the launcher runs on loopback (Config.browser_url).
BROWSER = "browser"
# Its tools that start at Allow (names as @playwright/mcp 0.0.86 lists them): going to a page and looking at it.
# Everything that acts on a page (click, type, fill forms) starts at Ask; BROWSER_BLOCK tools are never offered.
BROWSER_ALLOW = frozenset({"browser_navigate", "browser_navigate_back", "browser_snapshot", "browser_take_screenshot",
                           "browser_tabs", "browser_wait_for", "browser_console_messages", "browser_network_requests"})
# Its tools that are never offered, whatever a stored tool list or permission says: running code in the browser server
# (host code execution and network access around the egress proxy) and handing local files to a page.
# deploy/browser/server.js already hides and refuses them; this is the app's own check.
BROWSER_BLOCK = frozenset({"browser_run_code_unsafe", "browser_file_upload", "browser_drop"})
_ensuring = threading.Lock()


def is_builtin_browser(connector):
    return connector.get("builtin") == BROWSER


def redacted(url):
    """An address as users may see it: the path segments before the last one (the agent browser's per-launch secret)
    shown as …, so `http://127.0.0.1:8931/<secret>/mcp` becomes `http://127.0.0.1:8931/…/mcp`."""
    parts = urlsplit(url or "")
    segments = parts.path.split("/")
    path = "/".join(s if not s or i == len(segments) - 1 else "…" for i, s in enumerate(segments))
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], path, "", ""))


def address(connector, config):
    """Where a call to this connector goes. The built-in browser is always at the launcher's current address, read from
    the config at call time: its secret changes at every launch and is never stored, so the saved row holds only the
    redacted form. Every other connector is at its own saved URL."""
    if not is_builtin_browser(connector):
        return connector["url"]
    if not config.browser_url:
        raise MCPError("L.E.O.'s agent browser is not running; start L.E.O. with ./start.sh")
    return config.browser_url


def ensure_builtin_browser(store, user_id):
    """The user's built-in Browser connector, created on first use; None when off. Its row holds the redacted address
    (for display), never the secret, and a row saved with a full address by an older version is overwritten here."""
    url = store.config.browser_url or (f"http://127.0.0.1:{extras.manager.ports['browser']}/…/mcp"
                                      if extras.manager and extras.manager.offers("browser") else "")
    if not url:
        return None
    shown = redacted(url)
    with _ensuring:  # Two pages loading at once must not create two browsers.
        found = next((c for c in store.list_connectors(user_id) if is_builtin_browser(c)), None)
        if not found:
            return store.create_connector(user_id, {"name": "Browser", "url": shown, "auth": "none", "enabled": True, "builtin": BROWSER,
                                                    "status": "new", "error": None, "tools": [], "permissions": {}})
        if found["url"] != shown:
            return store.update_connector(found["id"], user_id, config={"url": shown})
        return found


def blocked(connector, tool_name):
    return is_builtin_browser(connector) and tool_name in BROWSER_BLOCK


def usable_tools(connector):
    """The connector's tools that may be shown and called: all of them, except BROWSER_BLOCK on the built-in browser."""
    return [tool for tool in connector.get("tools") or [] if not blocked(connector, tool["name"])]


def usable_permissions(connector):
    return {name: value for name, value in (connector.get("permissions") or {}).items() if not blocked(connector, name)}


def visible(connector, config):
    """Whether the user sees and can use this connector: the built-in browser only while the launcher runs one."""
    return not is_builtin_browser(connector) or bool(config.browser_url) or bool(extras.manager and extras.manager.offers("browser"))


def default_permission(connector, tool):
    """Where a newly listed tool starts: the built-in browser's look-only tools at Allow, everything else at Ask."""
    return "allow" if is_builtin_browser(connector) and tool["name"] in BROWSER_ALLOW else "ask"


def slug(name):
    """A connector's prefix in model-facing tool names: `linear__create_issue`."""
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")[:24] or "mcp"


def public(connector):
    """What the browser may see: everything but the secret (and the built-in browser's address only redacted)."""
    secret = connector.get("secret") or {}
    oauth = secret.get("oauth") or {}
    shown = {key: connector.get(key) for key in ("id", "name", "url", "enabled", "auth", "status", "error", "created_at", "builtin")}
    if is_builtin_browser(connector):
        shown["url"] = redacted(shown["url"])
    return {**shown,
            "tools": usable_tools(connector), "permissions": usable_permissions(connector),
            "signed_in": bool(secret.get("token") or oauth.get("tokens")), "needs_client": bool(connector.get("needs_client"))}


def tool_specs(active):
    """Model tool definitions for these connectors, without denied tools or tools whose schema a provider would reject.
    Returns (specs, index from model-facing name to (connector id, tool name), skipped tool names)."""
    specs, index, skipped = [], {}, []
    for connector in active:
        prefix, permissions = slug(connector.get("name")), connector.get("permissions") or {}
        for tool in usable_tools(connector):
            if permissions.get(tool["name"], "ask") == "deny":
                continue
            schema = tool.get("input_schema")
            name = f"{prefix}__{re.sub(r'[^A-Za-z0-9_-]', '_', tool['name'])}"[:64]
            if not isinstance(schema, dict) or schema.get("type") != "object" or name in index:
                skipped.append(f"{connector.get('name')} · {tool['name']}")
                continue
            index[name] = (connector["id"], tool["name"])
            specs.append({"name": name, "description": f"[{connector.get('name')}] {tool.get('description') or tool['name']}"[:1024],
                          "parameters": schema})
    return specs, index, skipped


class Connectors:
    def __init__(self, store, transport=None):
        self.store, self.transport = store, transport

    @property
    def allow_private(self):
        return self.store.config.mcp_allow_private

    def mark(self, connector, status, error=None):
        self.store.update_connector(connector["id"], connector["user_id"], config={"status": status, "error": error})
        connector.update(status=status, error=error)

    async def token(self, connector, force_refresh=False):
        """The bearer token to send, refreshing an OAuth token that expired (or that the server just refused)."""
        secret = connector.get("secret") or {}
        if connector.get("auth") == "token":
            return secret.get("token")
        if connector.get("auth") != "oauth":
            return None
        oauth = secret.get("oauth") or {}
        tokens = oauth.get("tokens")
        if not tokens:
            raise NeedsAuth()
        if force_refresh or (tokens.get("expires_at") and tokens["expires_at"] < time.time() + 60):
            try:
                tokens = await mcp_auth.refresh(oauth["meta"], oauth["client"], tokens.get("refresh_token"), self.transport)
            except MCPError as exc:
                self.mark(connector, "sign_in", str(exc))
                raise NeedsAuth() from exc
            connector["secret"] = {**secret, "oauth": {**oauth, "tokens": tokens}}
            self.store.update_connector(connector["id"], connector["user_id"], secret=connector["secret"])
        return tokens["access_token"]

    async def check(self, connector):
        """The address to connect to, refusing one that is not allowed. Every call goes through here, pooled or not.
        The one exception is the built-in browser: it connects only to the address the launcher configured (loopback),
        never to a stored URL, so no other connector, whatever its URL or name, can borrow it."""
        if is_builtin_browser(connector) and extras.manager and extras.manager.offers("browser"):
            try:
                self.store.config.browser_url = await extras.manager.ensure("browser")
            except extras.ExtraError as exc:
                raise MCPError(str(exc)) from exc
        url = address(connector, self.store.config)
        if not is_builtin_browser(connector):
            await check_url(url, self.allow_private)
        return url

    async def signed(self, connector, attempt):
        """Run `attempt(token)`; an OAuth connector gets one token refresh after a 401."""
        for retry in range(2):
            token = await self.token(connector, force_refresh=retry == 1)
            try:
                return await attempt(token)
            except NeedsAuth:
                if retry or connector.get("auth") != "oauth":
                    self.mark(connector, "sign_in" if connector.get("auth") == "oauth" else "error",
                              "Sign in again" if connector.get("auth") == "oauth" else "The connector refused the token")
                    raise

    async def session(self, connector, action):
        """Run `action(client)` in a fresh MCP session; an OAuth connector gets one token refresh after a 401."""
        url = await self.check(connector)

        async def attempt(token):
            client = MCPClient(url, token, self.transport)
            async with client.session():
                return await action(client)

        return await self.signed(connector, attempt)

    async def refresh_tools(self, connector):
        """Re-read the tool list. Tools that disappeared lose their permission; new ones start at `default_permission`."""
        try:
            tools = await self.session(connector, lambda client: client.list_tools())
        except NeedsAuth:
            raise
        except MCPError as exc:
            self.mark(connector, "error", str(exc))
            raise
        tools = [tool for tool in tools if not blocked(connector, tool["name"])]
        old = connector.get("permissions") or {}
        permissions = {tool["name"]: old.get(tool["name"]) or default_permission(connector, tool) for tool in tools}
        return self.store.update_connector(connector["id"], connector["user_id"],
                                           config={"tools": tools, "permissions": permissions, "status": "connected", "error": None})

    async def call(self, connector, tool, arguments, scope: str | None = None):
        """Call a tool. With a scope, a stateful connector (the agent browser) reuses that scope's open session."""
        if blocked(connector, tool):
            raise MCPError(f"{tool} is not available in L.E.O.'s agent browser")
        if not scope or not is_builtin_browser(connector):
            return await self.session(connector, lambda client: client.call_tool(tool, arguments))
        url = await self.check(connector)
        return await self.signed(connector, lambda token: connector_sessions.POOL.call(connector, scope, tool, arguments, token, self.transport,
                                                                                         url=url))
