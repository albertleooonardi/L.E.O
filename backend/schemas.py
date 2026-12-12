import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Connection(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    protocol: Literal["openai", "responses", "anthropic"] = "openai"
    base_url: str = Field(max_length=500)
    model: str = Field(min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=4096, repr=False)
    # Reuse the saved key of another connection to the same host, so one credential serves many models.
    key_from: str | None = Field(default=None, max_length=36)
    enabled: bool = True
    local: bool = False
    free: bool = False
    priority: int = Field(default=10, ge=0, le=100)
    context_window: int = Field(default=32768, ge=1024, le=2000000)
    input_price: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    output_price: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    # Routing profile: what the model is good at, how hard a task it can take, and whether it spends hidden reasoning tokens.
    skills: list[str] = Field(default_factory=list, max_length=20)
    tier: Literal["light", "standard", "strong"] = "standard"
    reasoning: bool = False
    # Native tool calling, which agent mode needs: True/False when known, None until the first agent call finds out.
    tools: bool | None = None

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Use an http:// or https:// API base URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Keep credentials and query parameters out of the base URL")
        if parsed.hostname in {"169.254.169.254", "metadata.google.internal"}:
            raise ValueError("Cloud metadata endpoints cannot be providers")
        return value.rstrip("/")


class Preferences(StrictModel):
    generator_id: str | None = None
    planner_id: str | None = None
    reviewer_id: str | None = None
    mode: Literal["auto", "quick", "reviewed", "deep"] = "auto"
    routing: Literal["auto", "priority", "local_first", "free_first"] = "auto"
    smart_routing: bool = True
    # Web research: HEAD searches when a request needs fresh or external information (auto) or never (off).
    web_search: Literal["auto", "off"] = "auto"
    search_url: str = Field(default="", max_length=300)
    search_pages: int = Field(default=3, ge=1, le=5)
    page_photos: bool = True
    allow_paid: bool = False
    max_cost: float = Field(default=0.10, gt=0, le=100, allow_inf_nan=False)
    max_calls: int = Field(default=8, ge=1, le=20)
    max_repairs: int = Field(default=1, ge=0, le=3)
    # Tool rounds a sub-agent may take with the user's connectors before it must answer.
    max_tool_calls: int = Field(default=8, ge=1, le=20)
    max_output_tokens: int = Field(default=8192, ge=128, le=65536)
    context_tokens: int = Field(default=64000, ge=1024, le=1000000)
    token_budget: int = Field(default=200000, ge=2048, le=2000000)
    timeout_seconds: int = Field(default=120, ge=10, le=600)
    max_run_seconds: int = Field(default=600, ge=30, le=3600)
    # Agent mode works for many steps, so it has its own, larger allowance. Reaching one asks to extend it.
    agent_max_steps: int = Field(default=80, ge=5, le=1000)
    agent_max_calls: int = Field(default=200, ge=10, le=5000)
    agent_token_budget: int = Field(default=4000000, ge=100000, le=100000000)
    agent_max_cost: float = Field(default=1.0, gt=0, le=1000, allow_inf_nan=False)
    agent_max_run_seconds: int = Field(default=7200, ge=300, le=86400)
    agent_parallel: int = Field(default=3, ge=1, le=8)
    agent_command_timeout: int = Field(default=300, ge=10, le=3600)
    system_prompt: str = Field(default="You are L.E.O., a helpful assistant. Answer accurately and concisely. State uncertainty. For code, provide complete usable examples and explain assumptions.", max_length=4000)

    @model_validator(mode="before")
    @classmethod
    def without_default_search_url(cls, value):
        """GET /api/settings adds the read-only built-in search address; a page that sends it back (an older cached one)
        is not refused for it, and it is dropped here so it is never saved."""
        if isinstance(value, dict) and "default_search_url" in value:
            value = {key: item for key, item in value.items() if key != "default_search_url"}
        return value

    @field_validator("search_url")
    @classmethod
    def valid_search_url(cls, value):
        value = value.strip().rstrip("/")
        if value and (urlsplit(value).scheme not in ("http", "https") or not urlsplit(value).hostname):
            raise ValueError("Use an http:// or https:// address for the search service")
        return value

    @model_validator(mode="after")
    def enough_context(self):
        if self.max_output_tokens >= self.context_tokens:
            raise ValueError("Context limit must exceed the output limit")
        return self


class UserRegister(StrictModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(StrictModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class User(StrictModel):
    id: str
    username: str
    created_at: float
    email: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None


class Me(User):
    identities: list[str]  # Linked OAuth providers: google, github, oidc.
    has_password: bool


class PasswordChange(StrictModel):
    # Required when the account already has a password; OAuth-only accounts set their first one without it.
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    sign_out_devices: bool = True


class RunInput(StrictModel):
    prompt: str = Field(min_length=1, max_length=30000)
    conversation_id: str | None = None
    # "agent" works in the conversation's sandbox workspace with tools and sub-agents.
    mode: Literal["auto", "quick", "reviewed", "deep", "agent"] | None = None
    # Per-message override of web search: True forces it, False skips it, None lets HEAD decide.
    search: bool | None = None
    # The user's connectors (remote MCP servers) switched on for this chat; their tools go to the sub-agents.
    connectors: list[str] = Field(default_factory=list, max_length=20)
    request_id: str = Field(min_length=8, max_length=100)

    @field_validator("prompt")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Enter a message")
        return value.strip()


class Skill(StrictModel):
    """A specialty the router matches tasks to; its instructions are added when a model works on that task."""
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=300)
    keywords: list[str] = Field(default_factory=list, max_length=60)
    instructions: str = Field(default="", max_length=4000)
    enabled: bool = True

    @field_validator("keywords")
    @classmethod
    def clean_keywords(cls, value):
        return list(dict.fromkeys(k.strip().lower() for k in value if k.strip()))[:60]


class RouteInput(StrictModel):
    prompt: str = Field(min_length=1, max_length=30000)
    mode: Literal["auto", "quick", "reviewed", "deep"] | None = None


class DiscoveredModel(BaseModel):
    # Accepts entries as returned by discovery; display-only fields (description, added) are ignored.
    model_config = ConfigDict(extra="ignore")
    model: str = Field(min_length=1, max_length=160)
    name: str = Field(default="", max_length=120)
    tier: Literal["light", "standard", "strong"] = "standard"
    skills: list[str] = Field(default_factory=list, max_length=20)
    reasoning: bool = False
    tools: bool | None = None
    context_window: int = Field(default=32768, ge=1024, le=2000000)
    free: bool | None = None
    input_price: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    output_price: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)


class AdoptModels(StrictModel):
    models: list[DiscoveredModel] = Field(min_length=1, max_length=60)
    check: bool = True


class AccountSignIn(StrictModel):
    provider: str = Field(min_length=1, max_length=40)
    # Providers that 9Router flags as risky need the owner's explicit consent first.
    accept_risk: bool = False


class ModelProviderKey(StrictModel):
    provider: str = Field(min_length=1, max_length=40)
    api_key: str = Field(min_length=1, max_length=4096, repr=False)

    @field_validator('api_key')
    @classmethod
    def nonempty_key(cls, value):
        if not value.strip():
            raise ValueError('Enter an API key')
        return value.strip()


class ModelSelection(StrictModel):
    models: list[str] = Field(min_length=1, max_length=60)


GIT_REF = re.compile(r"[A-Za-z0-9._/-]{1,200}")


class WorkspaceInput(StrictModel):
    """A sandbox workspace for agent mode: empty, or cloned from a git repository (a zip can be uploaded after)."""
    name: str = Field(default="", max_length=120)
    source: Literal["empty", "git"] = "empty"
    repo_url: str | None = Field(default=None, max_length=500)
    branch: str | None = Field(default=None, max_length=200)
    # For private repositories and pushes; stored encrypted and never sent into the sandbox.
    token: str | None = Field(default=None, max_length=4096, repr=False)

    @field_validator("branch")
    @classmethod
    def valid_branch(cls, value):
        if value is not None and (not GIT_REF.fullmatch(value) or value.startswith(("-", "/")) or ".." in value):
            raise ValueError("Use a plain branch name such as main or feature/login")
        return value

    @model_validator(mode="after")
    def valid_source(self):
        if self.source == "git":
            parsed = urlsplit(self.repo_url or "")
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query:
                raise ValueError("Use an https:// repository URL without credentials; put a token in the token field")
        elif self.repo_url:
            raise ValueError("A repository URL needs source \"git\"")
        return self


class ApprovalInput(StrictModel):
    approval_id: str = Field(min_length=1, max_length=200)
    approved: bool
    # For a connector tool: Always allow, so the tool runs without asking from now on.
    remember: bool = False


class ConnectorInput(StrictModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=8, max_length=500)
    auth: Literal["none", "token", "oauth"] = "none"
    token: str | None = Field(default=None, max_length=8192, repr=False)
    # For sign-in services that do not register apps automatically.
    client_id: str | None = Field(default=None, max_length=500)
    client_secret: str | None = Field(default=None, max_length=2000, repr=False)


class ConnectorUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    enabled: bool | None = None
    permissions: dict[str, Literal["ask", "allow", "deny"]] | None = None
    token: str | None = Field(default=None, max_length=8192, repr=False)
    client_id: str | None = Field(default=None, max_length=500)
    client_secret: str | None = Field(default=None, max_length=2000, repr=False)


class SteerInput(StrictModel):
    message: str = Field(min_length=1, max_length=8000)


class CliDeviceStart(StrictModel):
    device_name: str = Field(min_length=1, max_length=80)


class CliTokenInput(StrictModel):
    device_code: str = Field(min_length=10, max_length=100)


class CliAnswer(StrictModel):
    approve: bool


class CliUsageEntry(StrictModel):
    entry_id: str | None = Field(default=None, min_length=1, max_length=64)
    connection_id: str | None = Field(default=None, min_length=1, max_length=36)
    failed: int = Field(default=0, ge=0, le=100000)
    session: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=160)
    connection: str = Field(min_length=1, max_length=120)
    calls: int = Field(ge=0, le=100000)
    input_tokens: int = Field(ge=0, le=10**10)
    output_tokens: int = Field(ge=0, le=10**10)
    cost: float = Field(ge=0, le=100000, allow_inf_nan=False)
    estimated: bool = False
    at: float = Field(ge=0, le=253402214400, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_failed(self):
        if self.failed > self.calls:
            raise ValueError("Failed calls cannot exceed total calls")
        return self


class AllowanceInput(StrictModel):
    scope: str = Field(min_length=1, max_length=200)
    unit: Literal["requests", "tokens", "input_tokens", "output_tokens", "percent", "dollars"]
    window: Literal["minute", "hour", "5h", "day", "week", "month", "key", "unknown"]
    source: Literal["headers", "learned", "counted"]
    used: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    limit: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    left: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    resets_at: float | None = Field(default=None, ge=0, le=253402214400, allow_inf_nan=False)
    as_of: float = Field(gt=0, allow_inf_nan=False)


class CliUsageInput(StrictModel):
    entries: list[CliUsageEntry] = Field(default_factory=list, max_length=500)
    allowances: list[AllowanceInput] = Field(default_factory=list, max_length=500)
