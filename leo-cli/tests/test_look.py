"""The redesigned terminal: the logo and its sweep, the welcome card, !shell, /retry, /copy, /diff, /status, /help, and
the summary on the way out."""
import subprocess

from prompt_toolkit.utils import get_cwidth
from rich.console import Console

from leo_cli import NAME, app, art, theme
from leo_cli.sessions import Sessions
from leo_cli.ui import App
from test_app import text_of, ui  # noqa: F401 (fixture)
from test_sessions import Model, account, project, writes_hello  # noqa: F401 (fixtures)


def test_the_logo_is_three_rows_and_draws_in_every_theme():
    assert len(art.LOGO) == len(art.LOGO_ASCII) == 3
    assert len({len(line) for line in art.LOGO}) == 1 and art.LOGO_MIN_WIDTH <= 60
    try:
        for name in theme.THEMES:
            theme.use(name)
            console = Console(record=True, width=80, color_system='truecolor', theme=theme.rich_theme(name))
            console.print(art.logo(), art.logo(unicode=False), art.logo(reveal=10, glow=8))
            text = console.export_text()
            assert art.LOGO[2] in text and art.LOGO_ASCII[2] in text
    finally:
        theme.use(theme.DEFAULT)


def test_a_partly_revealed_logo_keeps_its_width():
    shown = art.logo(reveal=5).plain.splitlines()
    assert [len(line) for line in shown] == [len(line) for line in art.LOGO]
    assert all(not line[6:].strip() for line in shown)


def test_no_animation_off_a_terminal_or_when_asked(monkeypatch):
    frames = []
    console = Console(record=True, width=80)
    art.sweep(console, lambda reveal, glow: frames.append((reveal, glow)) or 'done')
    assert frames == [(None, None)] and not art.animate(console)
    monkeypatch.setenv('LEO_NO_ANIMATION', '1')
    assert not art.animate(Console(force_terminal=True, color_system='truecolor'))


def test_the_welcome_card_shows_the_logo_name_and_facts_within_the_width(account, project):
    sessions = Sessions(account, project)
    for width in (52, 64, 80, 120):
        console = theme.apply(Console(record=True, width=width, color_system=None))
        console.print(app.welcome(account, sessions, width=width))
        text = text_of(console)
        assert art.LOGO[0] in text and NAME in text and project.name in text, width
        assert all(get_cwidth(line) <= width for line in text.splitlines()), width
        assert len(text.strip().splitlines()) <= 12, width
    console = theme.apply(Console(record=True, width=40, color_system=None))
    console.print(app.welcome(account, sessions, width=40))
    assert art.LOGO[0] not in text_of(console) and NAME in text_of(console)


async def test_a_bang_runs_a_shell_command_in_the_folder(ui, project):
    (project / 'marker.txt').write_text('x')
    await ui.shell('ls')
    await ui.shell('exit 3')
    out = text_of(ui.console)
    assert 'marker.txt' in out and 'exit 0' in out and 'exit 3' in out
    await ui.shell('')
    assert 'Usage: !command' in text_of(ui.console)


async def test_retry_sends_the_last_task_again(ui):
    await ui.command('/retry')
    assert 'Nothing to retry' in text_of(ui.console)
    ui.sessions.policy.set_autorun(True)
    await ui.submit('Write hello.txt')
    await ui.sessions.current.task
    ui.follow(ui.sessions.current)
    first = ui.sessions.current.run_id
    await ui.command('/retry')
    await ui.sessions.current.task
    assert ui.sessions.current.run_id != first and ui.last_task == 'Write hello.txt'


async def test_copy_puts_the_last_answer_on_the_clipboard(ui, monkeypatch):
    from leo_cli import ui as module
    await ui.command('/copy')
    assert 'No answer to copy yet' in text_of(ui.console)
    copied = []

    async def clipboard(text):
        copied.append(text)
        return True
    monkeypatch.setattr(module, 'copy_to_clipboard', clipboard)
    ui.last_answer = 'line one\nline two'
    await ui.command('/copy')
    assert copied == ['line one\nline two'] and 'Copied the last answer (2 lines)' in text_of(ui.console)


