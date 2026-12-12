"""Design review 2026-12-10 (docs/qa/design-review-2026-12-10.md): T1-T5, T7, T8 in the terminal UI."""
import io

from rich.console import Console
from rich.text import Text

from leo_cli import theme, treeview, ui
from test_sessions import account, project  # noqa: F401 (fixtures)


def render(kind, data, width=60):
    console = Console(file=io.StringIO(), width=width, color_system=None, record=True)
    renderer = ui.Renderer(console, unicode=True)
    for item in renderer.render(kind, data):
        console.print(item)
    return console.export_text(), renderer


def test_t1_a_wrapped_tool_line_keeps_its_indent():
    text, _ = render("agent_step", {"agent": "main", "tools": [{"name": "bash", "summary": "x" * 150}]})
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) > 1
    first_text_column = lines[0].index("bash")
    for line in lines[1:]:  # Every continuation starts under the text, never at column 0.
        assert line[:first_text_column].strip() == "", line


def test_t1_wrapped_steer_and_sub_agent_lines_hang_too():
    text, _ = render("steer", {"message": "word " * 40})
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) > 1 and all(line.startswith("    ") for line in lines[1:])
    text, _ = render("subagent", {"agent": "sub-1a2b3c4d", "skill": "backend", "status": "started", "task": "word " * 30})
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) > 1 and all(line.startswith("    ") for line in lines[1:])


def test_t2_a_delegated_task_is_printed_once():
    task = "Login: write auth.py with login and logout, and tests"
    step, renderer = render("agent_step", {"agent": "main", "tools": [{"name": "delegate", "summary": f"backend: {task}"}]}, width=120)
    assert "delegate → backend" in step and task not in step
    started = [renderer.console.print(item) for item in renderer.render(
        "subagent", {"agent": "sub-1cb3aaaa", "skill": "backend", "status": "started", "task": task})]
    assert task in renderer.console.export_text()


def test_t3_the_project_wide_grant_stands_out():
    approval = {"kind": "edit", "detail": {"path": "a.py"}}
    options = dict(ui.menu_options(approval))
    styles = lambda decision: {style for style, _ in options[decision]}
    assert any("warn" in style for style in styles("project"))  # The permanent grant is the risky one.
    assert not any("warn" in style for style in styles("once") | styles("session"))
    assert any("muted" in style for style in styles("session"))  # The scope words are dimmed.
    assert "(esc)" not in dict(ui.menu_labels(approval))["deny"]
    hint = "".join(text for _, text in ui.approval_hint(4, ui.glyphs(unicode=False)))
    assert "1-4" in hint and "esc" in hint


def test_t5_and_t4_tree_boxes_say_1_call_and_give_the_task_two_lines():
    node = {"id": "n1", "parent": "main", "kind": "worker", "skill": "coding", "status": "working", "attempt": 1,
            "task": "Tests for login: write test_auth.py covering login and logout", "model": "vendor/flint-v1.0:free"}
    nodes = {"main": {"id": "main", "parent": None, "kind": "root", "status": "planning", "task": "Add login", "model": "m"}, "n1": node}
    usage = {"n1": {"calls": 1, "input_tokens": 300, "output_tokens": 100, "cost": 0}}
    label, state, body = treeview.box_lines(node, nodes, usage, 30, None, unicode=True)
    text = "\n".join(body)
    assert "1 call" in text and "1 calls" not in text
    assert body[2].startswith("flint-v1.0 · 400 · 1 call")  # Model and numbers share one line.
    assert body[0].startswith("Tests for login: write") and "test_auth.py" in body[1]  # The task gets two lines.
    assert label == "coding"  # The skill, in lower case, instead of a loud WORKER.
    graph = treeview.graph(nodes, usage, 110, unicode=True).plain
    assert "◆ root" in graph and "● coding" in graph and "ROOT" not in graph and "WORKER" not in graph
    assert treeview.totals_line(nodes, usage) == "2 agents · 1 call · 400 tokens · free"


