"""Connect to validated public addresses while preserving HTTP and TLS identity."""
import asyncio
import socket

import httpx

from .tools import public_addresses


class PublicTransport(httpx.AsyncBaseTransport):
    def __init__(self, transport=None, resolver=None):
        self.resolver = resolver
        self.transport = transport or httpx.AsyncHTTPTransport(
            trust_env=False, limits=httpx.Limits(max_keepalive_connections=0),
        )

    async def handle_async_request(self, request):
        host = request.url.raw_host.decode("ascii")
        addresses = await asyncio.to_thread(public_addresses, host, self.resolver or socket.getaddrinfo)
        if not addresses:
            raise httpx.ConnectError("Blocked a private or unresolvable address", request=request)
        for address in addresses:
            pinned = httpx.Request(
                request.method, request.url.copy_with(host=address), headers=request.headers,
                stream=request.stream, extensions={**request.extensions, "sni_hostname": host},
            )
            try:
                return await self.transport.handle_async_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                error = exc
        raise error

    async def aclose(self):
        await self.transport.aclose()
