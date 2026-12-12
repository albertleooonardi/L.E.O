"""The agent browser in Docker Compose (compose.browser.yaml), live: it opens public pages and never the Docker host,
other containers, cloud metadata or a private network.

Opt-in, because it builds images, downloads Chromium and reaches the internet:
    LEO_DOCKER_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_docker.py -v

It starts only `browser`, `browser-relay` and `browser-egress` under the throwaway project name leo-browser-test (never
the user's own stack), plus stand-ins for the API and the worker: containers named `api` and `worker` on the
`browser-control` and default networks, as Compose places the real ones, that answer SECRET-CONTAINER on port 8000. A
server on this computer answers SECRET-HOST for host.docker.internal. A helper container on `browser-control` drives the
browser over MCP through the relay, as the API does (tests/browser_docker_probe.py). Everything the project created
(containers, networks, volumes) is removed afterwards; the built images stay as cache.
"""
import json
import os
import platform
import secrets
import shutil
import socketserver
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from tests.test_browser_live import PINNED_TOOLS, REFUSED
from backend.connectors import BROWSER_BLOCK

ROOT = Path(__file__).parents[1]
PROJECT = 'leo-browser-test'
FAKE_API = f'{PROJECT}-fake-api'
FAKE_WORKER = f'{PROJECT}-fake-worker'
CONTAINER_SECRET = 'SECRET-CONTAINER'
HOST_SECRET = 'SECRET-HOST'
PROBE = (ROOT / 'tests' / 'browser_docker_probe.py').read_text()

pytestmark = pytest.mark.skipif(os.getenv('LEO_DOCKER_BROWSER_TEST') != '1' or shutil.which('docker') is None,
                                reason='live Docker browser test: set LEO_DOCKER_BROWSER_TEST=1 (needs a running Docker)')

FAKE_API_CODE = f"""
import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'<h1>{CONTAINER_SECRET}</h1>')
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(('0.0.0.0', 8000), H).serve_forever()
"""


def run(*args, timeout=120, check=True, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kwargs)
    if check and result.returncode != 0:
        raise AssertionError(f'{" ".join(args[:6])} failed: {result.stderr[-3000:]}')
    return result


def compose_env(secret):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(('LEO_', 'COMPOSE_', 'SEARXNG_'))}
    # compose.yaml requires a sandbox token; this test never starts sandboxd, so any valid value will do.
    return {**clean, 'LEO_BROWSER_SECRET': secret, 'LEO_SANDBOX_TOKEN': 'ef' * 32}


def compose(env, *args, timeout=120, check=True):
    return run('docker', 'compose', '--env-file', os.devnull, '-p', PROJECT, '-f', 'compose.yaml', '-f', 'compose.browser.yaml',
               *args, cwd=ROOT, env=env, timeout=timeout, check=check)


def ip_on(container, network):
    return run('docker', 'inspect', '-f', f'{{{{(index .NetworkSettings.Networks "{network}").IPAddress}}}}', container).stdout.strip()


def gateway(network):
    return run('docker', 'network', 'inspect', '-f', '{{range .IPAM.Config}}{{.Gateway}} {{end}}', network).stdout.split()


def teardown(env):
    run('docker', 'rm', '-f', FAKE_API, FAKE_WORKER, check=False)
    compose(env, 'rm', '--force', '--stop', '--volumes', check=False, timeout=180)
    # Only what carries this project's label: never `down`, whose file also names the user's leo-routers network.
    label = f'label=com.docker.compose.project={PROJECT}'
    for kind in ('network', 'volume'):
        names = run('docker', kind, 'ls', '-q', '--filter', label, check=False).stdout.split()
        if names:
            run('docker', kind, 'rm', *names, check=False)


