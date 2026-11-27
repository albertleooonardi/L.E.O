"""Egress proxy: the allowlist mode for sandboxes and the "*" (any public host) mode for the agent's browser."""
import asyncio
import socket

import pytest

from backend import egress, tools

PUBLIC = '93.184.216.34'


def resolver_for(table, default=PUBLIC):
    """A getaddrinfo stand-in: each host maps to one address or a list; unknown hosts get `default`."""
    def resolve(host, port):
        found = table.get(host, default)
        if found is None:
            raise socket.gaierror('not found')
        return [(socket.AF_INET6 if ':' in a else socket.AF_INET, 0, 0, '', (a, 0)) for a in ([found] if isinstance(found, str) else found)]
    return resolve


class Writer:
    def __init__(self):
        self.data = b''
        self.closed = False

    def write(self, value):
        self.data += value

    async def drain(self):
        pass

    def close(self):
        self.closed = True


def client(request):
    reader = asyncio.StreamReader()
    reader.feed_data(request)
    reader.feed_eof()
    return reader


@pytest.fixture
def upstream(monkeypatch):
    """Records where the proxy connects instead of opening a real socket."""
    calls = []

    async def open_connection(host, port, **kwargs):
        calls.append((host, port))
        reader = asyncio.StreamReader()
        reader.feed_data(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok')
        reader.feed_eof()
        writer = Writer()
        calls.append(writer)
        return reader, writer

    monkeypatch.setattr(egress.asyncio, 'open_connection', open_connection)
    return calls


# -- public_addresses ------------------------------------------------------------

def test_public_addresses_returns_every_resolved_address():
    resolve = resolver_for({'two.example': [PUBLIC, '2606:2800:220:1:248:1893:25c8:1946', PUBLIC]})
    assert tools.public_addresses('two.example', resolve) == [PUBLIC, '2606:2800:220:1:248:1893:25c8:1946']
    assert tools._public_host('two.example', resolve) is True


@pytest.mark.parametrize('literal', [
    '127.0.0.1', '127.1.2.3', '0.0.0.0', '10.0.0.5', '172.16.0.1', '192.168.1.1', '169.254.169.254', '100.64.0.1',
    '100.100.100.200', '192.0.0.192', '198.18.0.1', '224.0.0.1', '255.255.255.255',
    '::', '::1', 'fe80::1', 'fe80::1%en0', 'fd00:ec2::254', 'ff02::1',
    '::ffff:127.0.0.1', '::ffff:10.0.0.1', '::ffff:169.254.169.254',  # IPv4-mapped
    '::127.0.0.1', '::7f00:1', '::8.8.8.8',                           # IPv4-compatible (deprecated)
    '::ffff:0:7f00:1', '::ffff:0:808:808',                            # IPv4-translated
    '64:ff9b::7f00:1', '64:ff9b::a00:1', '64:ff9b:1::7f00:1',         # NAT64 to a private address
    '2002:7f00:1::', '2002:808:808::', '2001:0:4136:e378:8000:63bf:80ff:fffe',  # 6to4, Teredo
])
def test_public_addresses_refuses_non_public_ip_literals(literal):
    # The resolver says "public" for everything, so only the literal check can refuse these.
    assert tools.public_addresses(literal, resolver_for({})) == []
    assert tools._public_host(literal, resolver_for({})) is False


def test_public_addresses_accepts_public_ip_literals():
    assert tools.public_addresses('8.8.8.8', resolver_for({})) == ['8.8.8.8']
    assert tools.public_addresses('2606:4700:4700::1111', resolver_for({})) == ['2606:4700:4700::1111']
    assert tools.public_addresses('::ffff:8.8.8.8', resolver_for({})) == ['::ffff:8.8.8.8']
    assert tools.public_addresses('64:ff9b::808:808', resolver_for({})) == ['64:ff9b::808:808']


@pytest.mark.parametrize('answer', ['127.0.0.1', '::1', '::ffff:127.0.0.1', '::7f00:1', 'fe80::1%en0', '10.1.2.3',
                                    [PUBLIC, '127.0.0.1'], ['169.254.169.254', PUBLIC], [], None, 'not-an-ip'])
def test_public_addresses_refuses_hosts_with_any_non_public_address(answer):
    assert tools.public_addresses('host.example', resolver_for({'host.example': answer})) == []


def test_public_addresses_survives_resolver_errors():
    def bad(error):
        def resolve(host, port):
            raise error
        return resolve
    for error in (OSError('down'), UnicodeError('label too long'), ValueError('embedded null')):
        assert tools.public_addresses('host.example', bad(error)) == []
    assert tools.public_addresses('', resolver_for({})) == []


# -- "*" mode -----------------------------------------------------------------------

def test_star_allows_any_host_and_port():
    assert egress.allowed('example.com', ['*']) and egress.allowed('anything.at.all', ['*'])
    assert not egress.allowed('example.com', ['pypi.org'])


@pytest.mark.parametrize('request_line', [
    b'CONNECT 127.0.0.1:8000 HTTP/1.1', b'CONNECT localhost:80 HTTP/1.1', b'CONNECT 10.0.0.5:443 HTTP/1.1',
    b'CONNECT [::1]:8000 HTTP/1.1', b'CONNECT [::ffff:127.0.0.1]:443 HTTP/1.1', b'CONNECT 169.254.169.254:80 HTTP/1.1',
    b'CONNECT 0.0.0.0:8000 HTTP/1.1', b'CONNECT router.lan:80 HTTP/1.1',
    b'GET http://127.0.0.1:8000/api/chats HTTP/1.1', b'GET http://localhost/ HTTP/1.1',
    b'GET http://[::1]:8000/ HTTP/1.1', b'GET http://169.254.169.254/latest/meta-data/ HTTP/1.1',
])
async def test_star_mode_refuses_private_and_loopback(request_line, upstream):
    resolve = resolver_for({'localhost': ['127.0.0.1', '::1'], 'router.lan': '192.168.1.1'})
    writer = Writer()
    await egress.handle(client(request_line + b'\r\nHost: x\r\n\r\n'), writer, ['*'], resolve)
    assert writer.data.startswith(b'HTTP/1.1 403')
    assert b'L.E.O. browser:' in writer.data and b"The agent's browser can only open public web addresses." in writer.data
    assert b'package registr' not in writer.data
    assert upstream == []


async def test_rebinding_host_is_refused(upstream):
    writer = Writer()
    resolve = resolver_for({'rebind.example': [PUBLIC, '127.0.0.1']})
    await egress.handle(client(b'CONNECT rebind.example:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolve)
    assert writer.data.startswith(b'HTTP/1.1 403') and b'rebind.example does not resolve to a public address' in writer.data
    assert upstream == []


async def test_connects_to_the_checked_address(upstream):
    writer = Writer()
    resolve = resolver_for({'example.com': PUBLIC})
    await egress.handle(client(b'CONNECT example.com:8443 HTTP/1.1\r\nHost: example.com:8443\r\n\r\n'), writer, ['*'], resolve)
    assert writer.data.startswith(b'HTTP/1.1 200 Connection Established')
    assert upstream[0] == (PUBLIC, 8443)


async def test_plain_http_connects_to_the_checked_address_and_keeps_the_host_header(upstream):
    writer = Writer()
    resolve = resolver_for({'example.com': PUBLIC})
    request = b'GET http://example.com/page?q=1 HTTP/1.1\r\nHost: example.com\r\nProxy-Authorization: x\r\nConnection: keep-alive\r\n\r\n'
    await egress.handle(client(request), writer, ['*'], resolve)
    assert upstream[0] == (PUBLIC, 80)
    sent = upstream[1].data
    assert sent.startswith(b'GET /page?q=1 HTTP/1.1\r\n') and b'Host: example.com\r\n' in sent
    assert b'Proxy-Authorization' not in sent and b'keep-alive' not in sent and sent.endswith(b'Connection: close\r\n\r\n')
    assert writer.data.endswith(b'ok')


async def test_star_mode_refuses_unsupported_requests_with_browser_text(upstream):
    writer = Writer()
    await egress.handle(client(b'GET /relative HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'L.E.O. browser: unsupported proxy request' in writer.data


@pytest.mark.parametrize('target', [b'example.com:0', b'example.com:65536', b'example.com:\xb2'])
async def test_star_mode_refuses_bad_ports(target, upstream):
    writer = Writer()
    await egress.handle(client(b'CONNECT ' + target + b' HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'L.E.O. browser:' in writer.data
    assert upstream == []


# -- allowlist mode -------------------------------------------------------------------

async def test_allowlist_mode_still_limits_ports(upstream):
    writer = Writer()
    await egress.handle(client(b'CONNECT pypi.org:8443 HTTP/1.1\r\n\r\n'), writer, ['pypi.org'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'L.E.O. sandbox:' in writer.data and b'allowlist' in writer.data
    assert upstream == []


async def test_allowlist_mode_connects_to_the_checked_address(upstream):
    writer = Writer()
    await egress.handle(client(b'CONNECT pypi.org:443 HTTP/1.1\r\n\r\n'), writer, ['pypi.org'], resolver_for({'pypi.org': '151.101.0.223'}))
    assert writer.data.startswith(b'HTTP/1.1 200') and upstream[0] == ('151.101.0.223', 443)


async def test_allowlist_mode_refuses_private_resolution_with_sandbox_text(upstream):
    writer = Writer()
    await egress.handle(client(b'CONNECT pypi.org:443 HTTP/1.1\r\n\r\n'), writer, ['pypi.org'], resolver_for({'pypi.org': '10.0.0.1'}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'L.E.O. sandbox: pypi.org does not resolve to a public address' in writer.data
    assert upstream == []


# -- entry point ----------------------------------------------------------------------

def test_main_binds_host_and_port_from_the_environment(monkeypatch):
    seen = []

    async def serve(host, port):
        seen.append((host, port))

    monkeypatch.setattr(egress, 'serve', serve)
    monkeypatch.delenv('LEO_EGRESS_HOST', raising=False)
    monkeypatch.delenv('LEO_EGRESS_PORT', raising=False)
    egress.main()
    monkeypatch.setenv('LEO_EGRESS_HOST', '127.0.0.1')
    monkeypatch.setenv('LEO_EGRESS_PORT', '3199')
    egress.main()
    assert seen == [('0.0.0.0', 3128), ('127.0.0.1', 3199)]
