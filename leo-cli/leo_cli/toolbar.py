"""The status bar's wave and shimmer, fitting fragments to a width, and slash-command completion.

Moved out of ui.py (design review T8); ui.py re-exports every name here.
"""



from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.utils import get_cwidth

from . import theme
from .mentions import complete


def liquid_wave(g, frame, width=8):
    """A wave rolling through the status bar while the agent works, coloured along the theme's gradient."""
    colors = theme.liquid()
    out = []
    for i in range(width):
        char = g.wave[(frame + i) % len(g.wave)]
        if colors:
            gradient = colors[0]
            out.append((f"fg:{gradient[(i + frame // 3) % len(gradient)]}", char))
        else:
            out.append(("class:tb.spin", char))
    return out


def shimmer(text, frame):
    """Text with a band of light sliding across it, like light on moving liquid."""
    colors = theme.liquid()
    span = len(text) + 12
    peak = frame % span - 6
    out = []
    for i, char in enumerate(text):
        light = max(0.0, 1 - abs(i - peak) / 5)
        if colors:
            out.append((f"fg:{theme.mix(colors[1], colors[2], light)}" + (" bold" if light > 0.6 else ""), char))
        else:
            out.append(("class:tb.spin bold" if light > 0.5 else "class:tb", char))
    return out


def fit(fragments, width, style="class:tb"):
    """prompt_toolkit fragments cut to `width` cells, ending in … when something was cut."""
    if width <= 0:
        return []
    out, used = [], 0
    for fragment_style, text in fragments:
        size = get_cwidth(text)
        if used + size <= width:
            out.append((fragment_style, text))
            used += size
            continue
        room = width - used - 1
        while text and get_cwidth(text) > room:
            text = text[:-1]
        if text:
            out.append((fragment_style, text))
        out.append((style, "…"))
        break
    return out


SUBCOMMANDS = {"/models": [("add", "sign in with an account, or add models with an API key"), ("rerank", "rank the models of signed-in accounts again")],
               "/model": [("add", "sign in with an account, or add models with an API key"), ("rerank", "rank the models of signed-in accounts again")],
               "/autorun": [("on", "run edits and commands without asking"), ("off", "ask before edits and commands")],
               "/trust": [("on", "load this folder's skills, commands, and MCP servers"), ("off", "stop loading them")]}


class SlashCompleter(Completer):
    """Completes /commands, your skills, and your command files, with what each one does; and @paths to attach."""

    def __init__(self, app):
        self.app = app

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        word = text.split()[-1] if text and not text[-1].isspace() else ""
        if word.startswith("@"):
            for replacement, label in complete(word, self.app.root()):
                yield Completion(replacement, start_position=-len(word), display=label)
            return
        command, space, typed = text.partition(" ")
        if space and " " not in typed:
            for name, description in SUBCOMMANDS.get(command, []):
                if name.startswith(typed):
                    yield Completion(name, start_position=-len(typed), display_meta=description)
            return
        if not text.startswith("/") or space:
            return
        for usage, description in self.app.command_list():
            name = usage.split()[0]
            if name.startswith(text):
                yield Completion(name, start_position=-len(text), display=usage, display_meta=description)
