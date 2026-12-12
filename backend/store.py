import hashlib
import hmac
import json
import os
import re
import time
import tempfile
import threading
import uuid
from urllib.parse import urlsplit
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from itertools import groupby

from cryptography.fernet import Fernet
from sqlalchemy import (JSON, Boolean, Column, Float, Integer, MetaData, String, Table, Text, UniqueConstraint,
                        and_, create_engine, delete, event, func, insert, inspect, or_, select, text, tuple_, update)

from .allowances import STATES, display_row, observation, state
from .providers import allowance_scope, gemini_day
from .config import Config
from .router import STARTER_SKILLS
from .schemas import Preferences


metadata = MetaData()
connections = Table("connections", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True), Column("config", JSON, nullable=False),
    Column("secret", Text), Column("cooldown_until", Float, default=0, nullable=False))
settings = Table("settings", metadata, Column("id", Integer, primary_key=True), Column("config", JSON, nullable=False))
# Limits shared by many models (providers.quota_group), as learned when they were hit: requests allowed, and when it lifts.
quotas = Table("quotas", metadata, Column("name", String(200), primary_key=True), Column("request_limit", Integer), Column("reset_at", Float, nullable=False))
conversations = Table("conversations", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True), Column("title", Text, nullable=False),
    Column("updated_at", Float, nullable=False), Column("active_run", String(36)))
messages = Table("messages", metadata,
    Column("id", String(36), primary_key=True), Column("conversation_id", String(36), index=True, nullable=False),
    Column("role", String(20), nullable=False), Column("content", Text, nullable=False),
    Column("created_at", Float, nullable=False), Column("run_id", String(36)))
runs = Table("runs", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True), Column("request_id", String(100), unique=True, nullable=False),
    Column("conversation_id", String(36), index=True, nullable=False),
    Column("status", String(20), nullable=False), Column("phase", String(40), nullable=False),
    Column("mode", String(20), nullable=False), Column("prompt", Text, nullable=False),
    Column("created_at", Float, nullable=False), Column("updated_at", Float, nullable=False),
    Column("lease_owner", String(36)), Column("lease_until", Float, default=0, nullable=False),
    Column("cancel_requested", Boolean, default=False, nullable=False),
    Column("state", JSON, nullable=False), Column("output", Text, default="", nullable=False),
    Column("error", Text), Column("usage", JSON, nullable=False))
events = Table("events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("run_id", String(36), index=True, nullable=False),
    Column("kind", String(40), nullable=False), Column("data", JSON, nullable=False), Column("created_at", Float, nullable=False))
calls = Table("calls", metadata,
    Column("id", String(36), primary_key=True), Column("run_id", String(36), index=True, nullable=False),
    Column("stage", String(80), nullable=False), Column("provider", String(80), nullable=False),
    Column("connection_id", String(36)),
    Column("model", String(160), nullable=False), Column("status", String(20), nullable=False),
    Column("input_tokens", Integer, nullable=False), Column("output_tokens", Integer, nullable=False),
    Column("reserved_tokens", Integer, nullable=False), Column("reserved_cost", Float, nullable=False),
    Column("cost", Float, nullable=False), Column("estimated", Boolean, nullable=False),
    Column("created_at", Float, nullable=False), Column("elapsed_ms", Integer, default=0))
skills = Table("skills", metadata,
    Column("id", String(40), primary_key=True), Column("config", JSON, nullable=False), Column("position", Integer, nullable=False))
users = Table("users", metadata,
    Column("id", String(36), primary_key=True), Column("username", String(80), unique=True, nullable=False),
    # "" for accounts that only sign in with OAuth: bcrypt rejects it, so password sign-in fails for them.
    Column("password_hash", String(255), nullable=False), Column("created_at", Float, nullable=False),
    # Only ever set from a verified OAuth email, so it can link providers without taking over password accounts.
    Column("email", String(255)), Column("display_name", String(120)), Column("avatar_url", Text))
# OAuth sign-ins (Google, GitHub, OIDC) attached to a user: one row per provider account.
identities = Table("identities", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True, nullable=False),
    Column("provider", String(20), nullable=False), Column("subject", String(255), nullable=False),
    Column("email", String(255)), Column("created_at", Float, nullable=False),
    UniqueConstraint("provider", "subject", name="uq_identities_provider_subject"))
# Each user's remote MCP servers. `config` holds the name, URL, cached tools and per-tool permissions; `secret` the
# encrypted token or OAuth state.
connectors = Table("connectors", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True, nullable=False),
    Column("config", JSON, nullable=False), Column("secret", Text), Column("created_at", Float, nullable=False))
# L.E.O.C.O.D.E sign-in: a pending device login (device code digest → the user code shown in the browser), the signed-in
# devices (token digests, revocable), and the usage totals devices report back (no prompts or code).
cli_logins = Table("cli_logins", metadata,
    Column("id", String(64), primary_key=True), Column("user_code", String(16), unique=True, nullable=False),
    Column("device_name", String(80), nullable=False), Column("status", String(10), nullable=False), Column("user_id", String(36)),
    Column("token", Text), Column("created_at", Float, nullable=False), Column("expires_at", Float, nullable=False))
cli_devices = Table("cli_devices", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True, nullable=False),
    Column("name", String(80), nullable=False), Column("token_hash", String(64), unique=True, nullable=False),
    Column("created_at", Float, nullable=False), Column("last_used_at", Float), Column("revoked_at", Float))
cli_usage = Table("cli_usage", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("user_id", String(36), index=True, nullable=False),
    Column("device_id", String(36), nullable=False), Column("session", String(64), nullable=False), Column("model", String(160), nullable=False),
    Column("connection", String(120), nullable=False), Column("connection_id", String(36)),
    Column("calls", Integer, nullable=False), Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False), Column("cost", Float, nullable=False), Column("estimated", Boolean, nullable=False),
    Column("at", Float, nullable=False))
cli_usage_receipts = Table("cli_usage_receipts", metadata,
    Column("user_id", String(36), primary_key=True), Column("device_id", String(36), primary_key=True),
    Column("entry_id", String(64), primary_key=True), Column("at", Float, nullable=False))
allowances = Table("allowances", metadata,
    Column("user_id", String(36), primary_key=True), Column("scope", String(200), primary_key=True),
    Column("unit", String(16), primary_key=True), Column("window", String(32), primary_key=True),
    Column("source", String(16), primary_key=True), Column("used", Float), Column("limit", Float),
    Column("left", Float), Column("resets_at", Float), Column("as_of", Float, nullable=False),
    Column("device_id", String(36)))
DAILY_SUMS = ("calls", "failed", "input_tokens", "output_tokens", "cost")
usage_daily = Table("usage_daily", metadata,
    Column("user_id", String(36), primary_key=True), Column("day", String(10), primary_key=True),
    Column("model", String(160), primary_key=True), Column("connection", String(120), primary_key=True),
    Column("origin", String(40), primary_key=True), Column("provider", String(120)),
    Column("calls", Integer, nullable=False),
    Column("failed", Integer, nullable=False), Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False), Column("cost", Float, nullable=False),
    Column("estimated", Boolean, nullable=False))
# Requests per Gemini quota day (Pacific time), kept apart from the call rows so deleting a conversation cannot lower the count.
quota_days = Table("quota_days", metadata,
    Column("user_id", String(36), primary_key=True), Column("day", String(10), primary_key=True),
    Column("model", String(160), primary_key=True), Column("connection", String(120), primary_key=True),
    Column("calls", Integer, nullable=False))


CLI_RECEIPT_DAYS = 90  # How long a device may retry an upload of one call.


def utc_day(at):
    return datetime.fromtimestamp(at, timezone.utc).date().isoformat()


def upsert(db, table, row):
    if db.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    return dialect_insert(table).values(**row)


def quota_day(at):
    """The label of the provider's quota day containing `at`: the Pacific calendar date Gemini resets on."""
    return datetime.fromtimestamp(at, ZoneInfo("America/Los_Angeles")).date().isoformat()


def record_daily(db, user_id, origin, entry):
    if not user_id:
        return
    quota = upsert(db, quota_days, dict(user_id=user_id, day=quota_day(entry["at"]), model=entry["model"],
                                        connection=entry.get("connection_id") or entry["connection"], calls=entry.get("calls", 0)))
    db.execute(quota.on_conflict_do_update(index_elements=list(quota_days.primary_key),
                                           set_={"calls": quota_days.c.calls + quota.excluded.calls}))
    row = {key: entry.get(key, 0) for key in DAILY_SUMS}
    row.update(user_id=user_id, origin=origin, day=utc_day(entry["at"]), model=entry["model"],
               connection=entry.get("connection_id") or entry["connection"],
               provider=entry["connection"], estimated=entry["estimated"])
    statement = upsert(db, usage_daily, row)
    db.execute(statement.on_conflict_do_update(
        index_elements=list(usage_daily.primary_key),
        set_={**{key: usage_daily.c[key] + statement.excluded[key] for key in DAILY_SUMS},
              "estimated": or_(usage_daily.c.estimated, statement.excluded.estimated), "provider": statement.excluded.provider}))


