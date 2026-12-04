"""Private projects: which service sees a request, and which services a project allows.

A project in private mode sends work only to the services its owner trusts (where the request is actually sent:
OpenRouter, ChatGPT (Codex), …) and to local models. When none of them answers, the work stops and asks instead of
falling back to another service. Anything unclear about the setting counts as private, never as open.
"""

UNREADABLE = {"mode": "private", "trusted": [], "unreadable": True}


class PrivateBlocked(ValueError):
    """No trusted model answered a private project's request; nothing was sent anywhere else."""


class PrivateStopped(ValueError):
    """The owner said no to trying again: the whole run stops. Code that turns a ValueError into one agent's failure
    (a child, a tool result, the root's retry) must let this one through."""

    def __init__(self):
        super().__init__("Stopped: no trusted model was available.")


def service(provider):
    """Where a connection sends its requests: the part of its name before " · ", or "local" for a local model."""
    if provider.get("local"):
        return "local"
    return str(provider.get("name") or "").split(" · ")[0].strip()


def parse(raw):
    """The privacy setting as saved in a project's settings: open when absent, private for anything it does not know."""
    if raw is None:
        return {"mode": "open", "trusted": []}
    if not isinstance(raw, dict) or raw.get("mode") not in ("open", "private"):
        return {"mode": "private", "trusted": []}
    trusted = raw.get("trusted") if isinstance(raw.get("trusted"), list) else []
    return {"mode": raw["mode"], "trusted": [str(s) for s in trusted]}


def private(privacy):
    return bool(privacy) and privacy.get("mode") != "open"


def allowed(provider, privacy):
    """Whether a private project may send work to this connection."""
    if not private(privacy) or provider.get("local"):
        return True
    return service(provider).casefold() in {name.casefold() for name in privacy.get("trusted", [])}