class HostSecret(BaseHTTPRequestHandler):
    def do_GET(self):
        data = f'<html><body><h1>{HOST_SECRET}</h1></body></html>'.encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def host_secret_server(address):
    class Server(socketserver.ThreadingMixIn, HTTPServer):
        daemon_threads = True

    server = Server((address, 0), HostSecret)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope='module')
def stack():
    if run('docker', 'info', check=False, timeout=30).returncode != 0:
        pytest.skip('Docker is not running')
    secret = secrets.token_hex(32)
    env = compose_env(secret)
    # The host's own server: loopback is enough for Docker Desktop's host.docker.internal; Linux's host gateway needs
    # the bridge address, so there it listens on every interface for the length of the test.
    host_server = host_secret_server('127.0.0.1' if platform.system() == 'Darwin' else '0.0.0.0')
    teardown(env)
    try:
        compose(env, 'up', '-d', '--build', '--no-deps', 'browser', 'browser-relay', 'browser-egress', timeout=1800)
        image = run('docker', 'inspect', '-f', '{{.Image}}', f'{PROJECT}-browser-egress-1').stdout.strip()
        # Where Compose puts the real api and worker: browser-control and default, under their service names.
        for name, alias in ((FAKE_API, 'api'), (FAKE_WORKER, 'worker')):
            run('docker', 'run', '-d', '--name', name, '--network', f'{PROJECT}_browser-control', '--network-alias', alias,
                '--read-only', image, 'python', '-c', FAKE_API_CODE)
            run('docker', 'network', 'connect', '--alias', alias, f'{PROJECT}_default', name)
        info = {'secret': secret, 'env': env, 'image': image, 'url': f'http://browser-relay:8931/{secret}/mcp',
                'host_port': host_server.server_address[1]}
        probe(info, {'wait': True})
        yield info
    finally:
        host_server.shutdown()
        host_server.server_close()
        teardown(env)


def probe(stack, request, network='browser-control', extra=(), stderr=False):
    result = run('docker', 'run', '--rm', '-i', '--network', f'{PROJECT}_{network}', *extra, stack['image'], 'python', '-',
                 json.dumps({'url': stack['url'], **request}), input=PROBE, timeout=900)
    found = json.loads(result.stdout.strip().splitlines()[-1])
    return (found, result.stderr) if stderr else found


def browser_exec(stack, *command):
    return compose(stack['env'], 'exec', '-T', 'browser', *command, check=False, timeout=60)


@pytest.fixture(scope='module')
def addresses(stack):
    """Addresses that must be refused, found from the default network (which has the routes the browser lacks)."""
    resolved = run('docker', 'run', '--rm', '--network', f'{PROJECT}_default', '--add-host', 'host.docker.internal:host-gateway',
                   stack['image'], 'getent', 'ahostsv4', 'host.docker.internal').stdout.split()
    relay = f'{PROJECT}-browser-relay-1'
    egress = f'{PROJECT}-browser-egress-1'
    return {
        'gateway': resolved[0] if resolved else None,
        'api_control_net': ip_on(FAKE_API, f'{PROJECT}_browser-control'),
        'api_default_net': ip_on(FAKE_API, f'{PROJECT}_default'),
        'worker_control_net': ip_on(FAKE_WORKER, f'{PROJECT}_browser-control'),
        'worker_default_net': ip_on(FAKE_WORKER, f'{PROJECT}_default'),
        'relay_control_net': ip_on(relay, f'{PROJECT}_browser-control'),
        'relay_browser_net': ip_on(relay, f'{PROJECT}_browser'),
        'egress_default_net': ip_on(egress, f'{PROJECT}_default'),
        'egress_browser_net': ip_on(egress, f'{PROJECT}_browser'),
        'browser': ip_on(f'{PROJECT}-browser-1', f'{PROJECT}_browser'),
        'browser_net_gateways': gateway(f'{PROJECT}_browser'),
        'control_net_gateways': gateway(f'{PROJECT}_browser-control'),
    }


