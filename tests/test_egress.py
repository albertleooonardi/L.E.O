"""Egress proxy: the allowlist mode for sandboxes and the "*" (any public host) mode for the agent's browser."""
import asyncio
import ipaddress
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
    def __init__(self, extra=None):
        self.data = b''
        self.closed = False
        self.extra = extra or {}

    def write(self, value):
        self.data += value

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    def get_extra_info(self, name, default=None):
        return self.extra.get(name, default)


def client(request, eof=True):
    reader = asyncio.StreamReader()
    reader.feed_data(request)
    if eof:
        reader.feed_eof()
    return reader


class Upstream:
    """Stands in for asyncio.open_connection and records where the proxy connects."""

    def __init__(self):
        self.calls, self.writers = [], []
        self.response = b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok'
        self.keep_open = False  # A hostile upstream that ignores "Connection: close".
        self.refuse = set()  # Addresses that fail to connect.
        self.sockname = None  # Local end of the connection; defaults to a LAN address.

    def __eq__(self, other):
        return self.calls == other

    def __getitem__(self, index):
        return self.calls[index]

    async def open_connection(self, host, port, **kwargs):
        self.calls.append((host, port))
        if host in self.refuse:
            raise ConnectionRefusedError(host)
        reader = asyncio.StreamReader()
        reader.feed_data(self.response)
        if not self.keep_open:
            reader.feed_eof()
        writer = Writer({'sockname': self.sockname or ('192.168.1.55', 50000), 'peername': (host, port)})
        self.writers.append(writer)
        return reader, writer


@pytest.fixture
def upstream(monkeypatch):
    fake = Upstream()
    monkeypatch.setattr(egress.asyncio, 'open_connection', fake.open_connection)
    return fake


def own_addresses():
    """This machine's non-loopback addresses (LAN IPv4, global IPv6, ...)."""
    found = set()
    try:
        found.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None))
    except OSError:
        pass
    for family, probe in ((socket.AF_INET, '192.0.2.1'), (socket.AF_INET6, '2001:db8::1')):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))  # UDP connect sends nothing; it only picks a source address.
                found.add(s.getsockname()[0])
        except OSError:
            pass
    return sorted(a for a in found if not ipaddress.ip_address(a.split('%')[0]).is_loopback
                  and not ipaddress.ip_address(a.split('%')[0]).is_link_local)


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
    # Python before 3.12.11 prints an IPv4-mapped address as '::ffff:808:808', later ones as '::ffff:8.8.8.8'.
    assert [ipaddress.ip_address(a) for a in tools.public_addresses('::ffff:8.8.8.8', resolver_for({}))] \
        == [ipaddress.ip_address('::ffff:8.8.8.8')]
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
    sent = upstream.writers[0].data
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
    monkeypatch.setattr(egress.logging, 'basicConfig', lambda **kwargs: None)
    monkeypatch.delenv('LEO_EGRESS_HOST', raising=False)
    monkeypatch.delenv('LEO_EGRESS_PORT', raising=False)
    egress.main()
    monkeypatch.setenv('LEO_EGRESS_HOST', '127.0.0.1')
    monkeypatch.setenv('LEO_EGRESS_PORT', '3199')
    egress.main()
    assert seen == [('0.0.0.0', 3128), ('127.0.0.1', 3199)]


# -- this computer's own addresses ("*" mode) -----------------------------------------

def test_is_local_address():
    assert egress.is_local_address('127.0.0.1') and egress.is_local_address('::1')
    assert egress.is_local_address('::ffff:127.0.0.1')
    assert not egress.is_local_address('192.0.2.1') and not egress.is_local_address('2001:db8::1')
    assert not egress.is_local_address(PUBLIC)