def daily_web(db, row):
    complete = row["status"] == "completed"
    record_daily(db, row["user_id"], "web", dict(
        calls=1, failed=int(not complete), model=row["model"], connection=row["provider"], connection_id=row.get("connection_id"),
        at=row["created_at"], input_tokens=row["input_tokens"] if complete else 0,
        output_tokens=row["output_tokens"] if complete else 0, estimated=row["estimated"],
        cost=row["cost"] if complete else row["reserved_cost"]))


# Each user's own 9Router (run by sandboxd); the password is encrypted like API keys.
routers = Table("routers", metadata,
    Column("user_id", String(36), primary_key=True), Column("url", String(255), nullable=False),
    Column("secret", Text, nullable=False), Column("created_at", Float, nullable=False))
# Agent-mode sandbox workspaces, one per conversation (same id). The git token is encrypted like API keys.
workspaces = Table("workspaces", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True),
    Column("config", JSON, nullable=False), Column("secret", Text), Column("created_at", Float, nullable=False))
user_sessions = Table("user_sessions", metadata,
    Column("id", String(36), primary_key=True), Column("user_id", String(36), index=True, nullable=False),
    # SHA-256 hex digest of the session token (see auth.token_digest).
    Column("token_hash", String(255), unique=True, index=True, nullable=False), Column("expires_at", Float, nullable=False),
    Column("created_at", Float, nullable=False))

CLI_DEVICE_IDLE_SECONDS = 90 * 24 * 60 * 60
MODEL_USAGE_TTL = 60

TERMINAL = {"completed", "failed", "cancelled"}


class Conflict(ValueError):
    pass


# A worker renews its lease every half second or so. SQLite waits for a write lock for less than the lease, so a worker
# that is stuck on the lock learns it before its run can be taken over.
LEASE_SECONDS = 30
SQLITE_BUSY_SECONDS = 10


class LostLease(Exception):
    pass