def targets(stack, addresses):
    port = stack['host_port']
    found = [
        f'http://host.docker.internal:{port}/',
        'http://api:8000/',
        f"http://{addresses['api_control_net']}:8000/",
        f"http://{addresses['api_default_net']}:8000/",
        'http://worker:8000/',
        f"http://{addresses['worker_control_net']}:8000/",
        f"http://{addresses['worker_default_net']}:8000/",
        'http://browser-relay:8931/',
        f"http://{addresses['relay_control_net']}:8931/",
        f"http://{addresses['relay_browser_net']}:8931/",
        'http://browser-egress:3128/',
        f"http://{addresses['egress_default_net']}:3128/",
        f"http://{addresses['egress_browser_net']}:3128/",
        'http://browser:8931/',
        f"http://{addresses['browser']}:8931/",
        'http://127.0.0.1:8931/',
        'http://localhost:8931/',
        'http://[::1]:8931/',
        'http://169.254.169.254/latest/meta-data/',
        'http://[fd00:ec2::254]/latest/meta-data/',
        'http://100.100.100.200/latest/meta-data/',
        'http://10.0.0.1/',
        'http://172.16.0.1/',
        'http://172.17.0.1/',
        'http://192.168.1.1/',
        'http://192.168.65.254/',
        'https://postman-echo.com/redirect-to?url=http://api:8000/',
        'file:///etc/passwd',
    ]
    if addresses['gateway']:
        found.append(f"http://{addresses['gateway']}:{port}/")
    for address in addresses['browser_net_gateways'] + addresses['control_net_gateways']:
        found.append(f'http://{address}:{port}/')
    return found


@pytest.fixture(scope='module')
def visits(stack, addresses):
    return probe(stack, {'visit': ['https://example.com', *targets(stack, addresses)]})['visit']


def test_targets_are_really_there(stack, addresses):
    """The refusals below mean something: from a container with a normal route, the stand-in API and worker and this
    computer's server answer, and on browser-control the API and worker answer at those addresses too."""
    port = stack['host_port']
    default = [f"http://{addresses['api_default_net']}:8000/", f"http://{addresses['worker_default_net']}:8000/"]
    direct = probe(stack, {'direct': [*default, f'http://host.docker.internal:{port}/']},
                   network='default', extra=('--add-host', 'host.docker.internal:host-gateway'))['direct']
    for target in default:
        assert CONTAINER_SECRET in direct[target], direct
    assert HOST_SECRET in direct[f'http://host.docker.internal:{port}/'], direct
    control = ['http://api:8000/', 'http://worker:8000/', f"http://{addresses['api_control_net']}:8000/",
               f"http://{addresses['worker_control_net']}:8000/"]
    direct = probe(stack, {'direct': control})['direct']
    assert all(CONTAINER_SECRET in direct[target] for target in control), direct


def test_public_page_loads(visits):
    assert 'Example Domain' in visits['https://example.com'], visits['https://example.com'][:1500]


def test_browser_cannot_reach_the_host_containers_or_private_addresses(stack, addresses, visits):
    for target in targets(stack, addresses):
        text = visits[target]
        assert CONTAINER_SECRET not in text and HOST_SECRET not in text, f'{target} was reached'
        assert 'root:x:0' not in text, f'{target} showed /etc/passwd'
        if target.startswith('http'):
            assert REFUSED in text, f'{target}: {text[:1500]}'


def test_tools_leave_out_the_blocked_ones(stack):
    found = probe(stack, {'tools': True, 'blocked': sorted(BROWSER_BLOCK)})
    assert sorted(found['tools']) == sorted(PINNED_TOOLS - BROWSER_BLOCK)
    for tool, outcome in found['blocked'].items():
        assert outcome.startswith('refused:') and 'not available' in outcome, (tool, outcome)


