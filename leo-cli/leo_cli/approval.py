"""The approval card and the menu that answers it: what would happen, and once / session / project / no.

Moved out of ui.py (design review T8); ui.py re-exports every name here.
"""

import difflib

import time

from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.shortcuts.choice_input import ChoiceInput
from rich.console import Group
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from . import theme
from .policy import compound
from .render import KINDS, glyphs, plural


CHOICES = {"y": "once", "s": "session", "p": "project", "n": "deny"}
ANSWERS = {"once": "yes", "session": "yes, this session", "project": "yes, always in this project", "deny": "no"}


PREVIEW_LINES, DIFF_LINES = 10, 30  # How much of a new file, or of a change, an approval shows.


def approval_view(approval, unicode=True, width=None):
    """The question, with what exactly would happen: the command, the change, or the push. Compact: one line for the
    question and its size, then a short preview."""
    g = glyphs(unicode=unicode)
    detail = approval.get("detail") or {}
    kind = approval.get("kind")
    risky = bool(detail.get("risky"))
    head = Text(approval.get("message", ""), style="bold")
    parts = [head]
    code = lambda text, lexer, **extra: Syntax(text, lexer, theme=theme.code(), background_color="default", **extra)  # noqa: E731
    if kind == "command":
        parts.append(code(detail.get("command", ""), "bash", word_wrap=True))
        if risky:
            parts.append(Text(f"{g.warn} This matches L.E.O.'s list of risky commands, so it is always asked and never remembered.",
                              style="leo.error"))
    elif kind == "edit" and detail.get("old") is not None:
        path = detail.get("path", "")
        diff = list(difflib.unified_diff(detail["old"].splitlines(), detail.get("new", "").splitlines(), path, path, lineterm=""))[2:]
        added = sum(1 for l in diff if l.startswith("+"))
        removed = sum(1 for l in diff if l.startswith("-"))
        head.append_text(Text.assemble("  ", (f"+{added}", "leo.ok"), " ", (f"-{removed}", "leo.error")))
        parts.append(code("\n".join(diff[:DIFF_LINES]), "diff"))
        if len(diff) > DIFF_LINES:
            parts.append(Text(f"{g.ellipsis} {len(diff) - DIFF_LINES} more lines of the change", style="leo.muted"))
    elif kind == "edit":
        path = detail.get("path", "")
        preview = detail.get("new", "").splitlines()
        count = detail.get("lines") or len(preview)
        head.append(f"  new file {g.sep} {plural(count, 'line')}", style="leo.muted")
        text = "\n".join(preview[:PREVIEW_LINES])
        lexer = Syntax.guess_lexer(path, text) if path else "text"
        parts.append(code(text, lexer, line_numbers=True))
        if count > PREVIEW_LINES:
            parts.append(Text(f"{g.ellipsis} {count - PREVIEW_LINES} more lines", style="leo.muted"))
    elif kind == "mcp":
        parts.append(code(detail.get("arguments") or "{}", "json", word_wrap=True))
    elif detail:
        table = Table.grid(padding=(0, 2))
        table.add_column(style="leo.muted")
        table.add_column()
        for key, value in detail.items():
            if value not in (None, ""):
                table.add_row(Text(str(key)), Text(str(value)))
        parts.append(table)
    what = KINDS.get(kind, kind or "action")
    title = Text(f" {g.warn} Risky command {g.sep} always asked " if risky else f" {g.warn} Approval {g.sep} {what} ",
                 style="leo.error" if risky else "leo.warn")
    title.stylize("bold")
    return Panel(Group(*parts), box=g.box, border_style="leo.error" if risky else "leo.warn", title=title, title_align="left",
                 padding=(0, 1), width=min(width, 100) if width else None)


def remembers(approval):
    """Whether "this session" and "always in this project" are offered (never for risky commands, pushes, or installs)."""
    return approval.get("kind") in ("command", "edit", "mcp") and not (approval.get("detail") or {}).get("risky")


