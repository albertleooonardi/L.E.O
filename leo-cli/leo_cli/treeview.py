"""Drawing the tree of agents: a few lines above the prompt while it works, and a box-and-arrow graph afterwards (/tree, /usage,
and when a tree finishes), with a table when the graph does not fit.

    ◆ Dots3-Note  reviewing                                  2.1K
    ├─ ✔ Auth module         Nemotron Lightning  accepted    3.4K
    │  ├─ ✔ Login route      North Mini          accepted     900
    │  └─ ⠹ Tests            North Mini          bash(pytest) 400
    └─ ○ Docs                                    waiting

The nodes come from the engine's `tree` events (backend/tree.py), and the usage from its call ledger.
"""
from prompt_toolkit.utils import get_cwidth
from rich.table import Table
from rich.text import Text

FINISHED = {"accepted", "failed", "not_reviewed"}
UNFINISHED_WHEN_STOPPED = {"waiting", "planning", "working", "in_review", "retrying"}
WORDS = {"in_review": "in review", "not_reviewed": "not reviewed"}
MAX_LINES = 10
BOX_WIDTHS = (40, 34, 28, 22, 16)  # The graph uses the widest that fits the terminal.
BOX_HEIGHT = 5
BOX_GAP = 2
CONNECTOR_HEIGHT = 2
ATTEMPTS = 3


def tokens(n):
    n = n or 0
    return f"{n / 1_000_000:.1f}M" if n >= 1_000_000 else f"{n / 1000:.1f}K" if n >= 1000 else str(n)


def plural(count, word, many=None):
    """T5: "1 call", "2 calls"."""
    return f"{count} {word if count == 1 else many or word + 's'}"


def money(cost):
    cost = cost or 0
    return "free" if not cost else f"${cost:.4f}" if cost < 1 else f"${cost:.2f}"


def short_model(model):
    """`nvidia/nemotron-3-ultra:free` as `nemotron-3-ultra`."""
    return str(model or "").rsplit("/", 1)[-1].split(":", 1)[0]


def nodes_of(run):
    """The tree in a run's saved state."""
    return (((run or {}).get("state") or {}).get("agent") or {}).get("tree", {}).get("nodes") or {}


def agent_usage(rows):
    """The call ledger added up per agent, from stages `agent:<id>:<step>`; context summaries are `compact`."""
    usage = {}
    for row in rows:
        parts = str(row["stage"]).split(":")
        if parts[0] != "agent" or len(parts) < 2 or row["status"] != "completed":
            continue
        total = usage.setdefault(parts[1], {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0})
        total["calls"] += 1
        total["input_tokens"] += row["input_tokens"] or 0
        total["output_tokens"] += row["output_tokens"] or 0
        total["cost"] += row["cost"] or 0
    return usage


def walk(nodes, g, keep=None):
    """Every agent below the root, depth first in creation order, with the connector text before its glyph."""
    children = {}
    for node in nodes.values():
        if node["id"] != "main" and (keep is None or node["id"] in keep):
            children.setdefault(node["parent"], []).append(node)

    def below(parent, lead):
        found = children.get(parent, [])
        for index, node in enumerate(found):
            last = index == len(found) - 1
            yield node, lead + (g.elbow if last else g.tee) + " "
            yield from below(node["id"], lead + ("   " if last else g.pipe))

    return list(below("main", ""))


def status_of(node, nodes, activity=None, run_status=None):
    """A node's state in words: what it is doing, or how it ended."""
    status = node["status"]
    if run_status in ("cancelled", "failed") and status in UNFINISHED_WHEN_STOPPED:
        return "stopped"
    if status == "planning" and any(n["parent"] == node["id"] and n["status"] == "in_review" for n in nodes.values()):
        return "reviewing"
    if status == "working" and activity and activity.get(node["id"]):
        return activity[node["id"]]
    return WORDS.get(status, status)


def glyph_of(node, g, frame):
    status = node["status"]
    if status == "accepted":
        return g.ok, "class:tb.ok"
    if status in ("failed", "not_reviewed"):
        return g.fail, "class:tb.error"
    if status == "retrying":
        return g.warn, "class:tb.autorun"
    if status in ("working", "planning"):
        return g.spinner[frame % len(g.spinner)], "class:tb.spin"
    if status == "in_review":
        return g.info, "class:tb.spin"
    return g.idle, "class:tb"