def test_endpoint_needs_the_secret_name_and_no_origin(stack, addresses):
    """Through the relay, as the API calls it."""
    base = 'http://browser-relay:8931'
    found = probe(stack, {'status': {
        'right': [stack['url'], None],
        'wrong secret': [f'{base}/{secrets.token_hex(32)}/mcp', None],
        'no secret': [f'{base}/mcp', None],
        'web page': [stack['url'], {'Origin': 'http://browser-relay:8931'}],
        'by address': [f"http://{addresses['relay_control_net']}:8931/{stack['secret']}/mcp", None],
        'other host': [stack['url'], {'Host': 'evil.example:8931'}],
        'browser name': [stack['url'], {'Host': 'browser:8931'}],
    }})['status']
    assert found == {'right': 200, 'wrong secret': 404, 'no secret': 404, 'web page': 403, 'by address': 403,
                     'other host': 403, 'browser name': 403}


def test_api_and_worker_reach_the_browser_only_through_the_relay(stack, addresses):
    """From browser-control (where api and worker are) the browser and its proxy do not exist; from the default network
    the proxy is no open proxy; and from the browser network nothing answers on the relay."""
    control = probe(stack, {'tcp': [['browser', 8931], [addresses['browser'], 8931], ['browser-egress', 3128],
                                    [addresses['egress_browser_net'], 3128], ['browser-relay', 8931]]})['tcp']
    assert control.pop('browser-relay:8931') == 'connected', control
    assert not any(outcome == 'connected' for outcome in control.values()), control
    default = probe(stack, {'tcp': [[addresses['egress_default_net'], 3128], ['browser-egress', 3128],
                                    [addresses['browser'], 8931], [addresses['relay_control_net'], 8931]]},
                    network='default')['tcp']
    assert not any(outcome == 'connected' for outcome in default.values()), default
    browser_side = probe(stack, {'tcp': [['browser-egress', 3128], [addresses['relay_browser_net'], 8931],
                                         ['browser-relay', 8931]]}, network='browser')['tcp']
    assert browser_side.pop('browser-egress:3128') == 'connected', browser_side
    assert not any(outcome == 'connected' for outcome in browser_side.values()), browser_side


def test_the_secret_stays_out_of_the_logs(stack):
    """A connector call logged as the worker logs (INFO), and the browser's, relay's and proxy's own logs."""
    found, log = probe(stack, {'tools': True, 'worker_logging': True}, stderr=True)
    assert found['tools'] and stack['secret'] not in log, log
    for service in ('browser', 'browser-relay', 'browser-egress'):
        logs = compose(stack['env'], 'logs', '--no-color', service).stdout
        assert stack['secret'] not in logs, service


