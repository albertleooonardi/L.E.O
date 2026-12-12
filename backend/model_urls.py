"""Where the server may send model requests (production review 3.4).

A model connection's base URL is chosen by the user, and the server calls it with a header the user chose too. On a
shared server that is a way into the internal network (sandboxd, Postgres, other users' routers, the cloud metadata
service), so there it must be a public address. Personal installs keep local models (Ollama, LM Studio): private
addresses are allowed by default when the server serves loopback only, and with LEO_ALLOW_PRIVATE_MODELS=1 anywhere.
The user's own 9Router, which the server itself started, is always allowed.
"""
import asyncio
import socket
from urllib.parse import urlsplit

from .tools import public_addresses


LEGACY_ROUTER = "http://9router:20128"  # The shared 9router service of earlier versions (one per server, not per user).


class BlockedURL(ValueError):
    pass


def _origin(url):
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return None
    return parts.scheme, (parts.hostname or "").lower(), port or (443 if parts.scheme == "https" else 80)


async def check_model_url(base_url, allow_private, trusted=(), resolver=None):
    """Raise BlockedURL unless the server may call `base_url`: private addresses allowed, one of the `trusted` origins,
    or a host whose every address is public."""
    if not model_needs_public_transport(base_url, allow_private, trusted):
        return
    host = urlsplit(base_url).hostname
    if not await asyncio.to_thread(public_addresses, host, resolver or socket.getaddrinfo):
        raise BlockedURL(f"This server only calls models at public addresses, and {host} is private or does not resolve. "
                         "The server owner can allow private addresses with LEO_ALLOW_PRIVATE_MODELS=1.")


def model_needs_public_transport(base_url, allow_private, trusted):
    if allow_private:
        return False
    origin = _origin(base_url)
    return not (origin and any(origin == _origin(url) for url in trusted if url))
