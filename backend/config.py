import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("LEO_DATA_DIR", ".leo")).resolve())
    database_url: str = field(default_factory=lambda: os.getenv("LEO_DATABASE_URL", ""))
    api_token: str = field(default_factory=lambda: os.getenv("LEO_API_TOKEN", ""))
    # Off by default: only the first local user, or an admin, can create accounts.
    allow_registration: bool = field(default_factory=lambda: os.getenv("LEO_ALLOW_REGISTRATION", "").lower() in {"1", "true", "yes"})
    origins: list[str] = field(default_factory=lambda: os.getenv(
        "LEO_ALLOWED_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:4321,http://localhost:4321",
    ).split(","))
    hosts: list[str] = field(default_factory=lambda: os.getenv(
        "LEO_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver"
    ).split(","))
    # OAuth sign-in. Callback URLs are <public_url>/api/auth/oauth/<provider>/callback; empty uses the request's own URL.
    public_url: str = field(default_factory=lambda: os.getenv("LEO_PUBLIC_URL", "").rstrip("/"))
    # Who may sign in with OAuth: exact emails and @domain entries. Empty: existing accounts and the very first user only.
    allowed_emails: list[str] = field(default_factory=lambda: [
        e.strip().lower() for e in os.getenv("LEO_ALLOWED_EMAILS", "").split(",") if e.strip()])
    google_client_id: str = field(default_factory=lambda: os.getenv("LEO_GOOGLE_CLIENT_ID", ""))
    google_client_secret: str = field(default_factory=lambda: os.getenv("LEO_GOOGLE_CLIENT_SECRET", ""), repr=False)
    github_client_id: str = field(default_factory=lambda: os.getenv("LEO_GITHUB_CLIENT_ID", ""))
    github_client_secret: str = field(default_factory=lambda: os.getenv("LEO_GITHUB_CLIENT_SECRET", ""), repr=False)
    oidc_issuer: str = field(default_factory=lambda: os.getenv("LEO_OIDC_ISSUER", "").rstrip("/"))
    oidc_client_id: str = field(default_factory=lambda: os.getenv("LEO_OIDC_CLIENT_ID", ""))
    oidc_client_secret: str = field(default_factory=lambda: os.getenv("LEO_OIDC_CLIENT_SECRET", ""), repr=False)
    oidc_name: str = field(default_factory=lambda: os.getenv("LEO_OIDC_NAME", "") or "Single sign-on")
    # Where the API listens for the ChatGPT (Codex) sign-in redirect; OpenAI only accepts localhost:1455.
    router9_callback_port: int = field(default_factory=lambda: int(os.getenv("LEO_9ROUTER_CALLBACK_PORT", "1455")))
    # Password of the shared 9router service of earlier versions, which a user's adopted copy keeps.
    legacy_router_password: str = field(default_factory=lambda: os.getenv("LEO_9ROUTER_PASSWORD", "leo-local-development"), repr=False)
    # Connectors (remote MCP servers) must be HTTPS on public addresses; this allows http:// and private networks too,
    # for self-hosted MCP servers.
    mcp_allow_private: bool = field(default_factory=lambda: os.getenv("LEO_MCP_ALLOW_PRIVATE", "").lower() in {"1", "true", "yes"})
    # Model connections at private addresses (Ollama, LM Studio, anything on the server's network). "1"/"0" decide; unset,
    # they are allowed only while the server serves loopback alone (no LEO_API_TOKEN), since on a shared server a model URL
    # would let any user make the server call its internal network. The user's own 9Router is always allowed.
    allow_private_models: bool | None = field(default_factory=lambda: {"1": True, "true": True, "yes": True, "0": False, "false": False, "no": False}.get(
        os.getenv("LEO_ALLOW_PRIVATE_MODELS", "").strip().lower()))
    # Agent work (sandbox workspaces, file and command tools, git push) belongs to L.E.O.C.O.D.E. The web chat refuses it
    # unless this turns server-side agent runs back on.
    server_agent: bool = field(default_factory=lambda: os.getenv("LEO_SERVER_AGENT", "").lower() in {"1", "true", "yes"})
    # sandboxd, which runs each user's model router and (with server_agent) agent workspaces; docker compose sets both.
    sandbox_url: str = field(default_factory=lambda: os.getenv("LEO_SANDBOX_URL", "").rstrip("/"))
    sandbox_token: str = field(default_factory=lambda: os.getenv("LEO_SANDBOX_TOKEN", ""), repr=False)
    # Runs one worker process works on at once, and how many of those one user may hold. Several workers (docker compose
    # up --scale worker=N) are safe too: each run is leased to one worker at a time.
    worker_concurrency: int = field(default_factory=lambda: max(1, int(os.getenv("LEO_WORKER_CONCURRENCY", "4"))))
    worker_per_user: int = field(default_factory=lambda: max(1, int(os.getenv("LEO_WORKER_PER_USER", "2"))))
    # Zero keeps the corresponding history indefinitely.
    event_retention_days: int = field(default_factory=lambda: max(0, int(os.getenv("LEO_EVENT_RETENTION_DAYS", "0"))))
    usage_retention_days: int = field(default_factory=lambda: max(0, int(os.getenv("LEO_USAGE_RETENTION_DAYS", "0"))))
    run_retention_days: int = field(default_factory=lambda: max(0, int(os.getenv("LEO_RUN_RETENTION_DAYS", "0"))))
    # Local launcher: a pinned npm 9Router server, managed as loopback-only child processes instead of Docker.
    local_router_entry: str = field(default_factory=lambda: os.getenv("LEO_LOCAL_ROUTER_ENTRY", ""))
    # The SearXNG address the launcher bundles; used whenever the owner has not saved their own search address.
    default_search_url: str = field(default_factory=lambda: os.getenv("LEO_DEFAULT_SEARCH_URL", "").rstrip("/"))
    # The agent browser (Playwright MCP) the launcher runs on loopback. When set, every user has a built-in Browser
    # connector at this address, the one private address a connector may use without LEO_MCP_ALLOW_PRIVATE.
    browser_url: str = field(default_factory=lambda: os.getenv("LEO_BROWSER_URL", "").strip())
    frontend_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parents[1] / "frontend/dist")

    def __post_init__(self):
        if self.allow_private_models is None:
            self.allow_private_models = not self.api_token
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.database_url:
            self.database_url = f"sqlite:///{self.data_dir / 'leo.db'}"
