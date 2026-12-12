"""Signing in to a L.E.O. server, syncing models and keys into the local store, and reporting usage back.

The device token and the key that encrypts synced API keys live in the OS keychain (a mode-0600 file where there is
none). Everything else is in ~/.config/leo-cli: config.json and leo.db, the same Store the server uses, on SQLite.
"""
import asyncio
import json
import os
import platform
import socket
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import and_, or_, select

from backend.config import Config
from backend.schemas import Connection
from backend.store import Store, calls, runs, utc_day
from backend.providers import allowance_scope

SERVICE = "leo-cli"
LOCAL_USER = "local"
SYNC_INTERVAL = 60
# What the browser shows when the sign-in page sends it back to the terminal.
RETURN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>L.E.O.C.O.D.E</title><style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#151515;color:#ececec;
font:16px/1.5 system-ui,sans-serif}}main{{padding:24px;max-width:420px}}h1{{font-size:22px;margin:0 0 8px}}p{{margin:0;color:#a3a3a3}}</style>
</head><body><main><h1>{title}</h1><p>{text}</p></main></body></html>"""


class AccountError(Exception):
    pass


class SignedOut(AccountError):
    def __init__(self, message="This device is not signed in; run leocode login"):
        super().__init__(message)


def default_home():
    if os.getenv("LEO_CLI_HOME"):
        return Path(os.environ["LEO_CLI_HOME"])
    if platform.system() == "Windows" and os.getenv("APPDATA"):
        return Path(os.environ["APPDATA"]) / SERVICE
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / SERVICE


class Secrets:
    """The OS keychain, or a file only the user can read when there is no keychain (LEO_CLI_KEYRING=file forces it)."""

    def __init__(self, home):
        self.file = Path(home) / "secrets.json"
        self.keyring = None
        if os.getenv("LEO_CLI_KEYRING") != "file":
            try:
                import keyring
                from keyring.errors import NoKeyringError
                keyring.get_password(SERVICE, "probe")
                self.keyring = keyring
            except (ImportError, NoKeyringError, RuntimeError):
                self.keyring = None

    @property
    def where(self):
        return "the OS keychain" if self.keyring else f"{self.file} (no keychain found)"

    def _file(self):
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}

    def get(self, name):
        return self.keyring.get_password(SERVICE, name) if self.keyring else self._file().get(name)

    def set(self, name, value):
        if self.keyring:
            self.keyring.set_password(SERVICE, name, value)
            return
        data = {**self._file(), name: value}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump(data, handle)

    def delete(self, name):
        if self.keyring:
            try:
                self.keyring.delete_password(SERVICE, name)
            except Exception:  # Already gone.
                pass
        elif self.file.exists():
            data = self._file()
            data.pop(name, None)
            self.set_all(data)

    def set_all(self, data):
        descriptor = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump(data, handle)


class Account:
    def __init__(self, home=None, transport=None):
        self.home = Path(home or default_home())
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.secrets, self.transport, self._store = Secrets(self.home), transport, None
        # Sent with every connector call, so a stateful connector (the agent browser) keeps one session per process.
        self.connector_scope = uuid.uuid4().hex
        self._usage_lock = asyncio.Lock()
        self._usage_task = None
        self._auto_sync_lock = asyncio.Lock()
        self._next_sync_attempt = 0

    # -- config ---------------------------------------------------------------

    @property
    def config_path(self):
        return self.home / "config.json"

    def config(self):
        try:
            return json.loads(self.config_path.read_text())
        except (OSError, ValueError):
            return {}

    def save(self, **values):
        self.config_path.write_text(json.dumps({**self.config(), **values}, indent=2) + "\n")

    @property
    def server(self):
        return self.config().get("server")

    def client(self, token=None):
        if not self.server:
            raise SignedOut()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return httpx.AsyncClient(base_url=self.server, headers=headers, timeout=30, transport=self.transport)

    # -- local store ----------------------------------------------------------

    def store(self):
        """The local Store; synced API keys are encrypted with a key kept in the keychain."""
        if self._store is None:
            key = self.secrets.get("store-key")
            if not key:
                key = Fernet.generate_key().decode()
                self.secrets.set("store-key", key)
            self._store = Store(Config(data_dir=self.home, database_url=f"sqlite:///{self.home / 'leo.db'}"), encryption_key=key, legacy_local_quotas=True)
            self._store.report_rate_limit = self.report_rate_limit
            self._store.synced_allowance = self.synced_allowance
            if not self._store.get_user_by_username(LOCAL_USER):
                self._store.create_user(LOCAL_USER, "")
        return self._store

    @property
    def user_id(self):
        return self.store().get_user_by_username(LOCAL_USER)["id"]

    # -- sign in ----------------------------------------------------------------

    async def login(self, server, device_name=None, show=print, sleep=asyncio.sleep):
        """Browser sign-in: `show(user_code, url)` sends the user to the server's sign-in page; returns the sync summary.

        The page asks the user to sign in or register (password or OAuth) and to allow this device, then sends the
        browser back to a listener on 127.0.0.1 so the terminal carries on at once. The redirect carries no secret: the
        token is fetched with the device code, which never leaves this process, so polling alone also works (SSH, or
        a browser on another computer)."""
        server = server.strip().rstrip("/")
        try:
            address = urlsplit(server)
            valid = address.scheme in ('http', 'https') and bool(address.hostname) and not (address.username or address.password or address.query or address.fragment)
            address.port  # Validate a typed port before starting a browser or callback listener.
        except ValueError:
            valid = False
        if not valid:
            raise AccountError('Use a server address such as http://localhost:8000 or https://leo.example.com.')
        name = (device_name or f"{socket.gethostname()} ({platform.system()})")[:80]
        returned = asyncio.Event()
        listener = await self._listen(returned)
        try:
            async with httpx.AsyncClient(base_url=server, timeout=30, transport=self.transport) as http:
                try:
                    started = (await http.post("/api/cli/device", json={"device_name": name})).raise_for_status().json()
                except httpx.HTTPStatusError as exc:
                    raise AccountError(f"The server refused to start a sign-in (HTTP {exc.response.status_code})") from exc
                except httpx.HTTPError as exc:
                    raise AccountError(f"Cannot reach {server}: {type(exc).__name__}") from exc
                url = started["verification_url"]
                if listener:
                    url += f"&port={listener.sockets[0].getsockname()[1]}"
                show(started["user_code"], url)
                deadline = time.monotonic() + started["expires_in"]
                while time.monotonic() < deadline:
                    pause, back = asyncio.ensure_future(sleep(started["interval"])), asyncio.ensure_future(returned.wait())
                    await asyncio.wait({pause, back}, return_when=asyncio.FIRST_COMPLETED)
                    pause.cancel(), back.cancel()
                    returned.clear()
                    answer = (await http.post("/api/cli/token", json={"device_code": started["device_code"]})).json()
                    if answer["status"] == "approved":
                        break
                    if answer["status"] in ("denied", "expired"):
                        raise AccountError("The sign-in was denied" if answer["status"] == "denied" else "The sign-in expired; try again")
                else:
                    raise AccountError("The sign-in expired; try again")
        finally:
            if listener:
                listener.close()
        self._close_usage_interval()  # Calls queued for the previous sign-in stay theirs; they never upload under this token.
        self.secrets.set("device-token", answer["token"])
        self.save(server=server, device_name=name, codex_quota=[], codex_quota_at=None, synced_at=None,
                  allowances=None, allowance_scopes={}, allowances_reported_at=0, synced_connection_ids={})
        return await self.sync()

    async def _listen(self, returned):
        """A one-page HTTP listener on 127.0.0.1 for the browser's return; None if it cannot start (then polling only)."""
        async def answer(reader, writer):
            try:
                request = (await asyncio.wait_for(reader.readline(), 5)).decode("latin-1")
                denied = "status=denied" in request
                page = RETURN_PAGE.format(title="Sign-in denied" if denied else "L.E.O.C.O.D.E is signed in",
                                          text="The device did not get access." if denied else "You can close this tab and go back to your terminal.")
                body = page.encode()
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n"
                             + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
                await writer.drain()
                if request.startswith("GET /callback"):
                    returned.set()
            except (OSError, asyncio.TimeoutError):
                pass
            finally:
                writer.close()

        try:
            return await asyncio.start_server(answer, "127.0.0.1", 0)
        except OSError:
            return None

    async def sync(self):
        """Replace the local models, preferences, and skill catalog with the server's."""
        token = self.secrets.get("device-token")
        if not token:
            raise SignedOut()
        if self.config().get("synced_at"):
            await self.report_usage()
        async with self.client(token) as http:
            try:
                response = await http.get("/api/cli/sync")
            except httpx.HTTPError as exc:
                raise AccountError(f"Cannot reach {self.server}: {type(exc).__name__}") from exc
        if response.status_code == 401:
            raise SignedOut("This device was signed out; run leocode login")
        try:
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise AccountError(f"Sync with {self.server} failed (HTTP {response.status_code}).") from exc
        except ValueError as exc:
            raise AccountError(f"{self.server} returned an invalid sync response.") from exc
        store, uid = self.store(), self.user_id
        existing = {row["id"] for row in store.list_connections(uid)}
        previous_ids = self.config().get("synced_connection_ids") or {}
        store.replace_skills(data["skills"])
        known = set(Connection.model_fields)
        ids = {}

        def save_model(remote_id, fields, key):
            local_id = previous_ids.get(remote_id)
            saved = store.save_connection(Connection(**fields, api_key=key).model_dump(),
                                          local_id if local_id in existing else None, user_id=uid)
            ids[remote_id] = saved["id"]
        for item in data["connections"]:
            fields = {k: v for k, v in item.items() if k in known and k not in ("api_key", "key_from")}
            save_model(item["id"], fields, item.get("api_key") or "")
        relayed = data.get("relayed", [])
        for item in relayed:
            # Models on the user's 9Router, which only the server reaches: called through the server's relay, signed
            # with this device's token (the router key stays on the server).
            fields = {k: v for k, v in item.items() if k in known and k not in ("api_key", "key_from", "base_url")}
            fields["base_url"] = f"{self.server}/api/cli/relay/{item['id']}"
            save_model(item["id"], fields, token)
        for local_id in existing - set(ids.values()):
            store.delete_connection(local_id, uid)
        preferences = dict(data["preferences"])
        for role in ("generator_id", "planner_id", "reviewer_id"):
            preferences[role] = ids.get(preferences.get(role))
        store.set_preferences(preferences)
        listed = self.home / "chat-connectors.json"  # For /mcp; an older server sends none.
        if "connectors" in data:
            listed.write_text(json.dumps(data["connectors"], indent=2) + "\n")
        else:
            listed.unlink(missing_ok=True)
        synced_at = time.time()
        self._bind_usage_owner(f"{self.server}|{data['user'].get('id') or 'user:' + data['user']['username']}", synced_at)
        quota = {}
        if "codex_quota" in data:
            quota = {"codex_quota": data["codex_quota"], "codex_quota_at": synced_at}
        elif self.config().get("username") != data["user"]["username"]:
            quota = {"codex_quota": [], "codex_quota_at": None}
        report = data.get("allowances")
        scopes = {ids[cid]: group["scope"] for group in (report or {}).get("groups", [])
                  for cid in group.get("connections", []) if cid in ids}
        self.save(username=data["user"]["username"], device_name=data["device"]["name"], synced_at=synced_at,
                  relayed=len(relayed), allowances=report, synced_connection_ids=ids,
                  allowance_scopes={allowance_scope(c): scopes[c["id"]] for c in store.list_connections(uid)
                                    if c["id"] in scopes}, **quota)
        return {"models": len(data["connections"]) + len(relayed), "relayed": len(relayed), "username": data["user"]["username"]}

    # -- usage ownership ----------------------------------------------------------
    # Every call is stored under the one local user, so who may upload it is decided by when it was made: a sign-in
    # (server origin + the server's account id) owns the calls from the moment it synced until it signed out. Calls
    # made signed out, or before this record existed, belong to no account and stay on this machine.

    def _close_usage_interval(self, at=None):
        intervals = [dict(i) for i in self.config().get("usage_intervals") or []]
        for interval in intervals:
            if interval.get("to") is None:
                interval["to"] = at or time.time()
        self.save(usage_intervals=intervals)

    def _bind_usage_owner(self, owner, at):
        intervals = [dict(i) for i in self.config().get("usage_intervals") or []]
        if intervals and intervals[-1].get("to") is None:
            if intervals[-1]["owner"] == owner:
                return
            intervals[-1]["to"] = at
        intervals.append({"owner": owner, "from": at, "to": None})
        self.save(usage_intervals=intervals)

    def _usage_owner(self):
        """The account whose calls may upload now: (owner key, [(from, to)] it has held this device), or (None, [])."""
        intervals = self.config().get("usage_intervals") or []
        if not intervals or intervals[-1].get("to") is not None:
            return None, []
        owner = intervals[-1]["owner"]
        return owner, [(i["from"], i["to"]) for i in intervals if i["owner"] == owner]

    async def call_connector(self, connector_id, tool, arguments):
        """Run a tool of a L.E.O. Chat connector through the server, which holds its sign-in: {text, is_error}."""
        from backend.mcp_client import MCPError  # Only the agent's MCP tools need it.
        token = self.secrets.get("device-token")
        if not token:
            raise MCPError("this device is not signed in; run leocode login")
        async with self.client(token) as http:
            http.timeout = httpx.Timeout(150, connect=15)
            try:
                body = {"tool": tool, "arguments": arguments or {}, "scope": self.connector_scope}
                response = await http.post(f"/api/cli/connectors/{connector_id}/call", json=body)
            except httpx.HTTPError as exc:
                raise MCPError(f"cannot reach {self.server}: {type(exc).__name__}") from exc
        if not response.is_success:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = None
            raise MCPError(str(detail or f"the L.E.O. server answered HTTP {response.status_code}"))
        return response.json()

    async def device_call(self, method, path, **kwargs):
        """One call to the server as this device; the answer as JSON."""
        token = self.secrets.get("device-token")
        if not token:
            raise SignedOut()
        async with self.client(token) as http:
            try:
                response = await http.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                raise AccountError(f"Cannot reach {self.server}: {type(exc).__name__}") from exc
        try:
            detail = response.json().get("detail") if not response.is_success else None
        except ValueError:
            detail = None
        if response.status_code == 401:
            if detail == "Sign in":  # This device is fine; the server has no such route for devices yet.
                raise AccountError("Your L.E.O. server is older than this leo; update it (with Docker: docker compose up -d --build).")
            raise SignedOut(detail or "This device was signed out; run leocode login")
        if not response.is_success:
            raise AccountError(str(detail or f"The L.E.O. server answered HTTP {response.status_code}"))
        return response.json()

    async def rerank_models(self):
        """Rank the models of signed-in accounts again on the server, and sync: {changed}."""
        result = await self.device_call("POST", "/api/cli/connections/rerank")
        await self.sync()
        return result

    async def model_accounts(self):
        """The subscription sign-ins the server offers: {available, error, providers, accounts}."""
        return await self.device_call("GET", "/api/cli/accounts")

    async def connect_model_provider(self, provider, key):
        """9Router validates and stores this credential; the CLI only keeps its device token."""
        return await self.device_call("POST", "/api/cli/model-providers/connect", json={"provider": provider, "api_key": key}, timeout=120)

    async def provider_models(self, provider):
        from urllib.parse import quote
        return await self.device_call("GET", f"/api/cli/model-providers/{quote(provider, safe='')}/models", timeout=120)

    async def select_provider_models(self, provider, models):
        from urllib.parse import quote
        result = await self.device_call("POST", f"/api/cli/model-providers/{quote(provider, safe='')}/models", json={"models": models}, timeout=120)
        await self.sync()
        return result

    async def start_sign_in(self, provider, accept_risk=False):
        # The first sign-in starts this user's 9Router on the server, which takes a while.
        return await self.device_call("POST", "/api/cli/accounts/signin", json={"provider": provider, "accept_risk": accept_risk}, timeout=120)

    async def sign_in_status(self, session_id):
        return await self.device_call("GET", f"/api/cli/accounts/signin/{session_id}", timeout=60)

    async def cancel_sign_in(self, session_id):
        return await self.device_call("DELETE", f"/api/cli/accounts/signin/{session_id}")

    async def add_connection(self, connection, sync=True):
        """Save a model on the account (as Settings → Models does), then sync it down (adding several: sync once, after)."""
        token = self.secrets.get("device-token")
        if not token:
            raise SignedOut()
        async with self.client(token) as http:
            try:
                response = await http.post("/api/cli/connections", json=connection)
            except httpx.HTTPError as exc:
                raise AccountError(f"Cannot reach {self.server}: {type(exc).__name__}") from exc
        if response.status_code == 401:
            raise SignedOut()
        if not response.is_success:
            detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else None
            raise AccountError(f"The server did not save the model: {detail or response.status_code}")
        if sync:
            await self.sync()
        return response.json()

    async def logout(self):
        token = self.secrets.get("device-token")
        if token and self.server:
            try:
                await self.report_usage()  # Hand over this account's queued usage while its token still works.
            except (AccountError, OSError):
                pass
            try:
                async with self.client(token) as http:
                    await http.post("/api/cli/logout")
            except httpx.HTTPError:
                pass  # Offline: the device can still be revoked in Settings → Account.
        store = self.store()
        for old in store.list_connections(self.user_id):
            store.delete_connection(old["id"], self.user_id)  # Keys leave the laptop with the token.
        self.secrets.delete("device-token")
        self._close_usage_interval()
        (self.home / "chat-connectors.json").unlink(missing_ok=True)
        self.save(synced_at=None, codex_quota=[], codex_quota_at=None, allowances=None, allowance_scopes={}, allowances_reported_at=0, synced_connection_ids={})

    async def sync_if_due(self):
        """Refresh before using synced data, with a cooldown for offline retries."""
        async with self._auto_sync_lock:
            if (time.monotonic() < self._next_sync_attempt
                    or time.time() - (self.config().get("synced_at") or 0) < SYNC_INTERVAL
                    or not self.secrets.get("device-token")):
                return
            try:
                return await self.sync()
            except AccountError:
                self._next_sync_attempt = time.monotonic() + SYNC_INTERVAL
                raise

    # -- usage ------------------------------------------------------------------

    def pending_usage(self, individual=False):
        """Totals per session and model for the signed-in account's calls since its last report (no prompts or output).

        With `individual` (a server that keeps receipts) a call settles on its own: calls made after an interrupted one
        upload without waiting for it, and calls already acknowledged are skipped."""
        settings = self.config()
        owner, held = self._usage_owner()
        self._first_started = None
        if owner is None:
            return [], 0
        cursor = (settings.get("usage_cursors") or {}).get(owner) or {}
        since = cursor.get("at") or 0
        acked = cursor.get("acked") or {}
        server_ids = {local: remote for remote, local in (settings.get("synced_connection_ids") or {}).items()}
        mine = or_(*[and_(calls.c.created_at >= start, calls.c.created_at <= end) if end is not None else calls.c.created_at >= start
                     for start, end in held])
        query = select(calls, runs.c.conversation_id).join(runs, runs.c.id == calls.c.run_id).where(
            runs.c.user_id == self.user_id, calls.c.created_at > since, mine, calls.c.status.in_(("completed", "failed", "interrupted")))
        groups, latest = {}, since
        with self.store().engine.connect() as db:
            pending = select(calls.c.created_at).join(runs, runs.c.id == calls.c.run_id).where(
                runs.c.user_id == self.user_id, calls.c.status == "started", mine).order_by(calls.c.created_at).limit(1)
            if not individual and (first_pending := db.scalar(pending)) is not None:
                query = query.where(calls.c.created_at < first_pending)
            for row in db.execute(query.order_by(calls.c.created_at, calls.c.id)).mappings():
                if individual and row["id"] in acked:
                    continue
                key = row["id"] if individual else (row["conversation_id"], row["model"], row["provider"], utc_day(row["created_at"]))
                entry = groups.setdefault(key, {"session": row["conversation_id"][:64], "model": row["model"][:160], "connection": row["provider"][:120],
                                                "calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0, "estimated": False, "at": row["created_at"]})
                if individual:
                    entry.update(entry_id=row["id"], failed=int(row["status"] != "completed"))
                    if server_id := server_ids.get(row["connection_id"]):
                        entry["connection_id"] = server_id
                entry["calls"] += 1
                entry["input_tokens"] += row["input_tokens"] or 0
                entry["output_tokens"] += row["output_tokens"] or 0
                entry["cost"] += row["cost"] or 0
                entry["estimated"] |= bool(row["estimated"])
                entry["at"] = max(entry["at"], row["created_at"])
                latest = max(latest, row["created_at"])
            self._first_started = db.scalar(pending)
        return list(groups.values()), latest

    def report_rate_limit(self):
        if self._usage_task is None or self._usage_task.done():
            self._usage_task = asyncio.create_task(self._report_after_limit())

    async def _report_after_limit(self):
        try:
            await self.report_usage()
        except (AccountError, OSError):
            pass

    async def report_usage(self):
        """Send what has not been reported yet; it stays queued if the server cannot be reached."""
        async with self._usage_lock:
            return await self._report_usage()

    async def _report_usage(self):
        token = self.secrets.get("device-token")
        if not token:
            return 0
        settings = self.config()
        individual = settings.get("allowances") is not None
        owner, _ = self._usage_owner()
        entries, latest = self.pending_usage(individual=individual)
        first_started = self._first_started
        scopes = settings.get("allowance_scopes") or {}
        observations = []
        if token and scopes:
            for row in self.store().allowance_observations(self.user_id, settings.get("allowances_reported_at") or 0):
                if row["scope"] in scopes:
                    observations.append(dict(row, scope=scopes[row["scope"]]))
        if not token or not (entries or observations):
            return 0
        try:
            async with self.client(token) as http:
                for start in range(0, max(len(entries), len(observations)), 500):
                    data = {"entries": entries[start:start + 500]}
                    if batch := observations[start:start + 500]:
                        data["allowances"] = batch
                    response = await http.post("/api/cli/usage", json=data)
                    if response.status_code == 401:
                        raise SignedOut()
                    response.raise_for_status()
        except httpx.HTTPError:
            return 0
        reported = max((r["as_of"] for r in observations), default=settings.get("allowances_reported_at") or 0)
        cursors = dict(settings.get("usage_cursors") or {})
        if owner is not None and (owner in cursors or entries):
            cursor = dict(cursors.get(owner) or {})
            if individual:
                acked = {**(cursor.get("acked") or {}), **{e["entry_id"]: e["at"] for e in entries}}
                # The cursor moves up to the first call still running; what was acknowledged above it is remembered by id.
                floor = max([cursor.get("at") or 0] + [at for at in acked.values() if first_started is None or at < first_started])
                cursor = {"at": floor, "acked": {k: v for k, v in acked.items() if v > floor}}
            else:
                cursor = {"at": latest, "acked": {}}
            cursors[owner] = cursor
        self.save(usage_cursors=cursors, allowances_reported_at=reported)
        return len(entries)

    def synced_allowance(self, local_scope):
        config = self.config()
        server_scope = (config.get("allowance_scopes") or {}).get(local_scope)
        return next((g for g in (config.get("allowances") or {}).get("groups", []) if g["scope"] == server_scope), None)

    async def read_allowances(self):
        token = self.secrets.get("device-token")
        if not token:
            return None
        try:
            async with self.client(token) as http:
                response = await http.get("/api/allowances", timeout=5)
                if response.status_code == 404:
                    return None
                response.raise_for_status()
                report = response.json()
                self.save(allowances=report)
                return report
        except (httpx.HTTPError, ValueError):
            return None

    async def account_usage(self, window):
        token = self.secrets.get("device-token")
        if not token:
            return None
        try:
            async with self.client(token) as http:
                response = await http.get("/api/usage", params={"range": window}, timeout=5)
                response.raise_for_status()
                data = response.json()
                return data if "daily" in data else None
        except (httpx.HTTPError, ValueError):
            return None
