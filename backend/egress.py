"""Egress proxy for agent sandboxes (package registries only) and for the agent's browser (any public host).

Sandboxes sit on an internal Docker network with no route out; this proxy is their only exit. It accepts HTTPS
CONNECT tunnels and plain-HTTP requests to allowlisted hosts (npm, PyPI, crates.io, the Go proxy, RubyGems, Maven
Central by default) on ports 80 and 443, and only when every address the host resolves to is public. Everything else
gets a 403 that tells the agent why. Run with `python -m backend.egress`.

LEO_EGRESS_ALLOW replaces the allowlist; LEO_EGRESS_ALLOW_EXTRA adds to it. An entry that starts with a dot
(".example.com") also allows its subdomains. An entry of "*" allows any host on any port, still only at public
addresses: the agent's headless browser runs behind such a copy, which is its only guard against reaching this
machine (L.E.O., model routers, other local services), the private network, and cloud metadata addresses.
LEO_EGRESS_HOST and LEO_EGRESS_PORT set where the proxy listens (default 0.0.0.0:3128).

The proxy connects only to addresses it checked, never to the hostname again, so DNS rebinding cannot swap in a private
address between the check and the connection. TLS clients keep their SNI and plain-HTTP requests keep their Host header.

In "*" mode upstreams are untrusted, so more rules apply:
- Addresses bound to one of this machine's interfaces (a laptop's global IPv6, a VPS's public IPv4 when it sits on an
  interface) are refused before connecting, and a connection whose two ends are the same address is refused after.
- After connecting, an IPv6 peer in the same /64 as the connection's local address is refused: on IPv6 LANs the
  router, NAS, printers and other computers have global addresses and rely on the router's WAN firewall, which this
  traffic never crosses.
- A plain-HTTP client connection carries exactly one request: anything the client sends after it closes both sides,
  so a hostile server that keeps the connection open never receives the browser's next request for another site.

Not covered: a LAN device reached through the router's public address (NAT hairpin); routed home subnets that use a
different /64 from this machine's; and on 1:1-NAT clouds (AWS Elastic IP, GCP external IP) the machine's own public
IPv4, which is not on any interface, so connecting to it reaches the machine's listening services.
"""
import asyncio
import errno
import ipaddress
import logging
import os
import socket

from .tools import public_addresses

DEFAULT_ALLOW = ["registry.npmjs.org", "registry.yarnpkg.com", "pypi.org", "files.pythonhosted.org", "crates.io",
                 "index.crates.io", "static.crates.io", "proxy.golang.org", "sum.golang.org", "rubygems.org",
                 "index.rubygems.org", "repo.maven.apache.org", "repo1.maven.org"]
MAX_HEAD = 16384
IDLE_SECONDS = 300
CONNECT_SECONDS = 30
logger = logging.getLogger("leo.egress")


def allowlist():
    base = os.getenv("LEO_EGRESS_ALLOW")
    hosts = [h for h in (base.split(",") if base is not None else DEFAULT_ALLOW)]
    hosts += os.getenv("LEO_EGRESS_ALLOW_EXTRA", "").split(",")
    return [h.strip().lower() for h in hosts if h.strip()]


def allowed(host, rules):
    if "*" in rules:
        return True
    host = host.lower().rstrip(".")
    return any(host == rule or (rule.startswith(".") and (host.endswith(rule) or host == rule[1:])) for rule in rules)


def parse_target(line):
    """(method, host, port, origin-form path) from a proxy request line, or None when it cannot be proxied."""
    parts = line.split(" ")
    if len(parts) != 3:
        return None
    method, target, _ = parts
    if method == "CONNECT":
        host, _, port = target.rpartition(":")
        return (method, host.strip("[]"), int(port), None) if _digits(port) else None
    if not target.lower().startswith("http://"):
        return None
    rest = target[7:]
    authority, slash, path = rest.partition("/")
    host, _, port = authority.rpartition(":") if ":" in authority else (authority, "", "80")
    return (method, host.strip("[]"), int(port), "/" + path if slash else "/") if _digits(port) else None


def _digits(port):
    return port.isascii() and port.isdigit()  # str.isdigit alone accepts "²", which int() rejects.


async def pipe(reader, writer):
    try:
        while True:
            data = await asyncio.wait_for(reader.read(65536), IDLE_SECONDS)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (OSError, TimeoutError, asyncio.IncompleteReadError):
        pass
    finally:
        try:
            writer.close()
        except OSError:
            pass


def denied(writer, reason, any_host=False, status="403 Forbidden"):
    if any_host:
        body = f"L.E.O. browser: {reason}. The agent's browser can only open public web addresses.\n"
    else:
        body = f"L.E.O. sandbox: {reason}. Sandboxes can only reach package registries; use the web_search and read_url tools for the web.\n"
    data = body.encode()
    writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data)


