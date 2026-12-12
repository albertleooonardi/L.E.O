"""The /usage and /context screens: what the models have cost, and how full the agent's context window is.

Both read the local store, which records every model call this device makes (the server's Usage page adds up all
devices, from the totals leo reports).
"""
import json
import time
from collections import Counter
from itertools import zip_longest

from rich.console import Group
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from backend.agent import COMPACT_AT, SCHEMAS
from backend.context import token_bound

from .treeview import cut, money, plural, tokens
from .views import allowance_group, allowance_label, current_allowances, elapsed_percent, resets_in, used_percent


def ago(stamp):
    seconds = max(0, time.time() - (stamp or 0))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{int(seconds // size)}{unit} ago"
    return "just now"


def meter(fraction, width, g, style="leo.ok", mark=None):
    """A bar `width` cells wide, filled to `fraction`; `mark` (0..1) puts a tick where something happens."""
    filled = max(0, min(width, round(width * fraction)))
    text = Text()
    for i in range(width):
        if mark is not None and i == min(width - 1, round(width * mark)) and i >= filled:
            text.append("│" if g.bar != "#" else "|", style="leo.warn")
        elif i < filled:
            text.append(g.bar, style=style)
        else:
            text.append(g.track, style="leo.border")
    return text


def summary(total, short=False):
    used = (total.get("input_tokens") or 0) + (total.get("output_tokens") or 0)
    split = "" if short else f" ({tokens(total.get('input_tokens'))} in, {tokens(total.get('output_tokens'))} out)"
    return (f"{total.get('calls', 0)} calls · {'~' if total.get('estimated') else ''}{tokens(used)} tokens"
            f"{split} · {money(total.get('cost'))}")


TOP = 8  # Models listed by default; the rest fold into one line.


def names(model):
    """(name, provider) to show: "OpenRouter · Crouton Alpha" reads as Crouton Alpha from OpenRouter."""
    provider, _, name = (model.get("provider") or "").partition(" · ")
    return (name, provider) if name else (model["model"], provider)


def usage_view(store, uid, session_id=None, folder_ids=(), g=None, tree=None, query="", width=100):
    """Compact usage: the totals first, then one line per model (the busiest TOP, or all with query "all", or those
    matching a search), with the rest folded into one line."""
    report = store.usage_report(user_id=uid, recent=0)
    models = report["models"]
    if not models:
        return Text("No model calls on this device yet. Send a task, then /usage shows what each model used.", style="leo.muted")
    used_by = lambda m: (m["input_tokens"] or 0) + (m["output_tokens"] or 0)
    everything = sum(used_by(m) for m in models) or 1
    ranked = sorted(models, key=lambda m: (-used_by(m), -(m["last_used"] or 0)))
    query = query.strip().lower()
    if query and query != "all":
        shown = [m for m in ranked if query in f"{m['model']} {m.get('provider') or ''}".lower()]
    else:
        shown = ranked if query == "all" else [m for m in ranked if used_by(m)][:TOP]
    hidden = [m for m in ranked if m not in shown]

    # The totals, as one line each.
    chats, short = {c["id"]: c for c in report["conversations"]}, width < 80
    totals = Table.grid(padding=(0, 2))
    totals.add_column(style="leo.muted", no_wrap=True)
    totals.add_column(overflow="ellipsis", no_wrap=True)
    if session_id in chats:
        totals.add_row("this session", summary(chats[session_id], short))
    folder = [chats[i] for i in folder_ids if i in chats]
    if folder:
        totals.add_row("this folder", summary({"calls": sum(c["calls"] for c in folder), "cost": sum(c["cost"] for c in folder),
                                               "input_tokens": sum(c["input_tokens"] for c in folder),
                                               "output_tokens": sum(c["output_tokens"] for c in folder),
                                               "estimated": any(c["estimated"] for c in folder)}, short))
    totals.add_row(Text("this device", style="bold"), Text(summary(report["totals"], short), style="bold"))

    wide, roomy = width >= 72, width >= 96
    table = Table(box=None, show_header=True, header_style="leo.muted", padding=(0, 1), pad_edge=False)
    table.add_column("Model", no_wrap=True, overflow="ellipsis", max_width=max(width - (54 if roomy else 48 if wide else 26), 12))
    if wide:
        table.add_column("Share", no_wrap=True)
    table.add_column("Calls", justify="right", no_wrap=True)
    table.add_column("Tokens", justify="right", no_wrap=True)
    table.add_column("Cost", justify="right", no_wrap=True)
    if roomy:
        table.add_column("Last", justify="right", no_wrap=True)
    for model in shown:
        name, provider = names(model)
        share = used_by(model) / everything
        label = Text(name)
        if provider:
            label.append(f"  {provider}", style="leo.muted")
        calls = Text(str(model["calls"]))
        calls.append(f" {model['uncertain']}{g.fail}" if model["uncertain"] else "", style="leo.warn")
        row = [label]
        if wide:
            bar = meter(share, 10, g, "leo.accent")
            bar.append(f" {share * 100:3.0f}%", style="leo.muted")
            row.append(bar)
        row += [calls, ("~" if model["estimated"] else "") + tokens(used_by(model)),
                Text(money(model["cost"]) if model["cost"] else "free", style="" if model["cost"] else "leo.ok")]
        if roomy:
            row.append(Text(ago(model["last_used"]).replace(" ago", ""), style="leo.muted"))
        table.add_row(*row)

    head = Text.assemble(("Usage", "leo.title"), (f"  {g.sep}  {len(models)} models on this device", "leo.muted"))
    if query and query != "all":
        head.append(f"  {g.sep}  matching {query!r}", style="leo.muted")
    parts = [*([tree, Text("")] if tree else []), head, totals, Rule("Model breakdown", align="left", style="leo.border", characters=g.rule)]
    parts.append(table if shown else Text(f"No model matches {query!r}.", style="leo.muted"))
    if hidden:
        idle = sum(1 for m in hidden if not used_by(m))
        more = Text(f"+ {len(hidden)} more", style="leo.muted")
        if idle:
            more.append(f" ({idle} never answered)", style="leo.muted")
        more.append(f"  {g.sep}  /usage all" + (f"  {g.sep}  /usage <search>" if wide else ""), style="leo.accent")
        parts.append(more)
    notes = []
    if any(m["uncertain"] for m in shown):
        notes.append(f"{g.fail} failed calls")
    if any(m["estimated"] for m in shown):
        notes.append("~ estimated tokens")
    notes.append("all devices: the website's Usage page" if wide else "all devices: website")
    parts.append(Text(f"  {g.sep}  ".join(notes), style="leo.muted"))
    return Group(*parts)


def account_usage_view(report, synced, window, g, width):
    models = report["models"]
    head = Text(f"Account usage · {window}", style="leo.title")
    if not models:
        return Group(head, Text("No model calls in this range.", style="leo.muted"))
    totals = {key: sum(model[key] or 0 for model in models) for key in ("calls", "input_tokens", "output_tokens", "cost")}
    heading = Rule("Models and allowances", align="left", style="leo.border", characters=g.rule)
    parts = [head, Text(summary(totals, short=width < 72), style="leo.accent"), heading]
    priority = {"blocked": 0, "low": 1, "ok": 2, "unknown": 3}
    for model in models:
        group = allowance_group(synced, model["model"])
        reading = min(current_allowances(group), key=lambda row: priority[row["state"]], default=None)
        label = f"{reading['state']} · {allowance_label(reading, compact=True)}" if reading else (
            "local · no limit" if group.get("state") == "unlimited" else "limits not reported")
        amount = tokens((model["input_tokens"] or 0) + (model["output_tokens"] or 0))
        parts.append(Text.assemble((model["model"], "bold"),
                                   (f"  {amount} tok · {plural(model['calls'], 'call')} · ${model['cost']:.4f} · ", "leo.muted"),
                                   (label, "leo.warn" if reading and reading["state"] in ("low", "blocked") else "leo.muted")))
        parts.append(model_bars(model, totals, reading, g, width))
    return Group(*parts)


def model_bars(model, totals, reading, g, width):
    """Under each model: its share of all tokens, and how much of its allowance is used with the window's pace marked."""
    cells = 10 if width < 72 else 16
    total = (totals["input_tokens"] or 0) + (totals["output_tokens"] or 0)
    mine = (model["input_tokens"] or 0) + (model["output_tokens"] or 0)
    share = mine / total if total else 0
    line = Text("  ")
    line.append_text(meter(share, cells, g, "leo.accent"))
    line.append(f" {100 * share:.0f}% of tokens", style="leo.muted")
    used = used_percent(reading) if reading else None
    if used is not None:
        pace = elapsed_percent(reading)
        style = "leo.error" if used >= 100 else "leo.warn" if used >= 80 or (pace is not None and used > pace + 10) else "leo.ok"
        line.append("   ")
        line.append_text(meter(used / 100, cells, g, style, mark=None if pace is None else pace / 100))
        line.append(f" {used:.0f}% used", style=style)
        if reading["resets_at"]:
            line.append(f" · resets in {resets_in(reading['resets_at'] - time.time())}", style="leo.muted")
    return line


def context_view(run, store, uid, model=None, g=None):
    """How full the lead agent's context window is, and with what: system prompt, messages, tool results, tools."""
    prefs = store.preferences()
    connections = store.list_connections(uid)
    if not model:
        model = next((c["model"] for c in connections if c["enabled"]), None)
    window = next((c["context_window"] for c in connections if c["model"] == model), None)
    limit = min(window, prefs["context_tokens"]) if window else prefs["context_tokens"]
    allowance = prefs["context_tokens"] - prefs["max_output_tokens"]  # The agent summarizes older steps against this.
    state = ((run or {}).get("state") or {}).get("agent") or {}
    transcript = (state.get("transcripts") or {}).get("main") or []
    parts = {"system prompt": 0, "your messages": 0, "agent replies and tool calls": 0, "tool results": 0}
    names = {"system": "system prompt", "user": "your messages", "assistant": "agent replies and tool calls", "tool": "tool results"}
    for message in transcript:
        parts[names.get(message["role"], "your messages")] += token_bound([message]) - 32
    parts["tool definitions"] = len(json.dumps(list(SCHEMAS.values()))) // 3
    used = sum(parts.values())
    head = Text.assemble(("Context window", "leo.title"), ("  ·  ", "leo.muted"), (str(model or "no model yet"), "leo.accent"),
                         (f"  ·  {tokens(window)} window" if window else "", "leo.muted"),
                         (f", L.E.O. uses up to {tokens(limit)}" if window and limit < window else "", "leo.muted"))
    compact_at = allowance * COMPACT_AT
    inside = bool(limit) and compact_at < limit
    bar = meter(used / limit if limit else 0, 40, g, "leo.warn" if used > compact_at else "leo.ok",
                mark=compact_at / limit if inside else None)
    bar.append(f"  {tokens(used)} of {tokens(limit)} ({100 * used / limit if limit else 0:.0f}%)", style="bold")
    rows = Table.grid(padding=(0, 2))
    rows.add_column(style="leo.muted")
    rows.add_column(justify="right")
    rows.add_column()
    for label, size in parts.items():
        rows.add_row(label, tokens(size), meter(size / limit if limit else 0, 20, g, "leo.accent"))
    rows.add_row("free", tokens(max(limit - used, 0)), Text(""))
    if not transcript:
        note = "No task in this session yet: the context starts with L.E.O.'s instructions and tool definitions."
    elif inside:
        compacted = state.get("compactions", 0)
        note = (f"At {tokens(compact_at)} (the │ mark) older steps are summarized to make room"
                + (f"; summarized {compacted} time{'s' if compacted != 1 else ''} so far." if compacted else "; not needed yet."))
    else:
        note = ""
    if limit and not inside:
        note += (" " if note else "") + (f"This model's window is smaller than the point where L.E.O. summarizes older steps "
                                         f"({tokens(compact_at)}), so a long task can fill it first; lower Context tokens in Settings "
                                         "when you use this model for long tasks.")
    return Group(head, Text(""), bar, Text(""), rows, Text(""), Text(note + " Sizes are estimates (about 3 bytes a token).", style="leo.muted"))


def context_graph(run, store, g, width):
    """Map recorded tool calls and loaded skills, including calls compacted out of the transcript."""
    tools, skills = Counter(), Counter()
    seen = set()
    for event in store.events_of(run["id"], "agent_tool") if run else ():
        data = event["data"]
        key = (data.get("agent"), data.get("id") or event["id"])
        if key in seen:
            continue
        seen.add(key)
        tools[data["name"]] += 1
        if data["name"] == "use_skill" and data.get("ok"):
            header = data.get("output", "").partition("\n")[0]
            skill = header.removeprefix("Skill ").partition(" (folder:")[0]
            if header.startswith("Skill ") and skill:
                skills[skill] += 1

    if not tools:
        return Text("Tool and skill nodes appear after the agent runs a tool.", style="leo.muted")

    def branch(title, entries, color, room):
        yield Text(f"{g.dot} {title}", style=color)
        if not entries:
            yield Text(f"{g.elbow} None yet", style="leo.muted")
        for index, (name, count) in enumerate(entries.most_common(), 1):
            edge = g.elbow if index == len(entries) else g.tee
            label = cut(" ".join(name.split()), max(1, room - len(edge) - len(str(count)) - 4), g.ellipsis)
            yield Text.assemble((edge + " ", "leo.border"), (label, color), (f"  ×{count}" if g.unicode else f"  x{count}", "leo.muted"))

    hub = Text(f"{g.agent} Latest task", style="leo.title")
    if width < 54:
        return Group(hub, *branch("Tools", tools, "leo.accent", width),
                     *branch("Skills loaded via use_skill", skills, "leo.ok", width))

    # A shared hub links the two branches. Each column has its own rail and node labels.
    column = min(37, width // 2)
    left = list(branch("Tools", tools, "leo.accent", column))
    right = list(branch("Skills loaded via use_skill", skills, "leo.ok", column))
    rail = ("┌", "┴", "┐") if g.unicode else ("+", "+", "+")
    half = (column - 1) // 2
    links = rail[0] + g.rule * half + rail[1] + g.rule * (column - half - 1) + rail[2]
    rows = Table.grid(padding=0)
    rows.add_column(width=column, no_wrap=True)
    rows.add_column(width=column, no_wrap=True)
    for a, b in zip_longest(left, right, fillvalue=""):
        rows.add_row(a, b)
    hub.pad_left(max(0, half + 1 - hub.cell_len // 2))
    return Group(hub, Text(links, style="leo.border"), rows)
