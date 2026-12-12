"""Arrow-key menus (one choice or many) and the theme chooser with its preview.

Moved out of ui.py (design review T8); ui.py re-exports every name here.
"""


import io

from prompt_toolkit.application import Application, get_app
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.shortcuts.choice_input import ChoiceInput
from rich.console import Console, Group
from rich.padding import Padding
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

from . import theme
from .render import UNICODE, Renderer, glyphs
from .toolbar import fit


async def pick(message, options, default=None):
    """An arrow-key menu. Enter chooses; Esc, Ctrl-C, and end-of-input go back."""
    keys = KeyBindings()

    @keys.add('escape', eager=True)
    def _back(event):
        event.app.exit(result=None)

    try:
        return await ChoiceInput(message=[('class:prompt', message), ('class:muted', '\n  ↑↓ move · Enter select · Esc back')],
                                 options=options, default=default, style=theme.prompt_style(), key_bindings=keys).prompt_async()
    except (EOFError, KeyboardInterrupt):
        return None


async def pick_many(message, options, keep=None, height=10, limit=None):
    """A checklist: type to filter, Up/Down move, Space ticks, Enter takes the ticked rows (or, with none ticked, the
    highlighted one). None if cancelled with Esc or Ctrl-C. The `keep` row stays visible whatever the filter."""
    g, query, index, ticked = glyphs(), "", 0, set()

    def page_height():
        try:
            return max(1, min(height, get_app().output.get_size().rows - 7))
        except Exception:
            return height

    def rows():
        needle = query.lower()
        return [o for o in options if o[0] == keep or needle in f"{o[0]} {o[1]}".lower()]

    def text():
        size = page_height()
        shown, start = rows(), max(0, index - size + 1)
        count = f"{len(ticked)} selected" + (f" / {limit}" if limit else '')
        out = [("class:prompt", message), ("class:muted", f"  {count}"), ("", "\n")]
        out += [("class:muted", "  Search: "), ("", (query or 'type to filter') + "\n\n")]
        try:
            width = get_app().output.get_size().columns
        except Exception:
            width = 80
        for number, (value, label) in enumerate(shown[start:start + size], start):
            here = number == index
            mark = f"{g.ok} " if value in ticked else f"{g.idle} "
            out += fit([("class:selected-option" if here else "", f"  {g.now if here else ' '} {mark}{label}")], max(width - 1, 1), style='class:muted') + [("", "\n")]
        if not shown:
            out.append(("class:muted", "    nothing matches\n"))
        position = f"{index + 1}/{len(shown)}" if shown else '0 results'
        out.append(("class:muted", f"\n  {position} · Space select · Enter add · Esc back"))
        return out

    keys = KeyBindings()

    def move(step):
        nonlocal index
        index = max(0, min(len(rows()) - 1, index + step))

    keys.add("up")(lambda event: move(-1))
    keys.add("down")(lambda event: move(1))
    keys.add("pageup")(lambda event: move(-page_height()))
    keys.add("pagedown")(lambda event: move(page_height()))
    keys.add("home")(lambda event: move(-len(options)))
    keys.add("end")(lambda event: move(len(options)))

    @keys.add('c-u')
    def _clear_filter(event):
        nonlocal query, index
        query, index = '', 0

    @keys.add('c-a')
    def _all_visible(event):
        visible = [value for value, _ in rows() if value != keep]
        if visible and all(value in ticked for value in visible):
            ticked.difference_update(visible)
        else:
            for value in visible:
                if not limit or len(ticked) < limit:
                    ticked.add(value)

    @keys.add(" ")
    def _tick(event):
        shown = rows()
        if shown:
            value = shown[index][0]
            if value in ticked or not limit or len(ticked) < limit:
                ticked.symmetric_difference_update({value})

    @keys.add("enter")
    def _done(event):
        shown = rows()
        if ticked or shown:
            event.app.exit(result=[value for value, _ in options if value in ticked] or [shown[index][0]])

    @keys.add("escape", eager=True)
    @keys.add("c-c")
    def _cancel(event):
        event.app.exit(result=None)

    @keys.add("backspace")
    def _erase(event):
        nonlocal query, index
        query, index = query[:-1], 0

    @keys.add(Keys.Any)
    def _filter(event):
        nonlocal query, index
        if event.data.isprintable():
            query, index = query + event.data, 0

    app = Application(layout=Layout(Window(FormattedTextControl(text, focusable=True, show_cursor=False), dont_extend_height=True, wrap_lines=False)),
                      key_bindings=keys, style=theme.prompt_style(), full_screen=False, erase_when_done=True)
    try:
        return await app.run_async()
    except (EOFError, KeyboardInterrupt):
        return None


def theme_preview(unicode=True):
    """A few lines exactly as the agent prints them (the same renderer), in the active theme."""
    renderer = Renderer(Console(file=io.StringIO()), unicode=unicode)
    diff = "@@ -1 +1 @@\n-print('hello')\n+print('hello from leo')"
    items = [*renderer.render("todos", {"items": [{"content": "Say hello", "status": "completed"},
                                                  {"content": "Run it", "status": "in_progress"}]}),
             *renderer.render("agent_step", {"agent": "main", "tools": [{"name": "edit_file", "summary": "greet.py"}]}),
             Padding(Syntax(diff, "diff", theme=theme.code(), background_color="default"), (0, 0, 0, 4)),
             *renderer.render("agent_step", {"agent": "main", "tools": [{"name": "bash", "summary": "python greet.py"}]}),
             *renderer.render("agent_tool", {"agent": "main", "name": "bash", "ok": True, "output": "exit code 0\nhello from leo"}),
             *renderer.render("subagent", {"agent": "sub-1a2b3c4d", "skill": "coding", "status": "finished", "report": "tests pass"}),
             *renderer.render("warning", {"message": "Rate limited; switching to the next model"}),
             Text(f"{renderer.g.fail} Example error", style="leo.error"),
             renderer.footer({"status": "completed", "usage": {"calls": 3, "input_tokens": 2400, "output_tokens": 180,
                                                               "estimated_cost": 0.0021}})]
    label = theme.THEMES[theme.current()]["label"]
    return Panel(Group(*items), box=renderer.g.box, title=f"Theme: {label}", title_align="left", border_style="leo.brand",
                 padding=(1, 2))


async def choose_theme(account, console, current=None):
    """Ask for a theme, save it, and show what it looks like; None if cancelled."""
    options = [(key, f"{spec['label']} · {spec['description']}") for key, spec in theme.THEMES.items()]
    picked = await pick("Choose the look that suits your terminal (you can change it later with /theme):", options,
                        default=current or theme.current())
    if picked is None:
        return None
    console.push_theme(theme.use(picked))
    account.save(theme=picked)
    console.print(theme_preview(glyphs(console).dot == UNICODE["dot"]))
    return picked