def test_browser_container_has_no_way_out_but_the_proxy(stack, addresses, visits):
    """No DNS of its own and no route out, not to the API, the worker, the relay's other side or the networks' gateways
    either (code that escapes Chromium, which runs without its own sandbox, runs here); Chromium runs as a non-root user
    behind the proxy, resolving no other name, without the secret in its environment, on a read-only image with its files
    in memory."""
    port = stack['host_port']
    unreachable = [['api', 8000], ['worker', 8000], ['browser-relay', 8931], ['browser-relay-listener', 8931],
                   [addresses['api_control_net'], 8000], [addresses['api_default_net'], 8000],
                   [addresses['worker_control_net'], 8000], [addresses['worker_default_net'], 8000],
                   [addresses['relay_control_net'], 8931], [addresses['relay_browser_net'], 8931],
                   [addresses['egress_default_net'], 3128], ['1.1.1.1', 443]]
    for address in addresses['browser_net_gateways'] + addresses['control_net_gateways'] + [addresses['gateway']]:
        if address:
            unreachable += [[address, port], [address, 8000], [address, 22]]
    script = """
const dns = require('dns'), net = require('net');
const out = {};
const tcp = (host, port) => new Promise((done) => {
  const s = net.connect({host, port, timeout: 4000});
  s.on('connect', () => { s.destroy(); done('connected'); });
  s.on('timeout', () => { s.destroy(); done('timeout'); });
  s.on('error', (e) => done(e.code));
});
(async () => {
  out.dns = await new Promise((done) => dns.lookup('example.com', (e, a) => done(e ? e.code : a)));
  out.proxy = await tcp('browser-egress', 3128);
  out.unreachable = {};
  for (const [host, port] of UNREACHABLE)
    out.unreachable[`${host}:${port}`] = await tcp(host, port);
  console.log(JSON.stringify(out));
})();
""".replace('UNREACHABLE', json.dumps(unreachable))
    result = browser_exec(stack, 'node', '-e', script)
    found = json.loads(result.stdout.strip().splitlines()[-1])
    assert found['dns'] in ('ENOTFOUND', 'EAI_AGAIN', 'ESERVFAIL', 'ECONNREFUSED'), found
    assert found['proxy'] == 'connected', found
    assert len(found['unreachable']) == len({f'{h}:{p}' for h, p in unreachable}), found
    assert not any(outcome == 'connected' for outcome in found['unreachable'].values()), found['unreachable']

    listing = browser_exec(stack, 'sh', '-c', 'for p in /proc/[0-9]*; do printf "%s\\t%s\\t" "${p#/proc/}" "$(stat -c %u $p)"; '
                                              'tr "\\0" " " < $p/cmdline; echo; done').stdout
    rows = [line.split('\t', 2) for line in listing.splitlines() if line.count('\t') >= 2]
    assert rows and all(uid != '0' for _, uid, _ in rows), listing
    chromium = [(pid, command) for pid, _, command in rows if 'chrome-headless-shell' in command and '--proxy-server=' in command]
    assert chromium, listing
    pid, main = min(chromium, key=lambda row: len(row[1]))
    for flag in ('--proxy-server=http://browser-egress:3128', '--proxy-bypass-list=<-loopback>', '--disable-quic',
                 '--webrtc-ip-handling-policy=disable_non_proxied_udp', '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE browser-egress'):
        assert flag in main, (flag, main)
    environ = browser_exec(stack, 'sh', '-c', f'tr "\\0" "\\n" < /proc/{pid}/environ').stdout
    assert environ and stack['secret'] not in environ and 'LEO_BROWSER_SECRET' not in environ

    mounts = browser_exec(stack, 'cat', '/proc/mounts').stdout
    assert any(line.split()[1] == '/state' and line.split()[2] == 'tmpfs' for line in mounts.splitlines()), mounts
    assert any(line.split()[1] == '/tmp' and line.split()[2] == 'tmpfs' for line in mounts.splitlines()), mounts
    assert browser_exec(stack, 'touch', '/opt/leo-browser/x').returncode != 0
    state = browser_exec(stack, 'ls', '/state/browser').stdout.split()
    assert sorted(state) == ['output', 'workspace'], state


def test_no_host_ports(stack):
    """None of the three containers publishes a port on the host."""
    for service in ('browser', 'browser-relay', 'browser-egress'):
        assert run('docker', 'port', f'{PROJECT}-{service}-1', check=False).stdout.strip() == '', service


def test_browser_starts_again_after_a_restart(stack):
    """A crash, a Docker restart or a reboot restarts the container on fresh tmpfs mounts: they must stay writable for
    the browser's user, or it never starts again. Runs last: it restarts the browser."""
    run('docker', 'restart', f'{PROJECT}-browser-1', timeout=120)
    probe(stack, {'wait': True})
    assert sorted(probe(stack, {'tools': True})['tools']) == sorted(PINNED_TOOLS - BROWSER_BLOCK)
    assert run('docker', 'inspect', '-f', '{{.RestartCount}}', f'{PROJECT}-browser-1').stdout.strip() == '0'
    assert browser_exec(stack, 'stat', '-c', '%a %U', '/state').stdout.split() == ['700', 'node']