async def test_diff_shows_changes_or_says_there_are_none(ui, project):
    await ui.command('/diff')
    assert 'Not a git repository' in text_of(ui.console)
    git = lambda *a: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *a], cwd=project, check=True, capture_output=True)
    git('init', '-q')
    (project / 'a.py').write_text('one\n')
    git('add', '.')
    git('commit', '-qm', 'start')
    await ui.command('/diff')
    assert 'No changes since the last commit' in text_of(ui.console)
    (project / 'a.py').write_text('two\n')
    (project / 'new.py').write_text('')
    await ui.command('/diff')
    out = text_of(ui.console)
    assert '+two' in out and '-one' in out and 'new.py' in out


async def test_help_is_one_card_and_lists_the_new_commands(ui):
    await ui.command('/help')
    out = text_of(ui.console)
    for usage in ('!command', '/diff', '/copy', '/retry', '/status', 'Ctrl-L'):
        assert usage in out, usage
    assert 'Workspace' in out and 'Keys' in out
    await ui.command('/help zzz-nothing')
    assert 'No commands match' in text_of(ui.console)


async def test_status_and_goodbye(ui):
    await ui.command('/status')
    assert NAME in text_of(ui.console)
    goodbye = ui.goodbye().plain
    assert 'see you' in goodbye and 'session' not in goodbye, 'nothing ran: no count'


def test_code_stays_readable_whatever_the_terminal_background():
    from rich.syntax import Syntax
    html = '<html lang="en">\n<style>\n  :root { --yellow: #ffe135; }\n</style>'
    try:
        for name in theme.THEMES:
            theme.use(name)
            console = Console(force_terminal=True, color_system='truecolor', width=80)
            with console.capture() as captured:
                console.print(Syntax(html, 'html', theme=theme.code(), background_color='default'))
            assert '38;2;0;0;0' not in captured.get() and '38;2;255;255;255' not in captured.get(), name
    finally:
        theme.use(theme.DEFAULT)


def test_a_new_file_approval_is_compact():
    from leo_cli.ui import PREVIEW_LINES, approval_view
    big = '\n'.join(f'<p>line {n} with a fairly long run of text that would wrap on a narrow window {"x" * 80}</p>' for n in range(306))
    for width in (60, 120, 200):
        console = theme.apply(Console(record=True, width=width, color_system=None))
        console.print(approval_view({'kind': 'edit', 'message': 'Write banana.html?', 'detail': {'path': 'banana.html', 'new': big}}, width=width))
        out = console.export_text().splitlines()
        assert len(out) <= PREVIEW_LINES + 4, width
        assert all(get_cwidth(line) <= min(width, 100) for line in out), width
        assert 'new file · 306 lines' in out[1] and '296 more lines' in '\n'.join(out)


def test_provider_failures_read_as_one_short_line():
    from leo_cli.ui import short_warning
    raw = ('OpenRouter · Particle AI: Particle-1 (free): Provider request failed (HTTP 503): [openrouter/particle-ai/particle-1:free] [404]: '
           '{"error":{"message":"This model is unavailable for free. The paid version is available now","code":404}}. Trying the next eligible connection.')
    assert short_warning(raw) == 'Particle AI: Particle-1 (free) failed · 404 This model is unavailable for free · trying the next model'
    limited = ('OpenRouter · Google: Gemma 4  (free): Provider request failed (HTTP 503): [x] [429]: {"error":{"message":"Provider returned error"}}.')
    assert short_warning(limited) == 'Google: Gemma 4 (free) failed · 429 rate-limited'
    assert short_warning('Rate limited; switching to the next model') == 'Rate limited; switching to the next model'