class Store:
    def __init__(self, config: Config, encryption_key: str | None = None, *, legacy_local_quotas=False):
        self.config = config
        self.legacy_local_quotas = legacy_local_quotas
        args = {"check_same_thread": False, "timeout": SQLITE_BUSY_SECONDS} if config.database_url.startswith("sqlite") else {}
        self.engine = create_engine(config.database_url, connect_args=args, pool_pre_ping=True)
        # Every write goes through `self.writing`. On SQLite its transactions start with BEGIN IMMEDIATE, which takes the
        # write lock up front and waits for it (busy_timeout). A deferred BEGIN that reads first and writes later has to
        # upgrade its lock, and when two connections both try, SQLite fails one at once with "database is locked"
        # instead of waiting. Reads (self.engine.connect()) keep a deferred BEGIN, so they never block each other.
        self.writing = self.engine.execution_options(leo_write=True)
        if args:
            @event.listens_for(self.engine, "connect")
            def configure_sqlite(conn, _):
                conn.isolation_level = None  # The driver must not issue its own BEGIN; the "begin" listener does.
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_SECONDS * 1000}")

            @event.listens_for(self.engine, "begin")
            def begin_sqlite(conn):
                conn.exec_driver_sql("BEGIN IMMEDIATE" if conn.get_execution_options().get("leo_write") else "BEGIN")
        self.migrate()
        self._usage_lock = threading.Lock()
        self._usage_expires = 0
        self._usage_cache = {}
        key = encryption_key or os.getenv("LEO_ENCRYPTION_KEY")  # L.E.O.C.O.D.E passes the key from the OS keychain.
        if not key:
            path = config.data_dir / "secret.key"
            if not path.exists():
                # Publish a complete key atomically, even when API and worker start together.
                with tempfile.NamedTemporaryFile(dir=config.data_dir, delete=False, mode="wb") as handle:
                    temporary = handle.name
                    handle.write(Fernet.generate_key())
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    pass
                finally:
                    os.unlink(temporary)
            key = path.read_text().strip()
        self.cipher = Fernet(key.encode())
        self._scope_key = hashlib.sha256(key.encode()).digest()

    def migrate(self):
        """Apply pending revisions atomically before this process starts serving or claiming runs."""
        with self.writing.begin() as db:
            if db.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(1279610625)"))
            db.execute(text("CREATE TABLE IF NOT EXISTS leo_schema_version (version INTEGER PRIMARY KEY)"))
            version = db.execute(text("SELECT version FROM leo_schema_version")).scalar() or 0
            revisions = (
                self._baseline_schema, self._remove_run_secrets, self._retention_indexes, self._allowance_schema,
                self._usage_receipt_schema, self._usage_connection_schema, self._quota_day_schema,
            )
            if version > len(revisions):
                raise RuntimeError(f"Database schema version {version} requires a newer version of L.E.O.")
            for number, apply in enumerate(revisions[version:], start=version + 1):
                apply(db)
                db.execute(text("DELETE FROM leo_schema_version"))
                db.execute(text("INSERT INTO leo_schema_version(version) VALUES (:version)"), {"version": number})

    @staticmethod
    def _quota_day_schema(db):
        quota_days.create(db, checkfirst=True)

    @staticmethod
    def _allowance_schema(db):
        allowances.create(db, checkfirst=True)
        usage_daily.create(db, checkfirst=True)
        Store._usage_connection_schema(db)
        Store._quota_day_schema(db)
        for row in db.execute(select(calls, runs.c.user_id).join(runs, calls.c.run_id == runs.c.id)
                              .where(calls.c.status != "started")).mappings():
            daily_web(db, row)
        for row in db.execute(select(cli_usage)).mappings():
            record_daily(db, row["user_id"], f"cli:{row['device_id']}", row)

    @staticmethod
    def _usage_receipt_schema(db):
        cli_usage_receipts.create(db, checkfirst=True)

    @staticmethod
    def _usage_connection_schema(db):
        inspector = inspect(db)
        for table, column, size in (("calls", "connection_id", 36), ("cli_usage", "connection_id", 36),
                                    ("usage_daily", "provider", 120)):
            if column not in {field["name"] for field in inspector.get_columns(table)}:
                db.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR({size})"))

    @staticmethod
    def _baseline_schema(db):
        existing = inspect(db)
        seed_skills = not existing.has_table("skills")
        metadata.create_all(db)
        additions = {
            "connections": {"user_id": "VARCHAR(36)"},
            "conversations": {"user_id": "VARCHAR(36)"},
            "runs": {"user_id": "VARCHAR(36)"},
            "users": {"email": "VARCHAR(255)", "display_name": "VARCHAR(120)", "avatar_url": "TEXT"},
        }
        for table, columns in additions.items():
            known = {column["name"] for column in existing.get_columns(table)}
            for name, kind in columns.items():
                if name not in known:
                    db.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}"))
        for table in ("connections", "conversations", "runs", "user_sessions"):
            db.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)"))
        db.execute(delete(user_sessions).where(func.length(user_sessions.c.token_hash) != 64))
        for statement in (
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_token_hash ON user_sessions (token_hash)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)",
            "CREATE INDEX IF NOT EXISTS ix_calls_status_model ON calls (status, model)",
            "CREATE INDEX IF NOT EXISTS ix_runs_claim ON runs (status, lease_until, created_at)",
        ):
            db.execute(text(statement))
        if not db.execute(select(settings.c.id).limit(1)).first():
            db.execute(insert(settings).values(id=1, config=Preferences().model_dump()))
        if seed_skills:
            for position, skill in enumerate(STARTER_SKILLS):
                db.execute(insert(skills).values(id=skill["id"], position=position,
                                                config={k: v for k, v in skill.items() if k != "id"} | {"enabled": True}))

    @staticmethod
    def _remove_run_secrets(db):
        cursor = ""
        while batch := db.execute(select(runs.c.id, runs.c.state).where(runs.c.id > cursor)
                                  .order_by(runs.c.id).limit(200)).all():
            for run_id, state in batch:
                providers = state.get("providers") or []
                if any("secret" in provider for provider in providers):
                    state["providers"] = [{k: v for k, v in provider.items() if k != "secret"} for provider in providers]
                    db.execute(update(runs).where(runs.c.id == run_id).values(state=state))
            cursor = batch[-1].id

    @staticmethod
    def _retention_indexes(db):
        for statement in (
            "CREATE INDEX IF NOT EXISTS ix_runs_retention ON runs (status, updated_at)",
            "CREATE INDEX IF NOT EXISTS ix_events_retention ON events (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_calls_retention ON calls (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_cli_usage_retention ON cli_usage (at)",
            "CREATE INDEX IF NOT EXISTS ix_cli_receipts_retention ON cli_usage_receipts (at)",
        ):
            db.execute(text(statement))

    def prune_history(self, now=None, batch_size=1000):
        """Remove one bounded batch per policy. Active runs and conversation messages are preserved."""
        now = time.time() if now is None else now
        config = self.config
        terminal = select(runs.c.id).where(runs.c.status.in_(TERMINAL))
        with self.writing.begin() as db:
            if config.event_retention_days:
                old_events = select(events.c.id).where(events.c.created_at < now - config.event_retention_days * 86400,
                                                       events.c.run_id.in_(terminal)).order_by(events.c.created_at)
                db.execute(delete(events).where(events.c.id.in_(old_events.limit(batch_size))))
            if config.usage_retention_days:
                cutoff = now - config.usage_retention_days * 86400
                old_calls = select(calls.c.id).where(calls.c.created_at < cutoff, calls.c.run_id.in_(terminal)).order_by(calls.c.created_at)
                old_usage = select(cli_usage.c.id).where(cli_usage.c.at < cutoff).order_by(cli_usage.c.at)
                db.execute(delete(calls).where(calls.c.id.in_(old_calls.limit(batch_size))))
                db.execute(delete(cli_usage).where(cli_usage.c.id.in_(old_usage.limit(batch_size))))
                db.execute(delete(usage_daily).where(usage_daily.c.day < utc_day(cutoff)))
                db.execute(delete(quota_days).where(quota_days.c.day < quota_day(now - 3 * 86400)))
            if config.run_retention_days:
                old_runs = terminal.where(runs.c.updated_at < now - config.run_retention_days * 86400)
                ids = db.execute(old_runs.order_by(runs.c.updated_at).limit(min(batch_size, 500))).scalars().all()
                if ids:
                    db.execute(delete(events).where(events.c.run_id.in_(ids)))
                    db.execute(delete(calls).where(calls.c.run_id.in_(ids)))
                    db.execute(delete(runs).where(runs.c.id.in_(ids)))
            # A receipt only has to outlive the time a device may still retry its upload; entries older than that are
            # refused on arrival (add_cli_usage), so a late replay cannot count again once its receipt is gone.
            keys = (cli_usage_receipts.c.user_id, cli_usage_receipts.c.device_id, cli_usage_receipts.c.entry_id)
            old_receipts = select(*keys).where(cli_usage_receipts.c.at < self.receipt_cutoff(now)).limit(batch_size)
            db.execute(delete(cli_usage_receipts).where(tuple_(*keys).in_(old_receipts)))
            db.execute(delete(cli_logins).where(cli_logins.c.expires_at < now))

    # -- preferences ------------------------------------------------------

    def preferences(self, effective: bool = True):
        with self.engine.connect() as db:
            stored = db.execute(select(settings.c.config).where(settings.c.id == 1)).scalar_one()
        # Settings saved by an older version lack newer fields; their defaults apply until the owner saves.
        value = {**Preferences().model_dump(), **stored}
        # An empty search address means the built-in one; the stored value stays empty so clearing returns to it.
        if effective and not value.get("search_url"):
            value["search_url"] = self.config.default_search_url
        return value

    def set_preferences(self, value):
        with self.writing.begin() as db:
            known = set(db.execute(select(connections.c.id)).scalars())
            for name in ("generator_id", "planner_id", "reviewer_id"):
                if value.get(name) and value[name] not in known:
                    raise ValueError(f"Unknown connection for {name}")
            db.execute(update(settings).where(settings.c.id == 1).values(config=value))
        return value

    # -- users ------------------------------------------------------------

    def create_user(self, username: str, password_hash: str, email=None, display_name=None, avatar_url=None) -> dict:
        user_id = str(uuid.uuid4())
        with self.writing.begin() as db:
            db.execute(insert(users).values(id=user_id, username=username, password_hash=password_hash, created_at=time.time(),
                                            email=email, display_name=display_name, avatar_url=avatar_url))
        return self.get_user(user_id)

    def free_username(self, wanted: str) -> str:
        """`wanted` reduced to safe characters, with a number added if another account has it."""
        base = "-".join(re.findall(r"[a-z0-9_.]+", wanted.lower()))[:70].strip("-.") or "user"
        base = base if len(base) >= 3 else f"{base}-user"
        with self.engine.connect() as db:
            taken = set(db.execute(select(users.c.username).where(users.c.username.like(f"{base}%"))).scalars())
        return next(name for n in range(len(taken) + 2) if (name := f"{base}-{n}" if n else base) not in taken)

    def get_user_by_email(self, email: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(users).where(users.c.email == email.lower())).mappings().first()
        return dict(row) if row else None

    def update_user(self, user_id: str, **values) -> None:
        with self.writing.begin() as db:
            db.execute(update(users).where(users.c.id == user_id).values(**values))

    # -- OAuth identities -------------------------------------------------

    def find_identity(self, provider: str, subject: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(identities).where(identities.c.provider == provider, identities.c.subject == subject)).mappings().first()
        return dict(row) if row else None

    def link_identity(self, user_id: str, provider: str, subject: str, email: str | None) -> None:
        with self.writing.begin() as db:
            db.execute(insert(identities).values(id=str(uuid.uuid4()), user_id=user_id, provider=provider, subject=subject,
                                                 email=email, created_at=time.time()))

    def list_identities(self, user_id: str) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(identities).where(identities.c.user_id == user_id).order_by(identities.c.created_at)).mappings().all()
        return [dict(r) for r in rows]

    def unlink_identity(self, user_id: str, provider: str) -> int:
        with self.writing.begin() as db:
            return db.execute(delete(identities).where(identities.c.user_id == user_id, identities.c.provider == provider)).rowcount

    # -- connectors (remote MCP servers) ------------------------------------

    def list_connectors(self, user_id: str) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(connectors).where(connectors.c.user_id == user_id).order_by(connectors.c.created_at)).mappings().all()
        return [self._connector(r) for r in rows]

    def get_connector(self, connector_id: str, user_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(connectors).where(connectors.c.id == connector_id, connectors.c.user_id == user_id)).mappings().first()
        return self._connector(row) if row else None

    def _connector(self, row):
        secret = json.loads(self.cipher.decrypt(row["secret"].encode()).decode()) if row["secret"] else {}
        return {"id": row["id"], "user_id": row["user_id"], "created_at": row["created_at"], **row["config"], "secret": secret}

    def create_connector(self, user_id: str, config: dict, secret: dict | None = None) -> dict:
        connector_id = str(uuid.uuid4())
        with self.writing.begin() as db:
            db.execute(insert(connectors).values(id=connector_id, user_id=user_id, config=config, created_at=time.time(),
                                                 secret=self.cipher.encrypt(json.dumps(secret).encode()).decode() if secret else None))
        return self.get_connector(connector_id, user_id)

    def update_connector(self, connector_id: str, user_id: str, config: dict | None = None, secret: dict | None = None) -> dict:
        """Merge `config` into the stored settings; `secret` replaces the stored secret ({} clears it)."""
        with self.writing.begin() as db:
            row = db.execute(select(connectors).where(connectors.c.id == connector_id, connectors.c.user_id == user_id)).mappings().first()
            if not row:
                raise KeyError(connector_id)
            values = {}
            if config is not None:
                values["config"] = {**row["config"], **config}
            if secret is not None:
                values["secret"] = self.cipher.encrypt(json.dumps(secret).encode()).decode() if secret else None
            if values:
                db.execute(update(connectors).where(connectors.c.id == connector_id).values(**values))
        return self.get_connector(connector_id, user_id)

    def delete_connector(self, connector_id: str, user_id: str) -> None:
        with self.writing.begin() as db:
            if not db.execute(delete(connectors).where(connectors.c.id == connector_id, connectors.c.user_id == user_id)).rowcount:
                raise KeyError(connector_id)

    # -- L.E.O.C.O.D.E devices ------------------------------------------------

    def create_cli_login(self, device_hash: str, user_code: str, device_name: str, expires_at: float) -> None:
        with self.writing.begin() as db:
            db.execute(delete(cli_logins).where(cli_logins.c.expires_at < time.time() - 3600))
            db.execute(insert(cli_logins).values(id=device_hash, user_code=user_code, device_name=device_name, status="pending",
                                                 created_at=time.time(), expires_at=expires_at))

    def cli_login(self, user_code: str | None = None, device_hash: str | None = None) -> dict | None:
        where = cli_logins.c.user_code == user_code if user_code else cli_logins.c.id == device_hash
        with self.engine.connect() as db:
            row = db.execute(select(cli_logins).where(where)).mappings().first()
        return dict(row) if row else None

    def answer_cli_login(self, user_code: str, user_id: str, approved: bool, token: str | None = None) -> dict | None:
        """Allow (registering the device under `token`) or deny a pending login; None if it is gone, expired, or answered."""
        with self.writing.begin() as db:
            row = db.execute(select(cli_logins).where(cli_logins.c.user_code == user_code)).mappings().first()
            if not row or row["status"] != "pending" or row["expires_at"] < time.time():
                return None
            values = {"status": "approved" if approved else "denied", "user_id": user_id}
            if approved:
                device_id = str(uuid.uuid4())
                db.execute(insert(cli_devices).values(id=device_id, user_id=user_id, name=row["device_name"], created_at=time.time(),
                                                      token_hash=hashlib.sha256(token.encode()).hexdigest()))
                values["token"] = self.cipher.encrypt(token.encode()).decode()  # Handed to the device once, then deleted.
            db.execute(update(cli_logins).where(cli_logins.c.id == row["id"]).values(**values))
        return {**dict(row), **values}

    def take_cli_token(self, device_hash: str) -> str | None:
        """The approved login's token, exactly once."""
        with self.writing.begin() as db:
            row = db.execute(select(cli_logins).where(cli_logins.c.id == device_hash, cli_logins.c.status == "approved")).mappings().first()
            if not row or not row["token"]:
                return None
            db.execute(delete(cli_logins).where(cli_logins.c.id == device_hash))
        return self.cipher.decrypt(row["token"].encode()).decode()

    @staticmethod
    def _active_cli_devices(now):
        return and_(cli_devices.c.revoked_at.is_(None),
                    func.coalesce(cli_devices.c.last_used_at, cli_devices.c.created_at) > now - CLI_DEVICE_IDLE_SECONDS)

    def cli_device(self, token: str) -> dict | None:
        """Look up the device and renew its inactivity window in one write."""
        if not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self.writing.begin() as db:
            query = update(cli_devices).where(cli_devices.c.token_hash == digest, self._active_cli_devices(now))
            row = db.execute(query.values(last_used_at=now).returning(cli_devices)).mappings().first()
            return dict(row) if row else None

    def list_cli_devices(self, user_id: str) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(cli_devices).where(cli_devices.c.user_id == user_id, self._active_cli_devices(time.time()))
                              .order_by(cli_devices.c.created_at)).mappings().all()
        return [{key: r[key] for key in ("id", "name", "created_at", "last_used_at")} for r in rows]

    def revoke_cli_device(self, device_id: str, user_id: str) -> None:
        with self.writing.begin() as db:
            if not db.execute(update(cli_devices).where(cli_devices.c.id == device_id, cli_devices.c.user_id == user_id,
                                                        cli_devices.c.revoked_at.is_(None)).values(revoked_at=time.time())).rowcount:
                raise KeyError(device_id)

    def save_allowances(self, user_id, scope, observations, device_id=None):
        if not user_id or not observations:
            return
        with self.writing.begin() as db:
            self._save_allowances(db, user_id, scope, observations, device_id)

    @staticmethod
    def _save_allowances(db, user_id, scope, observations, device_id=None):
        for row in observations:
            insert_row = upsert(db, allowances, dict(row, user_id=user_id, scope=scope, device_id=device_id))
            db.execute(insert_row.on_conflict_do_update(
                index_elements=list(allowances.primary_key),
                set_={key: insert_row.excluded[key] for key in ("used", "limit", "left", "resets_at", "as_of", "device_id")},
                where=allowances.c.as_of < insert_row.excluded.as_of))

    def allowance_observations(self, user_id, since):
        with self.engine.connect() as db:
            query = select(allowances).where(allowances.c.user_id == user_id, allowances.c.as_of > since)
            return [{k: v for k, v in row.items() if k not in ("user_id", "device_id")}
                    for row in db.execute(query.order_by(allowances.c.as_of)).mappings()]

    def allowance_report(self, user_id):
        now = time.time()
        groups = {}
        for model in self.list_connections(user_id):
            scope = allowance_scope(model)
            group = groups.setdefault(scope, dict(scope=scope, label=model["name"], models=[], connections=[],
                                                   state="unlimited", allowances=[], names=set(), gemini=False))
            group["models"].append(model["model"])
            group["connections"].append(model["id"])
            group["names"].add(model["name"])
            group["gemini"] |= urlsplit(model["base_url"]).hostname == "generativelanguage.googleapis.com"
            if not model["local"]:
                group["state"] = "unknown"
        with self.engine.connect() as db:
            query = select(allowances).where(allowances.c.user_id == user_id).order_by(
                allowances.c.scope, allowances.c.unit, allowances.c.window)
            for (scope, _, _), rows in groupby(db.execute(query).mappings(), lambda r: (r["scope"], r["unit"], r["window"])):
                group = groups.get(scope)
                if not group or group["state"] == "unlimited":
                    continue
                def count(since):
                    if group["gemini"] and since == gemini_day(now)[0]:
                        # Counted when each call is made, so deleted conversations still count; rows from before that was kept add to it.
                        kept = db.scalar(select(func.coalesce(func.sum(quota_days.c.calls), 0)).where(
                            quota_days.c.user_id == user_id, quota_days.c.day == quota_day(since), quota_days.c.model.in_(group["models"]),
                            quota_days.c.connection.in_([*group["connections"], *group["names"]])))
                        return max(kept, count_rows(since))
                    return count_rows(since)

                def count_rows(since):
                    if since == now - now % 86400:
                        return db.scalar(select(func.coalesce(func.sum(usage_daily.c.calls), 0)).where(
                            usage_daily.c.user_id == user_id, usage_daily.c.day == utc_day(since),
                            usage_daily.c.model.in_(group["models"]),
                            usage_daily.c.connection.in_([*group["connections"], *group["names"]])))
                    web = db.scalar(select(func.count()).select_from(calls.join(runs, calls.c.run_id == runs.c.id)).where(
                        runs.c.user_id == user_id, calls.c.model.in_(group["models"]), calls.c.created_at >= since,
                        or_(calls.c.connection_id.in_(group["connections"]),
                            and_(calls.c.connection_id.is_(None), calls.c.provider.in_(group["names"])))))
                    cli = db.scalar(select(func.coalesce(func.sum(cli_usage.c.calls), 0)).where(
                        cli_usage.c.user_id == user_id, cli_usage.c.model.in_(group["models"]), cli_usage.c.at >= since,
                        or_(cli_usage.c.connection_id.in_(group["connections"]),
                            and_(cli_usage.c.connection_id.is_(None), cli_usage.c.connection.in_(group["names"])))))
                    return web + cli
                window = gemini_day(now) if group["gemini"] else None
                row = display_row(list(rows), now, count, day_window=window)
                if row:
                    public = {k: v for k, v in row.items() if k not in ("user_id", "scope", "device_id")}
                    group["allowances"].append(dict(public, state=state(row)))
                    group["state"] = min(group["state"], state(row), key=STATES.index)
        for group in groups.values():
            group.pop("names")
            group.pop("gemini")
        return {"as_of": now, "groups": sorted(groups.values(), key=lambda g: STATES.index(g["state"]))}

    def account_usage(self, user_id, range):
        query = select(usage_daily).where(usage_daily.c.user_id == user_id)
        if range != "all":
            days = {"today": 1, "7d": 7, "30d": 30}[range]
            query = query.where(usage_daily.c.day >= utc_day(time.time() - (days - 1) * 86400))
        with self.engine.connect() as db:
            rows = db.execute(query.order_by(usage_daily.c.day, usage_daily.c.model)).mappings().all()

        def tally(total, row):
            for key in DAILY_SUMS:
                total[key] = total.get(key, 0) + row[key]
            total["estimated"] = total.get("estimated", False) or row["estimated"]

        models, daily = {}, {}
        totals = dict.fromkeys(DAILY_SUMS, 0)
        for row in rows:
            origin = "web" if row["origin"] == "web" else "cli"
            model = models.setdefault(row["model"], {"model": row["model"], "provider": row["provider"] or row["connection"], "by_origin": {}})
            day = daily.setdefault((row["day"], row["model"]), {"day": row["day"], "model": row["model"]})
            for total in (totals, model, day, model["by_origin"].setdefault(origin, {})):
                tally(total, row)
        return {"models": sorted(models.values(), key=lambda m: -m["calls"]), "daily": list(daily.values()), "totals": totals}

    def receipt_cutoff(self, now=None):
        """Entries with an ID older than this are not accepted, and their receipts are pruned."""
        days = min(CLI_RECEIPT_DAYS, self.config.usage_retention_days or CLI_RECEIPT_DAYS)
        return (time.time() if now is None else now) - days * 86400

    def add_cli_usage(self, user_id: str, device_id: str, entries: list[dict]) -> None:
        cutoff = self.receipt_cutoff()
        with self.writing.begin() as db:
            for entry in entries:
                if entry.get("entry_id") and entry["at"] < cutoff:
                    continue  # Past the retry horizon: its receipt may be gone, so it could not be told from a replay.
                fields = {k: v for k, v in entry.items() if k not in ("entry_id", "failed")}
                if entry.get("entry_id"):
                    receipt = upsert(db, cli_usage_receipts, dict(user_id=user_id, device_id=device_id,
                                     entry_id=entry["entry_id"], at=entry["at"]))
                    if not db.execute(receipt.on_conflict_do_nothing()).rowcount:
                        continue
                db.execute(insert(cli_usage).values(user_id=user_id, device_id=device_id, **fields))
                record_daily(db, user_id, f"cli:{device_id}", entry)

    def cli_usage_report(self, user_id: str, since=None) -> dict:
        """L.E.O.C.O.D.E's reported usage: totals and per model."""
        query = select(cli_usage.c.model, func.sum(cli_usage.c.calls), func.sum(cli_usage.c.input_tokens), func.sum(cli_usage.c.output_tokens),
                       func.sum(cli_usage.c.cost), func.max(cli_usage.c.estimated.cast(Integer))).where(cli_usage.c.user_id == user_id).group_by(cli_usage.c.model)
        if since is not None:
            query = query.where(cli_usage.c.at >= since)
        with self.engine.connect() as db:
            models = [{"model": m, "calls": int(c or 0), "input_tokens": int(i or 0), "output_tokens": int(o or 0), "cost": float(cost or 0),
                       "estimated": bool(e)} for m, c, i, o, cost, e in db.execute(query)]
        totals = {key: sum(m[key] for m in models) for key in ("calls", "input_tokens", "output_tokens", "cost")}
        return {"totals": totals, "models": sorted(models, key=lambda m: -m["calls"])}

    # -- per-user 9Router -------------------------------------------------

    def router_users(self):
        with self.engine.connect() as db:
            return list(db.execute(select(routers.c.user_id)).scalars())

    def get_router(self, user_id: str) -> dict | None:
        """{url, password} of the user's own 9Router, or None before their first model-account sign-in."""
        with self.engine.connect() as db:
            row = db.execute(select(routers).where(routers.c.user_id == user_id)).mappings().first()
        return {"url": row["url"], "password": self.cipher.decrypt(row["secret"].encode()).decode()} if row else None

    def save_router(self, user_id: str, url: str, password: str) -> None:
        with self.writing.begin() as db:
            db.execute(insert(routers).values(user_id=user_id, url=url, secret=self.cipher.encrypt(password.encode()).decode(),
                                              created_at=time.time()))

    def set_router_url(self, user_id: str, url: str) -> None:
        with self.writing.begin() as db:
            db.execute(update(routers).where(routers.c.user_id == user_id).values(url=url))

    def connection_owners(self, base: str) -> set[str]:
        """Users with a connection at `base…`."""
        with self.engine.connect() as db:
            rows = db.execute(select(connections.c.user_id, connections.c.config)).all()
        return {uid for uid, config in rows if uid and (config.get("base_url", "") == base or config.get("base_url", "").startswith(base + "/"))}

    def move_connections(self, user_id: str, old_base: str, new_base: str) -> int:
        """Point a user's connections at `old_base…` to `new_base…` instead, keeping their keys; how many moved."""
        moved = 0
        with self.writing.begin() as db:
            for row in db.execute(select(connections).where(connections.c.user_id == user_id)).mappings().all():
                base = row["config"].get("base_url", "")
                if base == old_base or base.startswith(old_base + "/"):
                    config = {**row["config"], "base_url": new_base + base[len(old_base):]}
                    db.execute(update(connections).where(connections.c.id == row["id"]).values(config=config, cooldown_until=0))
                    moved += 1
        return moved

    def get_user(self, user_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(users).where(users.c.id == user_id)).mappings().first()
        return dict(row) if row else None

    def get_user_by_username(self, username: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(users).where(users.c.username == username)).mappings().first()
        return dict(row) if row else None

    def has_users(self) -> bool:
        with self.engine.connect() as db:
            return db.execute(select(users.c.id).limit(1)).first() is not None

    def admin_user_id(self) -> str | None:
        """The first account created owns the workspace-wide settings and skills."""
        with self.engine.connect() as db:
            return db.execute(select(users.c.id).order_by(users.c.created_at, users.c.id).limit(1)).scalar()

    def adopt_orphans(self, user_id: str) -> None:
        """Give rows saved before accounts existed (user_id NULL) to the workspace's first user."""
        with self.writing.begin() as db:
            for table in (connections, conversations, runs):
                db.execute(update(table).where(table.c.user_id.is_(None)).values(user_id=user_id))

    # -- sessions ---------------------------------------------------------

    def change_password(self, user_id, old_hash, new_hash, session_digest, sign_out_devices):
        with self.writing.begin() as db:
            changed = db.execute(update(users).where(users.c.id == user_id, users.c.password_hash == old_hash)
                                 .values(password_hash=new_hash))
            if not changed.rowcount:
                return False
            db.execute(delete(user_sessions).where(user_sessions.c.user_id == user_id,
                                                   user_sessions.c.token_hash != session_digest))
            if sign_out_devices:
                db.execute(update(cli_devices).where(cli_devices.c.user_id == user_id, cli_devices.c.revoked_at.is_(None))
                           .values(revoked_at=time.time()))
                db.execute(delete(cli_logins).where(cli_logins.c.user_id == user_id))
            return True

    def create_session(self, user_id: str, token_hash: str, expires_at: float, *, expected_password_hash=None) -> str | None:
        session_id = str(uuid.uuid4())
        with self.writing.begin() as db:
            if expected_password_hash is not None:
                current = db.scalar(select(users.c.password_hash).where(users.c.id == user_id).with_for_update())
                if current != expected_password_hash:
                    return None
            db.execute(insert(user_sessions).values(id=session_id, user_id=user_id, token_hash=token_hash,
                                                    expires_at=expires_at, created_at=time.time()))
        return session_id

    def get_session_by_digest(self, token_hash: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(user_sessions).where(user_sessions.c.token_hash == token_hash,
                                                         user_sessions.c.expires_at > time.time())).mappings().first()
        return dict(row) if row else None

    def delete_session_by_digest(self, token_hash: str) -> None:
        with self.writing.begin() as db:
            db.execute(delete(user_sessions).where(user_sessions.c.token_hash == token_hash))

    def purge_expired_sessions(self) -> None:
        with self.writing.begin() as db:
            db.execute(delete(user_sessions).where(user_sessions.c.expires_at <= time.time()))

    def replace_skills(self, items):
        """Use exactly this skill catalog (L.E.O.C.O.D.E takes the server's)."""
        with self.writing.begin() as db:
            db.execute(delete(skills))
            for position, skill in enumerate(items):
                db.execute(insert(skills).values(id=skill["id"], position=position, config={k: v for k, v in skill.items() if k != "id"}))

    def list_skills(self):
        with self.engine.connect() as db:
            rows = db.execute(select(skills).order_by(skills.c.position, skills.c.id)).mappings().all()
        return [{"id": r["id"], **r["config"]} for r in rows]

    def save_skill(self, value, skill_id=None):
        with self.writing.begin() as db:
            if skill_id:
                if not db.execute(update(skills).where(skills.c.id == skill_id).values(config=value)).rowcount:
                    raise KeyError(skill_id)
            else:
                base = "-".join(re.findall(r"[a-z0-9]+", value["name"].lower()))[:30] or "skill"
                taken = set(db.execute(select(skills.c.id)).scalars())
                skill_id = next(f"{base}-{n}" if n else base for n in range(1000) if (f"{base}-{n}" if n else base) not in taken)
                position = (db.execute(select(skills.c.position).order_by(skills.c.position.desc())).scalar() or 0) + 1
                db.execute(insert(skills).values(id=skill_id, config=value, position=position))
        return next(s for s in self.list_skills() if s["id"] == skill_id)

    def delete_skill(self, skill_id):
        with self.writing.begin() as db:
            db.execute(delete(skills).where(skills.c.id == skill_id))
            for row in db.execute(select(connections.c.id, connections.c.config)).mappings().all():
                if skill_id in row["config"].get("skills", []):
                    config = {**row["config"], "skills": [s for s in row["config"]["skills"] if s != skill_id]}
                    db.execute(update(connections).where(connections.c.id == row["id"]).values(config=config))

    def list_connections(self, user_id: str | None = None, private=False):
        query = select(connections)
        if user_id:
            query = query.where(connections.c.user_id == user_id)
        with self.engine.connect() as db:
            rows = db.execute(query).mappings().all()
        return [self.connection_fields(row, private) for row in rows]

    def connection_fields(self, row, private):
        fields = {"skills": [], "tier": "standard", "reasoning": False, "tools": None, **row["config"],
                  "id": row["id"], "has_key": bool(row["secret"]), "cooldown_until": row["cooldown_until"]}
        if row["secret"] and urlsplit(fields["base_url"]).hostname == "openrouter.ai":
            key = self.decrypt(row)
            key_id = hmac.new(self._scope_key, key.encode(), hashlib.sha256).hexdigest()[:24]
            group = "free" if fields["model"].endswith(":free") else "key"
            fields["allowance_scope"] = f"openrouter.ai:{group}:{key_id}"
        if private:
            fields["secret"] = row["secret"]
        return fields

    def model_usage(self):
        """Cache completed-call averages per process to keep history scans off the request path."""
        with self._usage_lock:
            if time.monotonic() >= self._usage_expires:
                query = select(calls.c.model, func.count(), func.avg(calls.c.input_tokens),
                               func.avg(calls.c.output_tokens)).where(calls.c.status == "completed").group_by(calls.c.model)
                with self.engine.connect() as db:
                    self._usage_cache = {
                        model: {"calls": n, "avg_input_tokens": round(a or 0), "avg_output_tokens": round(b or 0)}
                        for model, n, a, b in db.execute(query)
                    }
                self._usage_expires = time.monotonic() + MODEL_USAGE_TTL
            return self._usage_cache

    def with_usage(self, connections_list):
        usage = self.model_usage()
        return [{**c, "calls": 0, "avg_input_tokens": None, "avg_output_tokens": None, **usage.get(c["model"], {})} for c in connections_list]

    def get_connection(self, connection_id: str, user_id: str | None = None, private=False):
        query = select(connections).where(connections.c.id == connection_id)
        if user_id:
            query = query.where(connections.c.user_id == user_id)
        with self.engine.connect() as db:
            row = db.execute(query).mappings().first()
        if not row:
            return None
        return self.connection_fields(row, private)

    def save_connection(self, value, connection_id=None, user_id: str | None = None):
        data = dict(value)
        key = data.pop("api_key", None)
        key_from = data.pop("key_from", None)
        known = {s["id"] for s in self.list_skills()}
        unknown = [s for s in data.get("skills", []) if s not in known]
        if unknown:
            raise ValueError(f"Unknown skill: {', '.join(unknown)}")
        existing = self.get_connection(connection_id, user_id, True) if connection_id else None
        if connection_id and not existing:
            raise KeyError(connection_id)
        secret = existing.get("secret") if existing else None
        if key is not None:
            secret = self.cipher.encrypt(key.encode()).decode() if key else None
        elif key_from:
            source = self.get_connection(key_from, user_id, True)
            if not source or not source.get("secret"):
                raise ValueError("The connection to copy a key from has no saved key")
            # A key is only reused for the host it was saved for, so it can never be sent somewhere new.
            if urlsplit(source["base_url"]).hostname != urlsplit(data["base_url"]).hostname:
                raise ValueError("A saved key can only be reused for the same provider host")
            secret = source["secret"]
        connection_id = connection_id or str(uuid.uuid4())
        with self.writing.begin() as db:
            if existing:
                db.execute(update(connections).where(connections.c.id == connection_id).values(config=data, secret=secret, cooldown_until=0))
            else:
                db.execute(insert(connections).values(id=connection_id, user_id=user_id, config=data, secret=secret, cooldown_until=0))
        return self.get_connection(connection_id, user_id)

    def delete_connection(self, connection_id: str, user_id: str | None = None):
        with self.writing.begin() as db:
            query = delete(connections).where(connections.c.id == connection_id)
            if user_id:
                query = query.where(connections.c.user_id == user_id)
            result = db.execute(query)
            if result.rowcount == 0:
                raise KeyError(connection_id)
            prefs = db.execute(select(settings.c.config).where(settings.c.id == 1)).scalar_one()
            prefs = {k: None if k.endswith("_id") and v == connection_id else v for k, v in prefs.items()}
            db.execute(update(settings).where(settings.c.id == 1).values(config=prefs))

    def decrypt(self, connection):
        return self.cipher.decrypt(connection["secret"].encode()).decode() if connection.get("secret") else ""

    def cooldown(self, connection_id, seconds):
        with self.writing.begin() as db:
            db.execute(update(connections).where(connections.c.id == connection_id).values(cooldown_until=time.time() + seconds))

    def note_quota(self, name, limit, reset_at, user_id=None, scope=None, window="day"):
        if len(name) > 160:
            name = hashlib.sha256(name.encode()).hexdigest()
        key = f"{user_id}|{name}" if user_id else name
        with self.writing.begin() as db:
            row = upsert(db, quotas, dict(name=key, request_limit=limit, reset_at=reset_at))
            known = db.scalar(row.on_conflict_do_update(
                index_elements=[quotas.c.name], set_={
                    "reset_at": row.excluded.reset_at,
                    "request_limit": func.coalesce(row.excluded.request_limit, quotas.c.request_limit),
                }).returning(quotas.c.request_limit))
            if user_id and reset_at > time.time():
                self._save_allowances(db, user_id, scope or name, [
                    observation("requests", window, "learned", limit=known, left=0, resets_at=reset_at)])

    def blocked_quotas(self, user_id=None):
        """Limits in force now: {name: when it lifts}."""
        with self.engine.connect() as db:
            rows = db.execute(select(quotas.c.name, quotas.c.reset_at).where(quotas.c.reset_at > time.time()))
            prefix = f"{user_id}|"
            return {name[len(prefix):] if name.startswith(prefix) else name: reset
                    for name, reset in rows if name.startswith(prefix) or ("|" not in name and (not user_id or self.legacy_local_quotas))}

    def quota_limit(self, name, user_id=None):
        if len(name) > 160:
            name = hashlib.sha256(name.encode()).hexdigest()
        with self.engine.connect() as db:
            names = (f"{user_id}|{name}",) if user_id else (name,)
            if user_id and self.legacy_local_quotas:
                names += (name,)
            for key in names:
                limit = db.scalar(select(quotas.c.request_limit).where(quotas.c.name == key))
                if limit is not None:
                    return limit
        return None

    def requests_since(self, models, since, user_id=None):
        """Model calls that reached these models since a moment, on this store."""
        query = select(func.count()).select_from(calls.join(runs, runs.c.id == calls.c.run_id)).where(
            calls.c.model.in_(models), calls.c.status == "completed", calls.c.created_at >= since)
        if user_id:
            query = query.where(runs.c.user_id == user_id)
        with self.engine.connect() as db:
            return db.execute(query).scalar()

    def rerank(self, connection_id, **values):
        """Change a connection's routing profile (tier, tools, priority), and nothing else."""
        with self.writing.begin() as db:
            config = db.execute(select(connections.c.config).where(connections.c.id == connection_id)).scalar()
            db.execute(update(connections).where(connections.c.id == connection_id).values(config={**config, **values}))

    def mark_reasoning(self, connection_id):
        """Record that a model thinks before answering, so later calls send it an effort limit."""
        with self.writing.begin() as db:
            row = db.execute(select(connections.c.config).where(connections.c.id == connection_id)).first()
            if row:
                db.execute(update(connections).where(connections.c.id == connection_id).values(config={**row[0], "reasoning": True}))

    def mark_tools(self, connection_id, supported):
        """Record whether a model accepts native tool calls, learned from its first agent call."""
        with self.writing.begin() as db:
            row = db.execute(select(connections.c.config).where(connections.c.id == connection_id)).first()
            if row and row[0].get("tools") != supported:
                db.execute(update(connections).where(connections.c.id == connection_id).values(config={**row[0], "tools": supported}))

    # -- workspaces -------------------------------------------------------

    def create_workspace(self, value, user_id: str | None):
        """A new conversation with its sandbox workspace record; the caller creates the sandbox itself."""
        data = dict(value)
        token = data.pop("token", None)
        workspace_id, now = str(uuid.uuid4()), time.time()
        repo = (data.get("repo_url") or "").rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]
        title = data.get("name") or repo or "New workspace"
        with self.writing.begin() as db:
            db.execute(insert(conversations).values(id=workspace_id, user_id=user_id, title=title[:70], updated_at=now, active_run=None))
            db.execute(insert(workspaces).values(id=workspace_id, user_id=user_id, created_at=now, config={**data, "name": title},
                                                 secret=self.cipher.encrypt(token.encode()).decode() if token else None))
        return self.get_workspace(workspace_id, user_id)

    def get_workspace(self, workspace_id, user_id: str | None = None, private=False):
        query = select(workspaces).where(workspaces.c.id == workspace_id)
        if user_id:
            query = query.where(workspaces.c.user_id == user_id)
        with self.engine.connect() as db:
            row = db.execute(query).mappings().first()
        if not row:
            return None
        value = {**row["config"], "id": row["id"], "user_id": row["user_id"], "created_at": row["created_at"], "has_token": bool(row["secret"])}
        if private:
            value["token"] = self.cipher.decrypt(row["secret"].encode()).decode() if row["secret"] else ""
        return value

    def update_workspace(self, workspace_id, **values):
        with self.writing.begin() as db:
            row = db.execute(select(workspaces.c.config).where(workspaces.c.id == workspace_id)).first()
            if row:
                db.execute(update(workspaces).where(workspaces.c.id == workspace_id).values(config={**row[0], **values}))

    def list_conversations(self, user_id: str | None = None):
        query = select(conversations)
        if user_id:
            query = query.where(conversations.c.user_id == user_id)
        query = query.order_by(conversations.c.updated_at.desc())
        with self.engine.connect() as db:
            spaces = set(db.execute(select(workspaces.c.id)).scalars())
            return [{**dict(row), "workspace": row["id"] in spaces} for row in db.execute(query).mappings()]

    def conversation(self, conversation_id: str, user_id: str | None = None):
        query = select(conversations).where(conversations.c.id == conversation_id)
        if user_id:
            query = query.where(conversations.c.user_id == user_id)
        with self.engine.connect() as db:
            row = db.execute(query).mappings().first()
            if not row:
                return None
            history = [dict(m) for m in db.execute(select(messages).where(messages.c.conversation_id == conversation_id).order_by(messages.c.created_at, messages.c.id)).mappings()]
            history_runs = [self.public_run(dict(r)) for r in db.execute(select(runs).where(runs.c.conversation_id == conversation_id).order_by(runs.c.created_at)).mappings()]
        return {**dict(row), "messages": history, "runs": history_runs, "workspace": self.get_workspace(conversation_id)}

    def delete_conversation(self, conversation_id: str, user_id: str | None = None):
        with self.writing.begin() as db:
            query = select(conversations.c.active_run).where(conversations.c.id == conversation_id)
            if user_id:
                query = query.where(conversations.c.user_id == user_id)
            found = db.execute(query).first()
            if not found:
                raise KeyError(conversation_id)
            if found.active_run:
                raise Conflict("Stop the active run before deleting this conversation")
            ids = select(runs.c.id).where(runs.c.conversation_id == conversation_id)
            db.execute(delete(events).where(events.c.run_id.in_(ids)))
            db.execute(delete(calls).where(calls.c.run_id.in_(ids)))
            db.execute(delete(runs).where(runs.c.conversation_id == conversation_id))
            db.execute(delete(messages).where(messages.c.conversation_id == conversation_id))
            db.execute(delete(workspaces).where(workspaces.c.id == conversation_id))
            db.execute(delete(conversations).where(conversations.c.id == conversation_id))

    def create_run(self, request, user_id: str | None):
        prefs = self.preferences()
        providers = self.list_connections(user_id)
        eligible = [p for p in providers if p["enabled"] and (p["free"] or prefs["allow_paid"])]
        if not eligible:
            raise ValueError("Add and enable a connection in Settings. Paid connections also require paid usage to be enabled.")
        now = time.time()
        run_id, conversation_id = str(uuid.uuid4()), request.conversation_id or str(uuid.uuid4())
        mode = request.mode or prefs["mode"]
        enabled_skills = self.list_skills()  # Read before the write transaction: a nested connection inside it can starve the pool.
        with self.writing.begin() as db:
            query = select(runs).where(runs.c.request_id == request.request_id)
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            existing = db.execute(query).mappings().first()
            if existing:
                if existing["prompt"] != request.prompt or (request.conversation_id and existing["conversation_id"] != request.conversation_id):
                    raise Conflict("Request ID was already used for another message")
                return self.public_run(dict(existing))
            if request.conversation_id:
                query = update(conversations).where(conversations.c.id == conversation_id, conversations.c.active_run.is_(None))
                if user_id:
                    query = query.where(conversations.c.user_id == user_id)
                claimed = db.execute(query.values(active_run=run_id, updated_at=now))
                if not claimed.rowcount:
                    raise Conflict("Conversation is missing or already has an active run")
            else:
                db.execute(insert(conversations).values(id=conversation_id, user_id=user_id, title=request.prompt[:70], updated_at=now, active_run=run_id))
            if mode == "agent" and not db.execute(select(workspaces.c.id).where(workspaces.c.id == conversation_id)).first():
                # Agent mode works in a sandbox; a chat without one gets an empty workspace.
                db.execute(insert(workspaces).values(id=conversation_id, user_id=user_id, created_at=now, secret=None,
                                                     config={"name": request.prompt[:70], "source": "empty", "repo_url": None, "branch": None}))
            history = [{"role": r.role, "content": r.content} for r in db.execute(select(messages).where(messages.c.conversation_id == conversation_id).order_by(messages.c.created_at, messages.c.id))]
            db.execute(insert(messages).values(id=str(uuid.uuid4()), conversation_id=conversation_id, role="user", content=request.prompt, created_at=now, run_id=run_id))
            row = dict(id=run_id, request_id=request.request_id, conversation_id=conversation_id, user_id=user_id,
                       status="queued", phase="queued", mode=mode, prompt=request.prompt, created_at=now,
                       updated_at=now, lease_until=0, cancel_requested=False,
                       state={"preferences": prefs, "providers": providers, "skills": enabled_skills, "history": history, "completed": {}, "repair": 0,
                              "search": request.search, "connectors": list(dict.fromkeys(request.connectors))},
                       output="", error=None, usage={})
            db.execute(insert(runs).values(**row))
            db.execute(insert(events).values(run_id=run_id, kind="status", data={"phase": "queued", "message": "Waiting for worker"}, created_at=now))
        return self.public_run(row)

    def get_run(self, run_id: str, user_id: str | None = None, private=False):
        query = select(runs).where(runs.c.id == run_id)
        if user_id:
            query = query.where(runs.c.user_id == user_id)
        with self.engine.connect() as db:
            row = db.execute(query).mappings().first()
        return (dict(row) if private else self.public_run(dict(row))) if row else None

    @staticmethod
    def public_run(row):
        return {k: v for k, v in row.items() if k not in {"state", "lease_owner", "lease_until", "request_id"}}

    def claim(self, owner, user_id: str | None = None, run_id: str | None = None, per_user: int | None = None, skip=()):
        """The oldest run ready for a worker (or exactly `run_id`: L.E.O.C.O.D.E runs each session's own runs).

        With `per_user`, runs of a user who already has that many running (on any worker, lease still held) wait, so one
        user's long agent runs cannot take every worker slot from everyone else."""
        now = time.time()
        ready = and_(runs.c.status.in_(["queued", "running"]), runs.c.lease_until < now)
        if user_id:
            ready = and_(ready, runs.c.user_id == user_id)
        if run_id:
            ready = and_(ready, runs.c.id == run_id)
        if skip:  # Runs this worker is still working on: a lapsed lease must not start them a second time here.
            ready = and_(ready, runs.c.id.not_in(list(skip)))
        if per_user:
            busy = (select(runs.c.user_id).where(runs.c.status == "running", runs.c.lease_until >= now, runs.c.user_id.is_not(None))
                    .group_by(runs.c.user_id).having(func.count() >= per_user))
            ready = and_(ready, or_(runs.c.user_id.is_(None), runs.c.user_id.not_in(busy)))
        with self.writing.begin() as db:
            candidate = db.execute(select(runs.c.id, runs.c.status).where(ready).order_by(runs.c.created_at).limit(1)).first()
            if not candidate:
                return None
            row = db.execute(update(runs).where(runs.c.id == candidate.id, ready).values(status="running", lease_owner=owner, lease_until=now + LEASE_SECONDS, updated_at=now).returning(runs.c.id)).scalar()
            if row and candidate.status == "running":
                interrupted = self._interrupt_calls(db, row)
                db.execute(insert(events).values(run_id=row, kind="warning", created_at=now, data={
                    "message": "Resumed after a worker interruption. Completed stages are reused" +
                               (f"; {interrupted} interrupted call(s) keep their reserved usage." if interrupted else ".")}))
        return self.get_run(row, user_id, True) if row else None

    def heartbeat(self, run_id, owner, user_id: str | None = None):
        with self.writing.begin() as db:
            query = update(runs).where(runs.c.id == run_id, runs.c.lease_owner == owner, runs.c.status == "running")
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            result = db.execute(query.values(lease_until=time.time() + LEASE_SECONDS))
            return bool(result.rowcount)

    def checkpoint(self, run_id, owner, user_id: str | None = None, **values):
        with self.writing.begin() as db:
            query = update(runs).where(runs.c.id == run_id, runs.c.lease_owner == owner, runs.c.status == "running")
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            result = db.execute(query.values(**values, updated_at=time.time()))
            if not result.rowcount:
                raise LostLease()

    def event(self, run_id, kind, data):
        with self.writing.begin() as db:
            db.execute(insert(events).values(run_id=run_id, kind=kind, data=data, created_at=time.time()))

    def get_events(self, run_id, after=0):
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(select(events).where(events.c.run_id == run_id, events.c.id > after).order_by(events.c.id).limit(200)).mappings()]

    def cancel(self, run_id: str, user_id: str | None = None):
        """Return whether this call requested or completed a stop."""
        with self.writing.begin() as db:
            # A run without a live worker can stop immediately, including a run abandoned during shutdown.
            inactive = or_(runs.c.status.in_(["queued", "waiting"]),
                           and_(runs.c.status == "running", runs.c.lease_until <= time.time()))
            query = update(runs).where(runs.c.id == run_id, inactive)
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            result = db.execute(query.values(
                status="cancelled", phase="cancelled", cancel_requested=True, error="Stopped by user", updated_at=time.time()
            ).returning(runs.c.conversation_id))
            conversation_id = result.scalar()
            if conversation_id:
                self._interrupt_calls(db, run_id)
                db.execute(update(conversations).where(conversations.c.id == conversation_id, conversations.c.active_run == run_id).values(active_run=None))
                db.execute(insert(events).values(run_id=run_id, kind="done", data={"status": "cancelled", "output": "", "error": "Stopped by user", "usage": {}}, created_at=time.time()))
                return True
            query = update(runs).where(runs.c.id == run_id, runs.c.status.not_in(TERMINAL), runs.c.cancel_requested.is_(False))
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            return bool(db.execute(query.values(cancel_requested=True)).rowcount)

    def finish(self, run_id, owner, status, output="", error=None, usage=None, user_id: str | None = None):
        with self.writing.begin() as db:
            query = update(runs).where(runs.c.id == run_id, runs.c.lease_owner == owner, runs.c.status == "running")
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            result = db.execute(query.values(
                status=status, phase=status, output=output, error=error, usage=usage or {}, updated_at=time.time(), lease_until=0
            ).returning(runs.c.conversation_id))
            row = result.scalar()
            if not row:
                raise LostLease()
            self._interrupt_calls(db, run_id)
            if output:
                db.execute(insert(messages).values(id=str(uuid.uuid4()), conversation_id=row, role="assistant", content=output, created_at=time.time(), run_id=run_id))
            db.execute(update(conversations).where(conversations.c.id == row, conversations.c.active_run == run_id).values(active_run=None, updated_at=time.time()))
            db.execute(insert(events).values(run_id=run_id, kind="done", data={"status": status, "output": output, "error": error, "usage": usage or {}}, created_at=time.time()))

    def wait(self, run_id, owner, state, approval):
        """Pause for approval. Return False if a stop request reached the store first."""
        owned = (runs.c.id == run_id, runs.c.lease_owner == owner, runs.c.status == "running")
        with self.writing.begin() as db:
            result = db.execute(update(runs).where(*owned, runs.c.cancel_requested.is_(False)).values(
                status="waiting", phase="waiting", state=state, lease_owner=None, lease_until=0, updated_at=time.time()))
            if not result.rowcount:
                if db.scalar(select(runs.c.cancel_requested).where(*owned)):
                    return False
                raise LostLease()
            db.execute(insert(events).values(run_id=run_id, kind="approval", data=approval, created_at=time.time()))
            return True

    def resolve_approval(self, run_id, approval_id, approved, user_id: str | None = None):
        """Record the owner's answer and queue the run again; a worker resumes it from its checkpoint."""
        with self.writing.begin() as db:
            query = select(runs).where(runs.c.id == run_id)
            if user_id:
                query = query.where(runs.c.user_id == user_id)
            row = db.execute(query).mappings().first()
            if not row:
                raise KeyError(run_id)
            pending = (row["state"] or {}).get("pending_approval")
            if row["status"] != "waiting" or not pending or pending["id"] != approval_id:
                raise Conflict("This run is not waiting for that approval")
            state = {**row["state"], "pending_approval": None, "approvals": {**row["state"].get("approvals", {}), approval_id: approved},
                     "resumed_at": time.time()}
            # Matching updated_at makes a double click (or two tabs) resolve the approval only once.
            done = db.execute(update(runs).where(runs.c.id == run_id, runs.c.status == "waiting", runs.c.updated_at == row["updated_at"]).values(
                status="queued", phase="queued", state=state, updated_at=time.time())).rowcount
            if not done:
                raise Conflict("This approval was already answered")
            db.execute(insert(events).values(run_id=run_id, kind="approval_resolved", created_at=time.time(),
                                             data={"id": approval_id, "approved": approved, "kind": pending["kind"]}))

    def steer(self, run_id, message, user_id: str | None = None):
        """Queue a message for a running agent; it reads it before its next step."""
        run = self.get_run(run_id, user_id)
        if not run:
            raise KeyError(run_id)
        if run["status"] in TERMINAL:
            raise Conflict("This run has finished; send a new message instead")
        self.event(run_id, "steer", {"message": message})

    def events_of(self, run_id, kind, after=0):
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(select(events).where(events.c.run_id == run_id, events.c.kind == kind, events.c.id > after)
                                                .order_by(events.c.id)).mappings()]

    def call_rows(self, run_id: str, user_id: str | None = None):
        query = select(calls).where(calls.c.run_id == run_id)
        if user_id:
            query = query.where(calls.c.run_id.in_(select(runs.c.id).where(runs.c.user_id == user_id)))
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(query.order_by(calls.c.created_at)).mappings()]

    def usage_report(self, conversation_id: str | None = None, recent: int = 60, user_id: str | None = None, since=None):
        """Per-model and per-conversation usage from the call ledger, plus each conversation's latest context size.

        With a conversation ID, every figure (and the call log) covers only that chat."""
        query = select(calls, runs.c.conversation_id, runs.c.mode, runs.c.status.label("run_status")).join(runs, runs.c.id == calls.c.run_id)
        if user_id:
            query = query.where(runs.c.user_id == user_id)
        if since is not None:
            query = query.where(calls.c.created_at >= since)
        if conversation_id:
            query = query.where(runs.c.conversation_id == conversation_id)
            recent = None
        with self.engine.connect() as db:
            rows = db.execute(query.order_by(calls.c.created_at)).mappings().all()
            titles = dict(db.execute(select(conversations.c.id, conversations.c.title)).all())
        # A call cannot still be running once its run has ended (e.g. rows left by a crash): report it as interrupted.
        rows = [{**r, "status": "interrupted"} if r["status"] == "started" and r["run_status"] in TERMINAL else dict(r) for r in rows]
        prefs = self.preferences()
        windows = {}
        for c in self.list_connections(user_id):
            windows.setdefault((c["name"], c["model"]), c["context_window"])
            windows.setdefault((None, c["model"]), c["context_window"])

        def role(stage):
            if stage.startswith("agent:"):
                # Agent stages are "agent:<name>:<step>": the main agent, a sub-agent, or context compaction.
                name = stage.split(":")[1]
                return "agent" if name == "main" else "compactor" if name == "compact" else "subagent"
            return "planner" if stage == "planning" else "reviewer" if stage.startswith("reviewing") else "generator"

        def blank():
            return {"calls": 0, "completed": 0, "uncertain": 0, "in_progress": 0, "input_tokens": 0, "output_tokens": 0,
                    "reserved_tokens": 0, "cost": 0.0, "estimated": False, "elapsed_ms": 0, "role_tokens": {}}

        def add(total, row):
            total["calls"] += 1
            if row["status"] == "completed":
                total["completed"] += 1
                total["input_tokens"] += row["input_tokens"]
                total["output_tokens"] += row["output_tokens"]
                total["cost"] += row["cost"]
                total["elapsed_ms"] += row["elapsed_ms"] or 0
                total["estimated"] = total["estimated"] or row["estimated"]
                kind = role(row["stage"])
                total["role_tokens"][kind] = total["role_tokens"].get(kind, 0) + row["input_tokens"] + row["output_tokens"]
            elif row["status"] == "started":
                total["in_progress"] += 1  # Running now; its reservation still counts toward run limits.
                total["reserved_tokens"] += row["reserved_tokens"]
                total["cost"] += row["reserved_cost"]
            else:
                # Failed/interrupted calls may have been billed; report their reservation separately.
                total["uncertain"] += 1
                total["reserved_tokens"] += row["reserved_tokens"]
                total["cost"] += row["reserved_cost"]

        totals, models, chats = blank(), {}, {}
        for row in rows:
            add(totals, row)
            key = (row["provider"], row["model"])
            model = models.setdefault(key, {**blank(), "provider": row["provider"], "model": row["model"], "roles": {}, "last_used": 0,
                                            "context_window": windows.get(key) or windows.get((None, row["model"]))})
            add(model, row)
            model["roles"][role(row["stage"])] = model["roles"].get(role(row["stage"]), 0) + 1
            model["last_used"] = row["created_at"]
            chat = chats.setdefault(row["conversation_id"], {**blank(), "id": row["conversation_id"], "title": titles.get(row["conversation_id"], ""),
                                                             "runs": set(), "context": None, "updated_at": 0})
            add(chat, row)
            chat["runs"].add(row["run_id"])
            chat["updated_at"] = row["created_at"]
            if row["status"] == "completed":
                window = model["context_window"]
                allowance = min(window, prefs["context_tokens"]) if window else prefs["context_tokens"]
                used = row["input_tokens"] + row["output_tokens"]
                chat["context"] = {"tokens": used, "allowance": allowance, "model_window": window, "percent": round(100 * used / allowance, 1),
                                   "provider": row["provider"], "model": row["model"], "stage": row["stage"], "estimated": row["estimated"]}
        for chat in chats.values():
            chat["runs"] = len(chat["runs"])
        recent_calls = [{"id": r["id"], "run_id": r["run_id"], "conversation_id": r["conversation_id"], "conversation": titles.get(r["conversation_id"], ""),
                         "mode": r["mode"], "stage": r["stage"], "role": role(r["stage"]), "provider": r["provider"], "model": r["model"],
                         "status": r["status"], "input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"],
                         "estimated": r["estimated"], "elapsed_ms": r["elapsed_ms"], "created_at": r["created_at"]} for r in (rows[-recent:] if recent else rows)[::-1]]
        return {"totals": totals, "context_tokens": prefs["context_tokens"],
                "models": sorted(models.values(), key=lambda m: -m["last_used"]),
                "conversations": sorted(chats.values(), key=lambda c: -c["updated_at"]), "recent_calls": recent_calls}

    def _interrupt_calls(self, db, run_id):
        rows = db.execute(update(calls).where(calls.c.run_id == run_id, calls.c.status == "started")
                          .values(status="interrupted").returning(*calls.c)).mappings().all()
        user_id = db.scalar(select(runs.c.user_id).where(runs.c.id == run_id)) if rows else None
        for row in rows:
            daily_web(db, dict(row, user_id=user_id))
        return len(rows)

    def add_call(self, row):
        with self.writing.begin() as db:
            db.execute(insert(calls).values(**row))

    def update_call(self, call_id, **values):
        with self.writing.begin() as db:
            query = update(calls).where(calls.c.id == call_id)
            if values.get("status") in {"completed", "failed", "interrupted"}:
                row = db.execute(query.where(calls.c.status == "started").values(**values)
                                 .returning(*calls.c)).mappings().first()
                if row:
                    user_id = db.scalar(select(runs.c.user_id).where(runs.c.id == row["run_id"]))
                    daily_web(db, dict(row, user_id=user_id))
            else:
                db.execute(query.values(**values))