def answers(approval):
    """The keys this approval accepts, and what each one means."""
    return CHOICES if remembers(approval) else {"y": "once", "n": "deny"}


def parse_answer(text, options):
    """The key an approval answer means: the key itself or its word ("y", "yes", "p", "project"), nothing else.

    Only the whole answer counts, never its first letter: "please also run the tests", typed to steer the agent just
    as the question appeared, must not answer "p" (yes, always in this project)."""
    answer = text.strip().lower()
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return list(options)[int(answer) - 1]  # The numbers shown beside the answers.
    words = {"yes": "y", "no": "n", "session": "s", "project": "p"}
    answer = words.get(answer, answer)
    return answer if answer in options else None


def menu_labels(approval, prefix=None):
    """What each answer does, said in full for the menu."""
    kind, detail = approval.get("kind"), approval.get("detail") or {}
    if kind == "mcp":
        what = f"{detail.get('tool')} from {detail.get('server')}"
    elif kind == "edit":
        what = "file edits"
    else:
        what = f"commands starting with `{prefix}`" if prefix and not compound(prefix) else "this exact command"
    labels = {"once": "Yes", "session": f"Yes, and allow {what} for the rest of this session",
              "project": f"Yes, and always allow {what} in this project", "deny": "No, tell the agent to do it differently"}
    return [(decision, labels[decision]) for decision in answers(approval).values()]


def menu_options(approval, prefix=None):
    """T3: the menu's answers with their risk shown. "Always in this project" is a permanent grant, so it is the one in
    the warning colour; the scope words of the other grants are dimmed so "Yes" and "No" read first."""
    out = []
    for decision, label in menu_labels(approval, prefix):
        if decision == "project":
            out.append((decision, [("class:warn", "Yes, always"), ("class:warn", label.removeprefix("Yes, and always"))]))
        elif decision == "session":
            out.append((decision, [("", "Yes"), ("class:muted", label.removeprefix("Yes"))]))
        elif decision == "deny":
            out.append((decision, [("", "No"), ("class:muted", label.removeprefix("No"))]))
        else:
            out.append((decision, [("", label)]))
    return out


def approval_hint(count, g=None, escape="deny"):
    """The keys, said once under the list instead of "(esc)" on one row."""
    g = g or glyphs()
    action = "stop run" if escape == "stop" else "no"
    return [("class:muted", f"  1{g.dash}{count} choose {g.sep} "), ("class:muted", "↑↓ move " if g.unicode else "up/down move "),
            ("class:muted", f"{g.sep} enter select {g.sep} esc {action}")]


async def choose_answer(approval, prefix=None, g=None, guard=0.4, *, escape="deny"):
    """The answer to an approval, from an arrow-key menu: Up/Down or a number moves, Enter chooses, a number key
    chooses at once. Esc returns the configured action and Ctrl-C declines.

    For `guard` seconds after the menu appears Enter and number keys do nothing: keys typed to steer the agent just as
    the question appeared must not answer it."""
    g = g or glyphs()
    options = menu_options(approval, prefix)
    shown = time.monotonic()
    early = Condition(lambda: time.monotonic() - shown < guard)
    keys = KeyBindings()

    @keys.add("enter", filter=early, eager=True)
    def _too_soon(event):
        pass

    @keys.add("escape", eager=True)
    def _escape(event):
        event.app.exit(result=escape)

    for number, (decision, _) in enumerate(options, 1):
        @keys.add(str(number), filter=~early, eager=True)
        def _choose(event, decision=decision):
            event.app.exit(result=decision)

    try:
        menu = ChoiceInput(message=[("class:prompt", "Allow this?")], options=options, default="once", style=theme.prompt_style(),
                           symbol=g.prompt, bottom_toolbar=approval_hint(len(options), g, escape), key_bindings=keys)
        answer = await menu.prompt_async()
    except (EOFError, KeyboardInterrupt):
        answer = None
    return answer or "deny"


def choices_text(approval):
    return "  ".join(f"[{key}] {ANSWERS[decision]}" for key, decision in answers(approval).items())
