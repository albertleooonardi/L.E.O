"""Scrollable alternate-screen pages for the interactive terminal."""
import re

from prompt_toolkit import ANSI, Application
from prompt_toolkit.application import get_app, get_app_session
from prompt_toolkit.formatted_text import to_formatted_text
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from rich.color import ColorSystem
from rich.console import Console

from . import theme


CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


async def open_page(title, render, color_system):
    offset = 0
    cached_width, lines = None, []

    def viewport():
        nonlocal cached_width, lines, offset
        size = get_app().output.get_size()
        width = max(1, size.columns - 1)
        height = max(1, size.rows - 2)
        if width != cached_width:
            console = theme.apply(Console(width=width))
            lines = []
            for row in console.render_lines(render(width), pad=False):
                fragments = []
                for segment in row:
                    text = CONTROL_CHARS.sub("", segment.text)
                    if segment.style and color_system:
                        fragments.extend(to_formatted_text(ANSI(segment.style.render(text, color_system=ColorSystem.TRUECOLOR))))
                    else:
                        fragments.append(("", text))
                lines.append(fragments)
            lines = lines or [[]]
            cached_width = width
        offset = min(max(0, offset), max(0, len(lines) - height))
        return height

    def body():
        height = viewport()
        fragments = []
        for line in lines[offset:offset + height]:
            fragments.extend(line)
            fragments.append(("", "\n"))
        return fragments[:-1]

    def footer():
        height = viewport()
        return [("class:muted", f" Esc Back   ↑↓ Scroll   {offset + 1}–{min(offset + height, len(lines))}/{len(lines)}")]

    keys = KeyBindings()

    @keys.add("escape", eager=True)
    @keys.add("q")
    @keys.add("c-c")
    def close(event):
        event.app.exit()

    def scroll(amount):
        def move(event):
            nonlocal offset
            height = viewport()
            offset += amount(height)
        return move

    keys.add("up")(scroll(lambda height: -1))
    keys.add("down")(scroll(lambda height: 1))
    keys.add("pageup")(scroll(lambda height: -height))
    keys.add("pagedown")(scroll(lambda height: height))
    keys.add("home")(scroll(lambda height: -len(lines)))
    keys.add("end")(scroll(lambda height: len(lines)))

    layout = Layout(HSplit([
        Window(FormattedTextControl([("class:prompt", f" L.E.O.C.O.D.E  /  {title}")]), height=1),
        Window(FormattedTextControl(body, focusable=True, show_cursor=False), wrap_lines=False),
        Window(FormattedTextControl(footer), height=1),
    ]))
    session = get_app_session()
    app = Application(layout=layout, key_bindings=keys, style=theme.prompt_style(), full_screen=True,
                      input=session.input, output=session.output)
    try:
        await app.run_async()
    except (EOFError, KeyboardInterrupt):
        pass