def cut(text, width, ellipsis="…"):
    """Text in at most `width` cells."""
    if get_cwidth(text) <= width:
        return text
    size = max(width - get_cwidth(ellipsis), 0)
    while text and get_cwidth(text) > size:
        text = text[:-1]
    return text + ellipsis if width >= get_cwidth(ellipsis) else ""


def line(left, right, width, g):
    """One row: `left` gives way so that `right`, the state, stays."""
    right = cut(right, max(width - 8, 8), g.ellipsis)
    room = width - get_cwidth(right) - 2 if right else width
    left = cut(left, max(room, 0), g.ellipsis)
    gap = width - get_cwidth(left) - get_cwidth(right)
    return left, " " * max(gap, 1 if right else 0), right


def right_side(node, nodes, usage, width, activity):
    used = usage.get(node["id"]) or {}
    total = (used.get("input_tokens") or 0) + (used.get("output_tokens") or 0)
    parts = [status_of(node, nodes, activity)]
    if width >= 70 and node["id"] != "main" and node.get("model"):
        parts.insert(0, short_model(node["model"])[:24])
    if total:
        parts.append(tokens(total))
    if used.get("allowance"):
        parts.append(f"! {used['allowance']} left")
    return "  ".join(parts)


def live(nodes, usage, width, height, g, frame, activity=None):
    """The tree as prompt_toolkit fragments, each row ending in a newline; one line when the root is alone.

    It takes at most a third of the terminal and never more than MAX_LINES lines: finished branches collapse first, then
    waiting ones, and what still does not fit becomes `… N more`."""
    if "main" not in nodes:
        return []
    limit = min(MAX_LINES, max(height // 3, 1))
    width = max(width - 1, 10)
    root = nodes["main"]
    children = [n for n in nodes.values() if n["id"] != "main"]

    def with_ancestors(wanted):
        keep = set()
        for node in wanted:
            while node and node["id"] != "main" and node["id"] not in keep:
                keep.add(node["id"])
                node = nodes.get(node["parent"])
        return keep

    def active(hidden):
        return with_ancestors([n for n in children if n["status"] not in hidden])

    summaries, keep = [], {n["id"] for n in children}
    if len(children) + 1 > limit:
        keep = active(FINISHED)
        done = sum(1 for n in children if n["id"] not in keep)
        if done:
            summaries.append((g.ok, "class:tb.ok", f"{done} finished"))
    if len(keep) + len(summaries) + 1 > limit:
        kept = active(FINISHED | {"waiting"})
        waiting = len(keep) - len(kept)
        if waiting:
            summaries.append((g.idle, "class:tb", f"{waiting} waiting"))
        keep = kept
    rows = walk(nodes, g, keep)
    out = []
    left, gap, right = line(f"{g.agent} {short_model(root.get('model'))}", right_side(root, nodes, usage, width, activity), width, g)
    out.append([("class:tb.current", left), ("", gap), ("class:tb", right + "\n")])
    shown = []
    for index, (glyph, style, words) in enumerate(summaries):
        last = index == len(summaries) - 1 and not rows
        shown.append([("class:tb", f"{g.elbow if last else g.tee} "), (style, glyph), ("class:tb", f" {words}\n")])
    for node, lead in rows:
        glyph, style = glyph_of(node, g, frame)
        left, gap, right = line(f"{lead}{glyph} {' '.join(str(node.get('task') or '').split())}", right_side(node, nodes, usage, width, activity), width, g)
        task = left[len(lead) + len(glyph):]
        shown.append([("class:tb", lead), (style, glyph), ("", task), ("", gap), ("class:tb", right + "\n")])
    if len(shown) + 1 > limit:
        hidden = len(shown) - max(limit - 2, 0)
        shown = shown[:max(limit - 2, 0)] + ([[("class:tb", f"{g.ellipsis} {hidden} more\n")]] if limit > 1 else [])
    for row in shown:
        out.append(row)
    return [fragment for row in out for fragment in row]


def plain(value):
    """Text that is pure ASCII on one line, for the graph: wide characters would break its columns."""
    return " ".join(str(value or "").split()).encode("ascii", "replace").decode()


ICONS = {"accepted": ("✔", "+"), "done": ("✔", "+"), "failed": ("✗", "x"), "not reviewed": ("✗", "x"), "stopped": ("■", "#"),
         "waiting": ("○", "o"), "in review": ("◇", "?"), "reviewing": ("◇", "?"), "planning": ("◌", "~")}
KIND_ICONS = {"root": ("◆", "*"), "manager": ("◈", "@"), "worker": ("●", "o")}
LINES = {True: dict(tl="╭", tr="╮", bl="╰", br="╯", h="─", v="│", down="┬", up="┴", cross="┼", left="╭", right="╮", arrow="▾"),
         False: dict(tl="+", tr="+", bl="+", br="+", h="-", v="|", down="+", up="+", cross="+", left="+", right="+", arrow="v")}


def wrap(text, width, lines, more):
    """`text` in at most `lines` lines of `width`, broken at spaces; the last line is cut with `more`."""
    words, out = text.split(), []
    while words and len(out) < lines:
        line = words.pop(0)
        while words and len(line) + 1 + len(words[0]) <= width:
            line += " " + words.pop(0)
        out.append(line)
    if words:  # Did not fit: the last line says so.
        out[-1] = cut(f"{out[-1]} {' '.join(words)}", width, more)
    return [cut(line, width, more) for line in out] or [""]


def box_lines(node, nodes, usage, inner, run_status, unicode=False):
    """(label, state, the three lines inside a node's box).

    T4: the task is what a reader needs most, so it gets two lines when it does not fit on one; the model and the
    numbers then share the last line (`flint-v1.0 · 400 · 1 call`)."""
    state = status_of(node, nodes, run_status=run_status)
    used = usage.get(node["id"]) or {}
    total = (used.get("input_tokens") or 0) + (used.get("output_tokens") or 0)
    sep, more = ("·", "…") if unicode else ("-", "..")
    numbers = f"{tokens(total)} {sep} {plural(used['calls'], 'call')} {sep} {money(used.get('cost'))}" if used else "no calls yet"
    if used.get("allowance"):
        numbers = f"{tokens(total)} {sep} {plural(used['calls'], 'call')} {sep} ! {used['allowance']} left"
    if node.get("attempt", 1) > 1 and state not in ("stopped", "accepted", "failed"):
        numbers = f"try {node['attempt']}/{ATTEMPTS} {sep} {numbers}"  # First, so a narrow box keeps it.
    model = short_model(node.get("model")) or "no model yet"
    task = plain(node.get("task"))
    if len(task) <= inner:
        body = [task, cut(plain(model), inner, more), cut(numbers, inner, more)]
    else:
        body = wrap(task, inner, 2, more)
        body.append(cut(f"{plain(model)} {sep} {numbers}" if used else plain(model), inner, more))
    return label_of(node), plain(state), body


def label_of(node):
    """T4: `root`, or the agent's skill (`backend`, `coding`) in lower case; the role when it has none."""
    if node["id"] == "main":
        return "root"
    return plain(node.get("skill") or node.get("kind") or "worker").lower()


def box_style(node, nodes, run_status):
    state = status_of(node, nodes, run_status=run_status)
    if state in ("accepted", "done"):
        return "leo.ok"
    if state in ("failed", "not reviewed"):
        return "leo.error"
    if state == "stopped" or node["status"] == "retrying":
        return "leo.warn"
    return "leo.muted" if state == "waiting" else "leo.accent"


def graph(nodes, usage, width, run_status=None, unicode=True):
    """The tree top-down, a box per agent with its role and state in the top border: a rich Text, or None if it cannot
    fit in `width`.

        ╭─ ◆ ROOT ────── ✔ done ─╮
        │ Add login, with tests  │
        │ nemotron-3.5-super     │
        │ 48.5K · 5 calls · free │
        ╰───────────┬────────────╯
             ╭──────┴──────╮
             ▾             ▾
        ╭─ ● WORKER ─╮ ╭─ ● WORKER ─╮
    """
    if "main" not in nodes:
        return None
    L = LINES[bool(unicode)]
    pick = 0 if unicode else 1
    children = {}
    for node in nodes.values():
        if node["id"] != "main":
            children.setdefault(node["parent"], []).append(node)

    for box in BOX_WIDTHS:
        def span(node, box=box):
            below = children.get(node["id"], [])
            return max(box, sum(span(child) for child in below) + BOX_GAP * (len(below) - 1)) if below else box

        if span(nodes["main"]) <= width:
            break
    else:
        return None

    def depth(node):
        return 1 + max((depth(child) for child in children.get(node["id"], [])), default=0)

    total = span(nodes["main"])
    rows = [[(" ", "")] * total for _ in range(depth(nodes["main"]) * (BOX_HEIGHT + CONNECTOR_HEIGHT) - CONNECTOR_HEIGHT)]

    def put(row, column, text, style):
        for offset, char in enumerate(text):
            rows[row][column + offset] = (char, style)

    def top_border(start, node, kind, state, style):
        """╭─ ◆ ROOT ───── ✔ done ─╮, exactly `box` wide: the state is cut first, then the role."""
        icon = KIND_ICONS.get("root" if node["id"] == "main" else node.get("kind", "worker"), KIND_ICONS["worker"])[pick]
        name = cut(kind, max(box - 10, 1), "")
        label = f"{L['h']} {icon} {name} "
        mark = (ICONS.get(state.split(" try ")[0]) or ("●" if unicode else "*", "*"))[pick]
        room = box - 2 - len(label) - 1  # Keep at least one line between the role and the state.
        words = cut(state, room - 4, "…" if unicode else "..") if room - 4 >= 3 else ""
        badge = f" {mark} {words} {L['h']}" if words else f" {mark} {L['h']}" if room >= 4 else ""
        fill = box - 2 - len(label) - len(badge)
        row, column = start
        put(row, column, L["tl"] + label[:2], style)
        put(row, column + 3, label[2:], "bold " + style)
        put(row, column + 1 + len(label), L["h"] * fill + badge + L["tr"], style)

    def draw(node, left, level):
        """Draw a subtree that starts at column `left`; the column of its box's middle."""
        below = children.get(node["id"], [])
        top = level * (BOX_HEIGHT + CONNECTOR_HEIGHT)
        if below:
            used = sum(span(child) for child in below) + BOX_GAP * (len(below) - 1)
            column, middles = left + (span(node) - used) // 2, []
            for child in below:
                middles.append(draw(child, column, level + 1))
                column += span(child) + BOX_GAP
            middle = (middles[0] + middles[-1]) // 2
        else:
            middles, middle = [], left + span(node) // 2
        style = box_style(node, nodes, run_status)
        start = middle - box // 2
        kind, state, body = box_lines(node, nodes, usage, box - 4, run_status, unicode)
        top_border((top, start), node, kind, state, style)
        for offset, text in enumerate(body, 1):
            put(top + offset, start, L["v"] + " ", style)
            put(top + offset, start + 2, text.ljust(box - 4), "" if offset == 1 else "leo.muted")
            put(top + offset, start + box - 2, " " + L["v"], style)
        bottom = top + BOX_HEIGHT - 1
        put(bottom, start, L["bl"] + L["h"] * (box - 2) + L["br"], style)
        if middles:
            put(bottom, middle, L["down"], style)
            bar, arrows = bottom + 1, bottom + 2
            if len(middles) > 1:
                put(bar, middles[0], L["h"] * (middles[-1] - middles[0] + 1), "leo.border")
                put(bar, middles[0], L["left"], "leo.border")
                put(bar, middles[-1], L["right"], "leo.border")
                for column in middles[1:-1]:
                    put(bar, column, L["down"], "leo.border")
                put(bar, middle, L["cross"] if middle in middles[1:-1] else L["up"], "leo.border")
            else:
                put(bar, middle, L["v"], "leo.border")
            for child, column in zip(below, middles):
                put(arrows, column, L["arrow"], box_style(child, nodes, run_status))
        return middle

    draw(nodes["main"], 0, 0)
    # T8: one span per run of the same style, not one per cell: far less to send over SSH or to the Windows console.
    art, run, run_style = Text(), [], None

    def flush():
        if run:
            art.append("".join(run), style=run_style or None)
            run.clear()

    for number, row in enumerate(rows):
        end = max((i for i, (char, _) in enumerate(row) if char != " "), default=-1)
        for char, style in row[:end + 1]:
            style = style if char != " " else run_style if run_style is not None else style  # Spaces join any run.
            if style != run_style:
                flush()
                run_style = style
            run.append(char)
        if number < len(rows) - 1:
            flush()
            art.append("\n")
            run_style = None
    flush()
    return art


def totals_line(nodes, usage, run_status=None, sep="·"):
    """Under the graph: how many agents, how they ended, and what the whole tree used."""
    agents = [n for n in nodes.values()]
    states = [status_of(n, nodes, run_status=run_status) for n in agents if n["id"] != "main"]
    calls = sum((u.get("calls") or 0) for u in usage.values())
    used = sum((u.get("input_tokens") or 0) + (u.get("output_tokens") or 0) for u in usage.values())
    cost = sum((u.get("cost") or 0) for u in usage.values())
    parts = [plural(len(agents), "agent")]
    for word in ("accepted", "failed", "stopped"):
        count = states.count(word)
        if count:
            parts.append(f"{count} {word}")
    if calls:
        parts += [plural(calls, "call"), f"{tokens(used)} tokens", money(cost)]
    return f" {sep} ".join(parts)


def alone_note(run):
    """Why a tree has only its root."""
    tree = (((run or {}).get("state") or {}).get("agent") or {}).get("tree") or {}
    if len(tree.get("levels") or []) == 1:
        return "Only one model strength is usable, so the root works alone. Other strengths in /models would let it split work."
    if tree.get("solo"):
        return "Too few requests are left today for a tree, so the root worked alone."
    if run and run.get("status") == "completed":
        return "The root answered this one itself: nothing needed splitting."
    return "The root has not split anything yet."


def branch_art(nodes, usage, g, width, run_status=None):
    """Draw the agent hierarchy with a trunk and one branch per assignment."""
    root = nodes.get("main")
    if not root:
        return Text()
    art = Text()
    top = "╭─ " if g.unicode else "+- "
    for node, lead in [(root, top), *walk(nodes, g)]:
        icon = KIND_ICONS.get(node.get("kind"), KIND_ICONS["root" if node is root else "worker"])[not g.unicode]
        label, state = label_of(node), status_of(node, nodes, run_status=run_status)
        task = " ".join(str(node.get("task") or "").split())
        prefix = f"{icon} {label}"
        art.append(lead, "leo.border")
        art.append(prefix, "leo.title")
        art.append(f"  {state}", box_style(node, nodes, run_status))
        if task:
            art.append(f"  {g.sep}  {task}")
        art.append("\n")
        rail = lead[:-3] if node is not root else ""
        rail += (g.pipe if lead.endswith(g.tee + " ") or node is root else "   ")
        art.append(rail, "leo.border")
        model = short_model(node.get("model")) or "no model yet"
        used = usage.get(node["id"])
        if used:
            total = (used.get("input_tokens") or 0) + (used.get("output_tokens") or 0)
            model += f"  {g.sep}  {plural(used['calls'], 'call')}  {g.sep}  {tokens(total)} tokens  {g.sep}  {money(used.get('cost'))}"
        art.append(cut(model, max(1, width - get_cwidth(rail)), g.ellipsis), "leo.muted")
        art.append("\n")
    art.rstrip()
    return art


def full(nodes, usage, g, run_status=None):
    """Every agent with its model, state, calls, tokens, and cost; for /usage and the end of `leocode -p`."""
    table = Table(box=g.box, border_style="leo.border", header_style="leo.muted", title=Text("Agent tree of the latest task", style="leo.title"),
                  title_justify="left")
    for column, justify in (("Agent", "left"), ("Model", "left"), ("State", "left"), ("Calls", "right"), ("Tokens", "right"), ("Cost", "right")):
        table.add_column(column, justify=justify, no_wrap=column != "Agent")

    def row(label, node, used):
        used = used or {}
        total = (used.get("input_tokens") or 0) + (used.get("output_tokens") or 0)
        state = status_of(node, nodes, run_status=run_status) if node else ""
        style = "leo.ok" if state == "accepted" else "leo.error" if state in ("failed", "not reviewed") else "leo.warn" if state == "stopped" else "leo.muted"
        table.add_row(label, Text(short_model(node.get("model")) if node else "", style="leo.muted"), Text(state, style=style), str(used.get("calls", 0)),
                      tokens(total), money(used.get("cost")))

    root = nodes.get("main")
    if root:
        row(Text(f"{g.agent} {' '.join(str(root.get('task') or '').split())[:60]}", style="bold"), root, usage.get("main"))
    for node, lead in walk(nodes, g):
        row(Text(lead + " ".join(str(node.get("task") or "").split())[:80]), node, usage.get(node["id"]))
    if usage.get("compact"):
        row(Text("context summaries", style="leo.muted"), None, usage["compact"])
    return table