def _ip(address):
    ip = ipaddress.ip_address(str(address).split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def is_local_address(address):
    """True if this machine owns the address: a socket can bind to it. Fails closed on any other bind error."""
    ip = _ip(address)
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.bind((str(ip), 0))
    except OSError as exc:
        return exc.errno != errno.EADDRNOTAVAIL
    return True


def connection_refusal(upstream, host):
    """Why a "*"-mode connection must not be used, or None. Checked before any byte goes upstream.

    Refuses a connection that reached this machine (both ends the same address) and an IPv6 peer in the same /64 as
    the local end, i.e. a device on this machine's LAN. Fails closed when either end is unknown.
    """
    local, peer = upstream.get_extra_info("sockname"), upstream.get_extra_info("peername")
    try:
        local, peer = _ip(local[0]), _ip(peer[0])
    except (TypeError, IndexError, ValueError):
        return f"{host} is this computer"
    if local == peer:
        return f"{host} is this computer"
    if peer.version == 6 and local.version == 6 and peer in ipaddress.ip_network(f"{local}/64", strict=False):
        return f"{host} is on this computer's local network"
    return None


async def connect_checked(addresses, port):
    """Connect to the first checked address that answers. Never resolves the name again."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + CONNECT_SECONDS
    error = OSError(f"no address answered on port {port}")
    for address in addresses:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, port), remaining)
        except (OSError, TimeoutError) as exc:
            error = exc
    raise error


def body_length(headers):
    """Length of a request body from its headers; None when it cannot be bounded safely."""
    lengths = set()
    for line in headers:
        if line[:1] in (" ", "\t"):
            return None  # Obsolete header folding can hide a header from this parser.
        name, colon, value = line.partition(":")
        if not colon or name != name.strip():
            return None
        if name.lower() == "transfer-encoding":
            return None
        if name.lower() == "content-length":
            lengths.update(v.strip() for v in value.split(","))
    if not lengths:
        return 0
    if len(lengths) != 1 or not _digits(next(iter(lengths))):
        return None
    return int(next(iter(lengths)))


async def one_request(reader, writer, upstream_reader, upstream, length):
    """Relay the first request's body and the response, and close both sides if the client sends anything more.

    A hostile upstream can ignore "Connection: close" and keep the connection open. A browser reuses proxy
    connections across sites, so its next plain-HTTP request, for another host and with that host's cookies, would
    otherwise go down this same pipe to the hostile server.
    """
    async def client_side():
        remaining = length
        while remaining:
            data = await asyncio.wait_for(reader.read(min(65536, remaining)), IDLE_SECONDS)
            if not data:
                return False
            upstream.write(data)
            await upstream.drain()
            remaining -= len(data)
        return bool(await reader.read(1))  # Any byte now is a second request.

    relay = asyncio.ensure_future(pipe(upstream_reader, writer))
    client = asyncio.ensure_future(client_side())
    try:
        done, _ = await asyncio.wait({relay, client}, return_when=asyncio.FIRST_COMPLETED)
        if client in done:
            if client.cancelled() or client.exception() is not None or client.result():
                logger.info("closed a plain-HTTP connection that carried more than one request")
                return
            await relay  # The client finished sending; let the response finish.
    finally:
        for task in (relay, client):
            task.cancel()
        await asyncio.gather(relay, client, return_exceptions=True)


async def handle(reader, writer, rules, resolver=socket.getaddrinfo):
    upstream = None
    any_host = "*" in rules
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
        if len(head) > MAX_HEAD:
            return
        lines = head.decode("latin-1").split("\r\n")
        target = parse_target(lines[0])
        if not target:
            denied(writer, "unsupported proxy request", any_host)
            return
        method, host, port, path = target
        headers = [h for h in lines[1:] if h]
        length = 0
        if any_host and not 1 <= port <= 65535:
            logger.info("denied %s %s:%s", method, host, port)
            denied(writer, f"port {port} is not valid", any_host)
            return
        if not any_host and (port not in (80, 443) or not allowed(host, rules)):
            logger.info("denied %s %s:%s", method, host, port)
            denied(writer, f"{host} is not on the package registry allowlist")
            return
        if any_host and method != "CONNECT":
            length = body_length(headers)
            if length is None:
                denied(writer, "request bodies need a single Content-Length", any_host, "411 Length Required")
                return
        addresses = await asyncio.to_thread(public_addresses, host, resolver)
        if not addresses:
            logger.info("denied %s %s:%s (not public)", method, host, port)
            denied(writer, f"{host} does not resolve to a public address", any_host)
            return
        # The browser's copy must never reach this machine through one of its own global addresses (a VPS's public
        # IPv4, a laptop's global IPv6), where anything listening on all interfaces would answer.
        if any_host and any(await asyncio.to_thread(lambda: [is_local_address(a) for a in addresses])):
            logger.info("denied %s %s:%s (this computer)", method, host, port)
            denied(writer, f"{host} is this computer", any_host)
            return
        # Connect only to addresses that were checked: resolving the name again could return a private one.
        upstream_reader, upstream = await connect_checked(addresses, port)
        refusal = connection_refusal(upstream, host) if any_host else None
        if refusal:
            logger.info("denied %s %s:%s (%s)", method, host, port, refusal)
            denied(writer, refusal, any_host)
            return
        if method == "CONNECT":
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
        else:
            forwarded = [h for h in headers if not h.lower().startswith(("proxy-", "connection:", "keep-alive:"))]
            upstream.write(("\r\n".join([f"{method} {path} HTTP/1.1", *forwarded, "Connection: close"]) + "\r\n\r\n").encode("latin-1"))
            await upstream.drain()
        logger.info("allowed %s %s:%s", method, host, port)
        if any_host and method != "CONNECT":
            await one_request(reader, writer, upstream_reader, upstream, length)
        else:
            # Sandboxes talk only to allowlisted registries, so their plain-HTTP connections are piped both ways.
            await asyncio.gather(pipe(reader, upstream), pipe(upstream_reader, writer))
    except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, UnicodeDecodeError):
        pass
    finally:
        for stream in (writer, upstream):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass


async def serve(host="0.0.0.0", port=3128):
    rules = allowlist()
    server = await asyncio.start_server(lambda r, w: handle(r, w, rules), host, port, limit=MAX_HEAD)
    logger.info("Egress proxy on %s:%s allowing %s", host, port, ", ".join(rules))
    async with server:
        await server.serve_forever()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(serve(host=os.getenv("LEO_EGRESS_HOST", "0.0.0.0"), port=int(os.getenv("LEO_EGRESS_PORT", "3128"))))


if __name__ == "__main__":
    main()
