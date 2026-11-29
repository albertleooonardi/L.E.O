"""The Compose files as Docker reads them (`docker compose config`, which needs no running daemon): search on by default,
and the agent browser only with compose.browser.yaml, only on its internal network, and only with a secret.

Skipped when the docker CLI is not installed.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SECRET = 'ab' * 32
MISSING = 'set LEO_BROWSER_SECRET in .env to enable the agent browser'

pytestmark = pytest.mark.skipif(shutil.which('docker') is None, reason='docker CLI not installed')


def compose(*files, env=None, env_file_text=''):
    """`docker compose config --format json` for these files, ignoring the developer's own .env and COMPOSE_* settings."""
    with tempfile.TemporaryDirectory() as folder:
        env_file = Path(folder) / 'test.env'
        env_file.write_text(env_file_text)
        return _compose(files, env_file, env)


def _compose(files, env_file, env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(('LEO_', 'COMPOSE_', 'SEARXNG_'))}
    args = ['docker', 'compose', '--env-file', str(env_file), '--project-name', 'leo-config-test']
    for file in files:
        args += ['-f', file]
    return subprocess.run([*args, 'config', '--format', 'json'], cwd=ROOT, capture_output=True, text=True, timeout=60,
                          env={**clean, **(env or {})})


def config(*files, **kwargs):
    result = compose(*files, **kwargs)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def quiet(*files, env=None):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(('LEO_', 'COMPOSE_', 'SEARXNG_'))}
    args = ['docker', 'compose', '--env-file', os.devnull]
    for file in files:
        args += ['-f', file]
    return subprocess.run([*args, 'config', '--quiet'], cwd=ROOT, capture_output=True, text=True, timeout=60,
                          env={**clean, **(env or {})})


def networks(service):
    return set(service.get('networks') or {})


def test_both_file_sets_are_valid():
    assert quiet('compose.yaml').returncode == 0
    result = quiet('compose.yaml', 'compose.browser.yaml', env={'LEO_BROWSER_SECRET': SECRET})
    assert result.returncode == 0, result.stderr


def test_base_file_turns_search_on_and_has_no_browser():
    base = config('compose.yaml')
    for name in ('api', 'worker'):
        environment = base['services'][name]['environment']
        assert environment['LEO_DEFAULT_SEARCH_URL'] == 'http://searxng:8080'
        assert 'LEO_BROWSER_URL' not in environment
        assert networks(base['services'][name]) == {'default', 'routers'}
    assert 'browser' not in base['services'] and 'browser-egress' not in base['services']
    assert not any(name.endswith('browser') for name in base['networks'])


def test_searxng_image_is_pinned():
    image = config('compose.yaml')['services']['searxng']['image']
    assert re.fullmatch(r'searxng/searxng:\d{4}\.\d{1,2}\.\d{1,2}-[0-9a-f]{9}@sha256:[0-9a-f]{64}', image), image
    # The same SearXNG commit as the one ./start.sh installs.
    commit = re.search(r'SEARXNG_COMMIT="([0-9a-f]{40})"', (ROOT / 'deploy/searxng/install.sh').read_text()).group(1)
    assert image.split('@')[0].endswith('-' + commit[:9])


def test_base_file_needs_no_browser_secret():
    """Interpolation is per file set: the browser file's ${LEO_BROWSER_SECRET:?} never applies without it."""
    result = compose('compose.yaml')
    assert result.returncode == 0 and MISSING not in result.stderr


def test_browser_file_without_a_secret_fails_with_the_message():
    result = compose('compose.yaml', 'compose.browser.yaml')
    assert result.returncode != 0
    assert MISSING in result.stderr, result.stderr
    result = quiet('compose.yaml', 'compose.browser.yaml', env={'LEO_BROWSER_SECRET': ''})
    assert result.returncode != 0 and MISSING in result.stderr, result.stderr


def test_browser_file_wires_the_browser():
    both = config('compose.yaml', 'compose.browser.yaml', env={'LEO_BROWSER_SECRET': SECRET})
    services = both['services']
    url = f'http://browser:8931/{SECRET}/mcp'
    for name in ('api', 'worker'):
        assert services[name]['environment']['LEO_BROWSER_URL'] == url
        assert services[name]['environment']['LEO_DEFAULT_SEARCH_URL'] == 'http://searxng:8080'
        # The base file's settings stay: the browser file only adds.
        assert services[name]['environment']['LEO_SANDBOX_URL'] == 'http://sandboxd:8100'
        assert networks(services[name]) == {'default', 'routers', 'browser'}

    assert both['networks']['browser']['internal'] is True
    browser = services['browser']
    assert networks(browser) == {'browser'}, 'the browser must have no network with a route out'
    assert not browser.get('ports') and not browser.get('extra_hosts') and 'network_mode' not in browser
    assert browser['build']['target'] == 'browser'
    assert browser['environment']['LEO_BROWSER_SECRET'] == SECRET
    assert browser['environment']['LEO_BROWSER_BIND'] == '0.0.0.0'
    assert browser['environment']['LEO_BROWSER_ALLOWED_HOSTS'] == 'browser:8931'
    assert not any(k.startswith(('PLAYWRIGHT_', 'PW_')) for k in browser['environment'])
    assert browser['restart'] == 'unless-stopped' and browser['read_only'] is True
    assert browser['mem_limit'] in ('2g', '2147483648', 2147483648) and float(browser['cpus']) == 2
    assert {t.split(':')[0] for t in browser['tmpfs']} == {'/tmp', '/state'}
    assert browser['cap_drop'] == ['ALL']

    proxy = services['browser-egress']
    assert networks(proxy) == {'default', 'browser'}
    assert not proxy.get('ports') and not proxy.get('extra_hosts')
    assert proxy['build']['target'] == 'app'
    assert proxy['command'] == ['python', '-m', 'backend.egress']
    assert proxy['environment'] == {'LEO_EGRESS_ALLOW': '*', 'LEO_EGRESS_HOST': '0.0.0.0', 'LEO_EGRESS_PORT': '3128'}
    # Only api, worker and the proxy share the browser's network.
    on_browser_network = {name for name, service in services.items() if 'browser' in networks(service)}
    assert on_browser_network == {'api', 'worker', 'browser', 'browser-egress'}


def test_browser_limits_can_be_changed():
    both = config('compose.yaml', 'compose.browser.yaml',
                  env={'LEO_BROWSER_SECRET': SECRET, 'LEO_BROWSER_MEMORY': '3g', 'LEO_BROWSER_CPUS': '1.5'})
    assert both['services']['browser']['mem_limit'] in ('3g', '3221225472', 3221225472)
    assert float(both['services']['browser']['cpus']) == 1.5


def test_env_file_compose_file_turns_it_on():
    """The two .env lines the docs give are enough."""
    both = config(env_file_text=f'COMPOSE_FILE=compose.yaml:compose.browser.yaml\nLEO_BROWSER_SECRET={SECRET}\n')
    assert 'browser' in both['services']
    assert both['services']['api']['environment']['LEO_BROWSER_URL'] == f'http://browser:8931/{SECRET}/mcp'