def test_t7_the_welcome_screen_offers_the_last_session_and_a_tip(account, project, monkeypatch):
    from leo_cli import app
    from leo_cli.sessions import Sessions
    sessions = Sessions(account, project)
    monkeypatch.setattr(sessions, "history", lambda: [{"id": "c1", "title": "Add login to this project", "number": 3}])
    for width, art_on in ((80, True), (40, False)):
        console = theme.apply(Console(file=io.StringIO(), record=True, width=width, color_system=None))
        console.print(app.welcome(account, sessions, art=art_on, width=width))
        text = console.export_text()
        assert "Continue: Add login" in text and "/resume 3" in text, width
        if art_on:
            assert "tip" in text and len(text.strip().splitlines()) <= 12
    monkeypatch.setattr(sessions, "history", lambda: [])
    console = theme.apply(Console(file=io.StringIO(), record=True, width=80, color_system=None))
    console.print(app.welcome(account, sessions, width=80))
    assert "Continue:" not in console.export_text()


def test_t8_the_graph_merges_style_runs():
    nodes = {"main": {"id": "main", "parent": None, "kind": "root", "status": "planning", "task": "Add login", "model": "m"},
             "a": {"id": "a", "parent": "main", "kind": "worker", "skill": "coding", "status": "accepted", "task": "Login", "model": "m"},
             "b": {"id": "b", "parent": "main", "kind": "worker", "skill": "docs", "status": "failed", "task": "Docs", "model": "m"}}
    text = treeview.graph(nodes, {"main": {"calls": 5, "input_tokens": 3100, "output_tokens": 0}}, 110, unicode=True)
    assert len(text.spans) < len(text.plain) / 8  # One span per run of a style, not one per cell.
    for left, right in zip(text.spans, text.spans[1:]):
        assert not (left.end == right.start and left.style == right.style)
    console = Console(file=io.StringIO(), width=110, record=True, color_system="truecolor")
    theme.apply(console).print(text)
    assert "accepted" in console.export_text()


def test_everything_says_one_name():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    import re
    files = [*(root / "leo-cli" / "leo_cli").glob("*.py"), *(root / "frontend" / "src").rglob("*.astro"), *(root / "frontend" / "src").rglob("*.ts")]
    for path in files:
        assert not re.search(r"L\.E\.O(?![.\w])", path.read_text()), path  # "L.E.O." with the final dot, everywhere (W18).


def test_snapshots_lock_the_tree_approval_card_and_welcome(account, project, monkeypatch, snapshot):
    """Review item 9: syrupy snapshots of the three surfaces people look at most."""
    from leo_cli import app
    from leo_cli.sessions import Sessions

    def text(*renderables, width=110):
        console = theme.apply(Console(file=io.StringIO(), record=True, width=width, color_system=None))
        for item in renderables:
            console.print(item)
        return console.export_text()

    nodes = {"main": {"id": "main", "parent": None, "kind": "root", "status": "planning", "task": "Add login to this project, with tests",
                      "model": "nvidia/nemotron-3.5-super:free"},
             "a": {"id": "a", "parent": "main", "kind": "worker", "skill": "backend", "status": "accepted",
                   "task": "Login: write auth.py with login and logout", "model": "north-mini-code"},
             "b": {"id": "b", "parent": "main", "kind": "worker", "skill": "coding", "status": "working",
                   "task": "Tests for login: write test_auth.py", "model": "flint-v1.0"},
             "c": {"id": "c", "parent": "main", "kind": "worker", "skill": "docs", "status": "failed", "task": "Docs: update README", "model": "demo-light"}}
    usage = {"main": {"calls": 5, "input_tokens": 3000, "output_tokens": 100, "cost": 0},
             "a": {"calls": 3, "input_tokens": 1000, "output_tokens": 100, "cost": 0}, "b": {"calls": 1, "input_tokens": 300, "output_tokens": 100, "cost": 0}}
    graph = text(treeview.graph(nodes, usage, 110, unicode=True), treeview.totals_line(nodes, usage))
    ascii_graph = text(treeview.graph(nodes, usage, 110, unicode=False))
    card = text(ui.approval_view({"kind": "edit", "message": "Edit auth.py?", "detail": {"path": "auth.py", "old": "x = 1", "new": "x = 2"}}), width=80)
    sessions = Sessions(account, project)
    monkeypatch.setattr(sessions, "history", lambda: [{"id": "c1", "title": "Add login to this project", "number": 3}])
    welcome = text(app.welcome(account, sessions, art=False, width=60), width=60).replace(str(project), "<project>")
    welcome = "\n".join(line if not line.startswith("project") else "project  <project>" for line in welcome.splitlines())
    assert {"graph": graph, "ascii_graph": ascii_graph, "approval": card, "welcome": welcome} == snapshot