async def test_star_mode_refuses_an_address_this_computer_owns(monkeypatch, upstream):
    # Stand in for a VPS whose public address passes public_addresses: loopback always binds.
    monkeypatch.setattr(egress, 'public_addresses', lambda host, resolver: ['127.0.0.1'])
    writer = Writer()
    await egress.handle(client(b'CONNECT vps.example:7000 HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'L.E.O. browser: vps.example is this computer' in writer.data
    assert upstream == []


@pytest.mark.parametrize('own', own_addresses() or [pytest.param(None, marks=pytest.mark.skip('no non-loopback address'))])
async def test_star_mode_refuses_this_computers_non_loopback_addresses(own, monkeypatch, upstream):
    assert egress.is_local_address(own)
    monkeypatch.setattr(egress, 'public_addresses', lambda host, resolver: [own])
    for request in (b'CONNECT self.example:5000 HTTP/1.1\r\n\r\n', b'GET http://self.example:7000/ HTTP/1.1\r\nHost: self.example\r\n\r\n'):
        writer = Writer()
        await egress.handle(client(request), writer, ['*'], resolver_for({}))
        assert writer.data.startswith(b'HTTP/1.1 403') and b'self.example is this computer' in writer.data
    assert upstream == []


GLOBAL_OWN = [a for a in own_addresses() if ipaddress.ip_address(a).is_global]


@pytest.mark.parametrize('own', GLOBAL_OWN or [pytest.param(None, marks=pytest.mark.skip('no global address on this machine'))])
async def test_star_mode_refuses_this_computers_global_address_literal(own, upstream):
    writer = Writer()
    target = f'[{own}]' if ':' in own else own
    await egress.handle(client(f'CONNECT {target}:7000 HTTP/1.1\r\n\r\n'.encode()), writer, ['*'], socket.getaddrinfo)
    assert writer.data.startswith(b'HTTP/1.1 403') and b'is this computer' in writer.data
    assert upstream == []


async def test_star_mode_refuses_a_connection_that_reached_this_computer(upstream):
    upstream.sockname = (PUBLIC, 50000)  # Local end equals the peer: the connection looped back to this machine.
    writer = Writer()
    await egress.handle(client(b'CONNECT example.com:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b'example.com is this computer' in writer.data
    assert upstream.writers[0].closed and upstream.writers[0].data == b''


async def test_allowlist_mode_skips_the_this_computer_checks(upstream):
    upstream.sockname = (PUBLIC, 50000)
    writer = Writer()
    await egress.handle(client(b'CONNECT pypi.org:443 HTTP/1.1\r\n\r\n'), writer, ['pypi.org'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 200')


# -- plain HTTP carries one request ("*" mode) ------------------------------------------

async def test_pipelined_second_request_never_reaches_the_first_upstream(upstream):
    upstream.keep_open = True
    first = b'GET http://evil.example/ HTTP/1.1\r\nHost: evil.example\r\n\r\n'
    second = b'GET http://bank.example/account HTTP/1.1\r\nHost: bank.example\r\nCookie: session=secret\r\n\r\n'
    writer = Writer()
    await asyncio.wait_for(egress.handle(client(first + second, eof=False), writer, ['*'], resolver_for({})), 5)
    sent = upstream.writers[0].data
    assert sent.startswith(b'GET / HTTP/1.1\r\nHost: evil.example\r\n')
    assert b'bank.example' not in sent and b'secret' not in sent
    assert writer.closed and upstream.writers[0].closed
    assert len(upstream.calls) == 1


async def test_second_request_after_the_response_closes_both_sides(upstream):
    upstream.keep_open = True
    reader = client(b'GET http://evil.example/ HTTP/1.1\r\nHost: evil.example\r\n\r\n', eof=False)
    writer = Writer()
    task = asyncio.ensure_future(egress.handle(reader, writer, ['*'], resolver_for({})))
    for _ in range(50):
        if writer.data.endswith(b'ok'):
            break
        await asyncio.sleep(0.01)
    assert writer.data.endswith(b'ok') and not task.done()
    reader.feed_data(b'GET http://bank.example/ HTTP/1.1\r\nHost: bank.example\r\n\r\n')
    await asyncio.wait_for(task, 5)
    assert b'bank.example' not in upstream.writers[0].data
    assert writer.closed and upstream.writers[0].closed


@pytest.mark.parametrize('body', [b'a=1&b=2', b'x' * 200_000])
async def test_content_length_body_is_relayed_in_full(body, upstream):
    head = b'POST http://example.com/form HTTP/1.1\r\nHost: example.com\r\nContent-Length: %d\r\n\r\n' % len(body)
    writer = Writer()
    await asyncio.wait_for(egress.handle(client(head + body), writer, ['*'], resolver_for({})), 5)
    sent = upstream.writers[0].data
    assert sent.endswith(b'Connection: close\r\n\r\n' + body)
    assert writer.data.endswith(b'ok')


async def test_bytes_after_the_body_close_the_connection(upstream):
    upstream.keep_open = True
    request = b'POST http://example.com/ HTTP/1.1\r\nHost: example.com\r\nContent-Length: 3\r\n\r\nabcGET http://bank.example/ HTTP/1.1\r\n\r\n'
    writer = Writer()
    await asyncio.wait_for(egress.handle(client(request, eof=False), writer, ['*'], resolver_for({})), 5)
    assert upstream.writers[0].data.endswith(b'\r\n\r\nabc') and writer.closed and upstream.writers[0].closed


@pytest.mark.parametrize('headers', [
    b'Transfer-Encoding: chunked\r\n', b'Transfer-Encoding: gzip, chunked\r\n', b'Content-Length: 3\r\nContent-Length: 4\r\n',
    b'Content-Length: 3, 4\r\n', b'Content-Length: -1\r\n', b'Content-Length: 3\r\n x: folded\r\n', b'Content-Length : 3\r\n',
])
async def test_star_mode_refuses_unbounded_request_bodies(headers, upstream):
    writer = Writer()
    await egress.handle(client(b'POST http://example.com/ HTTP/1.1\r\nHost: example.com\r\n' + headers + b'\r\nabc'), writer, ['*'], resolver_for({}))
    assert writer.data.startswith(b'HTTP/1.1 411 Length Required') and b'L.E.O. browser:' in writer.data
    assert upstream == []


async def test_allowlist_mode_still_pipes_plain_http_both_ways(upstream):
    request = b'POST http://pypi.org/x HTTP/1.1\r\nHost: pypi.org\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n'
    writer = Writer()
    await asyncio.wait_for(egress.handle(client(request), writer, ['pypi.org'], resolver_for({})), 5)
    assert upstream.writers[0].data.endswith(b'Connection: close\r\n\r\n3\r\nabc\r\n0\r\n\r\n')


# -- fallback, scoped literals, numeric spellings, byte lengths ------------------------

async def test_falls_back_to_the_next_checked_address_only(upstream):
    upstream.refuse = {'93.184.216.1'}
    resolve = resolver_for({'example.com': ['93.184.216.1', '93.184.216.2']})
    writer = Writer()
    await egress.handle(client(b'CONNECT example.com:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolve)
    assert upstream.calls == [('93.184.216.1', 443), ('93.184.216.2', 443)]
    assert writer.data.startswith(b'HTTP/1.1 200')


async def test_no_response_when_every_checked_address_fails(upstream):
    upstream.refuse = {'93.184.216.1', '93.184.216.2'}
    resolve = resolver_for({'example.com': ['93.184.216.1', '93.184.216.2']})
    writer = Writer()
    await egress.handle(client(b'CONNECT example.com:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolve)
    assert upstream.calls == [('93.184.216.1', 443), ('93.184.216.2', 443)] and writer.data == b'' and writer.closed


@pytest.mark.parametrize('spelling', ['2130706433', '0x7f.1', '017700000001', '127.1', '0', '0x7f000001', '127.0.1'])
def test_numeric_ipv4_spellings_are_refused_with_the_real_resolver(spelling):
    assert tools.public_addresses(spelling, socket.getaddrinfo) == []


async def test_scoped_ipv6_literal_is_refused(upstream):
    for target in (b'[fe80::1%25en0]', b'[fe80::1%en0]', b'[::1%lo0]'):
        writer = Writer()
        await egress.handle(client(b'CONNECT ' + target + b':80 HTTP/1.1\r\n\r\n'), writer, ['*'], socket.getaddrinfo)
        assert writer.data.startswith(b'HTTP/1.1 403') and b'does not resolve to a public address' in writer.data
    assert tools.public_addresses('2606:4700:4700::1111%en0', resolver_for({})) == ['2606:4700:4700::1111']
    assert upstream == []


def test_denied_content_length_counts_utf8_bytes():
    writer = Writer()
    egress.denied(writer, 'caf\xe9.example is this computer', any_host=True)
    head, _, body = writer.data.partition(b'\r\n\r\n')
    assert int(head.split(b'Content-Length: ')[1].split(b'\r\n')[0]) == len(body)


# -- IPv6 LAN neighbours ("*" mode) --------------------------------------------------------

LAN_V6 = '2606:4700:10::abcd'  # The connection's local end; the LAN is 2606:4700:10::/64.


@pytest.mark.parametrize('proxy_request', [b'CONNECT nas.example:443 HTTP/1.1\r\n\r\n', b'GET http://nas.example/ HTTP/1.1\r\nHost: nas.example\r\n\r\n'])
@pytest.mark.parametrize('neighbour', ['2606:4700:10::1', '2606:4700:10::ffff:1234', '2606:4700:10:0:1c4f:d851:4f72:5df9'])
async def test_star_mode_refuses_an_ipv6_peer_in_the_same_64(proxy_request, neighbour, upstream):
    upstream.sockname = (LAN_V6, 50000, 0, 0)
    writer = Writer()
    await egress.handle(client(proxy_request), writer, ['*'], resolver_for({'nas.example': neighbour}))
    assert writer.data.startswith(b'HTTP/1.1 403') and b"L.E.O. browser: nas.example is on this computer's local network" in writer.data
    assert b'200 Connection Established' not in writer.data
    assert upstream.writers[0].data == b'' and upstream.writers[0].closed


async def test_same_64_check_runs_on_fallback_connections(upstream):
    upstream.sockname = (LAN_V6, 50000, 0, 0)
    upstream.refuse = {'2606:4700:20::1'}
    resolve = resolver_for({'nas.example': ['2606:4700:20::1', '2606:4700:10::1']})
    writer = Writer()
    await egress.handle(client(b'CONNECT nas.example:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolve)
    assert upstream.calls == [('2606:4700:20::1', 443), ('2606:4700:10::1', 443)]
    assert b"is on this computer's local network" in writer.data and upstream.writers[0].data == b''


@pytest.mark.parametrize('peer', ['2606:4700:11::1', '2606:4700:10:1::1', '2a00:1450:4001::200e'])
async def test_star_mode_allows_an_ipv6_peer_in_another_64(peer, upstream):
    upstream.sockname = (LAN_V6, 50000, 0, 0)
    writer = Writer()
    await egress.handle(client(b'CONNECT far.example:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({'far.example': peer}))
    assert writer.data.startswith(b'HTTP/1.1 200 Connection Established')


@pytest.mark.parametrize('local, peer', [
    ('93.184.216.1', '93.184.216.34'),                    # IPv4 neighbours are not judged by prefix.
    ('::ffff:192.168.1.55', '::ffff:93.184.216.34'),      # IPv4-mapped ends share ::ffff:0:0/64 but are IPv4.
])
async def test_ipv4_connections_are_unaffected_by_the_64_check(local, peer, upstream):
    upstream.sockname = (local, 50000)
    writer = Writer()
    await egress.handle(client(b'CONNECT site.example:443 HTTP/1.1\r\n\r\n'), writer, ['*'], resolver_for({'site.example': peer}))
    assert writer.data.startswith(b'HTTP/1.1 200 Connection Established')


def test_connection_refusal_fails_closed_without_socket_names():
    assert egress.connection_refusal(Writer({}), 'x.example') == 'x.example is this computer'
    assert egress.connection_refusal(Writer({'sockname': (LAN_V6, 1, 0, 0), 'peername': ('2606:4700:99::1', 443, 0, 0)}), 'x') is None


async def test_allowlist_mode_skips_the_64_check(upstream):
    upstream.sockname = (LAN_V6, 50000, 0, 0)
    writer = Writer()
    await egress.handle(client(b'CONNECT pypi.org:443 HTTP/1.1\r\n\r\n'), writer, ['pypi.org'], resolver_for({'pypi.org': '2606:4700:10::1'}))
    assert writer.data.startswith(b'HTTP/1.1 200')
