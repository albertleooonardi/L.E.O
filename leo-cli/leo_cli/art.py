"""The look of L.E.O.C.O.D.E: a compact block logo in the theme's gradient, the sweep that draws it at startup, and
the tips shown under it.

The logo is three rows tall so the welcome card still leaves the terminal free for work. Animation only runs on a
real terminal, and never when LEO_NO_ANIMATION or NO_COLOR is set; everything else gets the finished frame at once.
"""
import os
import random
import time

from rich.text import Text

from . import NAME, theme

FONT = {"L": ["█   ", "█   ", "█▄▄▄"],
        "E": ["█▀▀▀", "█▀▀ ", "█▄▄▄"],
        "O": ["█▀▀█", "█  █", "█▄▄█"],
        "C": ["█▀▀▀", "█   ", "█▄▄▄"],
        "D": ["█▀▀▄", "█  █", "█▄▄▀"],
        ".": [" ", " ", "▄"]}
ASCII_FONT = {"L": ["|   ", "|   ", "|___"],
              "E": ["|‾‾‾", "|-- ", "|___"],
              "O": ["/‾‾\\", "|  |", "\\__/"],
              "C": ["/‾‾‾", "|   ", "\\___"],
              "D": ["|‾‾\\", "|  |", "|__/"],
              ".": [" ", " ", "o"]}
LOGO = [" ".join(FONT[letter][row] for letter in NAME) for row in range(3)]
LOGO_ASCII = [" ".join(ASCII_FONT[letter][row] for letter in NAME).replace("‾", "-") for row in range(3)]
LOGO_MIN_WIDTH = max(len(line) for line in LOGO) + 6  # The logo, inside a card's border and padding.
TAGLINE = "a tree of models that codes with you"

TIPS = [
    "@src/app.py attaches a file; @src/ attaches a folder's listing.",
    "Type while the agent works to steer it; Esc stops it.",
    "!git status runs a shell command without leaving leocode.",
    "/retry sends your last task again, /copy puts the last answer on the clipboard.",
    "/diff shows what the agent changed in this folder.",
    "/new --worktree starts a parallel session on its own git branch.",
    "/tree draws the agents of the latest task, with what each one used.",
    "/theme changes the colours: dark, light, contrast, terminal, mono.",
    "/autorun on lets edits and commands run without asking; risky ones still ask.",
    "/context shows how full the agent's context window is.",
    "Ctrl-L clears the screen; your sessions keep running.",
    "leocode -p \"task\" runs one task in a script and prints the answer.",
]


def tip(seed=None):
    return random.Random(seed).choice(TIPS)


def animate(console):
    """Whether to play animations on this console."""
    if os.environ.get("LEO_NO_ANIMATION") or os.environ.get("NO_COLOR") or os.environ.get("CI"):
        return False
    return bool(console.is_terminal and not console.is_dumb_terminal and console.color_system)


def gradient(row, column, width):
    """The colour of one cell of the logo: a diagonal sweep through the theme's banner colours. None for themes
    without hex colours."""
    colors = theme.liquid()
    if not colors:
        return None
    stops = colors[0]
    position = min(max((column + row * 3) / max(width + 6, 1), 0), 1) * (len(stops) - 1)
    low = int(position)
    high = min(low + 1, len(stops) - 1)
    return theme.mix(stops[low], stops[high], position - low)


def logo(unicode=True, reveal=None, glow=None):
    """The logo as Text. `reveal` hides the cells right of that column (for the sweep); `glow` lights the cells near
    that column."""
    lines = LOGO if unicode else LOGO_ASCII
    width = max(len(line) for line in lines)
    out = Text()
    for row, line in enumerate(lines):
        if row:
            out.append("\n")
        for column, char in enumerate(line):
            if reveal is not None and column > reveal:
                out.append(" ")
                continue
            color = gradient(row, column, width)
            light = max(0.0, 1 - abs(column - glow) / 4) if glow is not None else 0.0
            if color:
                style = f"bold {theme.mix(color, '#ffffff', light * 0.85)}" if light else f"bold {color}"
            else:
                style = "bold reverse" if light > 0.5 else f"leo.banner{min(row * 2, 5)}"
            out.append(char, style=style)
    return out


def sweep(console, frame_of, seconds=0.7, fps=40):
    """Play the logo's sweep: `frame_of(reveal, glow)` returns the renderable for one frame. Ends on the finished
    frame (frame_of(None, None)); prints only that frame when animation is off."""
    if not animate(console):
        console.print(frame_of(None, None))
        return
    from rich.live import Live
    width = max(len(line) for line in LOGO)
    steps = max(int(seconds * fps), 1)
    with Live(frame_of(-1, None), console=console, refresh_per_second=fps, transient=False) as live:
        for step in range(steps + 1):
            edge = int((width + 8) * step / steps)
            live.update(frame_of(edge, edge - 2))
            time.sleep(1 / fps)
        live.update(frame_of(None, None))
