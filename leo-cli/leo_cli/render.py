"""How events look in the terminal: glyph sets, number formats, the Renderer, and the tree and model tables.

Moved out of ui.py (design review T8); ui.py re-exports every name here.
"""

from datetime import datetime

import os
import re
import time
from types import SimpleNamespace

from rich import box
from rich.console import Group
from rich.markdown import Markdown
from rich.padding import Padding
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from . import NAME, theme, treeview
from .policy import compound


TERMINAL = {"completed", "failed", "cancelled"}
KINDS = {"mcp": "MCP tool", "git_push": "push", "install_skill": "skill install"}  # What an approval is for, in words.


LETTERS = {"L": ["██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"],
           "E": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"],
           "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
           "C": [" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"],
           "D": ["██████╗ ", "██╔══██╗", "██║  ██║", "██║  ██║", "██████╔╝", "╚═════╝ "],
           ".": ["   ", "   ", "   ", "   ", "██╗", "╚═╝"]}
BANNER = ["".join(LETTERS[letter][row] for letter in NAME) for row in range(6)]
LOGO_WIDTH = 80  # A narrower terminal gets the name as text.

UNICODE = dict(tee="├─", elbow="└─", pipe="│  ", wave="▁▂▃▄▅▆▇█▇▆▅▄▃▂", dot="●", hook="└", rail="│", agent="◆", ok="✔", fail="✗", warn="▲", info="◇", idle="○", now="▸",
               prompt="❯", sep="·", bar="━", track="─", rule="─", spinner="⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏", box=box.ROUNDED, ellipsis="…", dash="–", arrow="→", unicode=True)
ASCII = dict(tee="|-", elbow="`-", pipe="|  ", wave="_.-~'~-.", dot="*", hook="`-", rail="|", agent="#", ok="+", fail="x", warn="!", info="-", idle="o", now=">",
             prompt=">", sep="-", bar="#", track="-", rule="-", spinner="|/-\\", box=box.ASCII, ellipsis="...", dash="-", arrow="->", unicode=False)


def glyphs(console=None, unicode=None):
    """The symbols to draw with: Unicode on a UTF-8 terminal, plain ASCII elsewhere."""
    if unicode is None:
        unicode = "utf" in ((console.encoding if console else None) or "utf-8").lower()
    return SimpleNamespace(**(UNICODE if unicode else ASCII))


def banner():
    """The name in block letters, shaded top to bottom in the theme's colours."""
    return Text("\n").join(Text(line, style=f"leo.banner{i}") for i, line in enumerate(BANNER))


def clip(text, limit):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def clip_left(text, limit):
    """Text that keeps its end when it is too long, for paths: the folder name matters more than where it lives."""
    text = str(text)
    return text if len(text) <= limit else "…" + text[len(text) - limit + 1:]


def plural(count, word, many=None):
    return f"{count} {word if count == 1 else many or word + 's'}"


def tokens(n):
    return f"{n / 1000:.1f}K" if n >= 1000 else str(n)


def money(cost):
    cost = cost or 0
    return "$0" if not cost else f"${cost:.4f}" if cost < 1 else f"${cost:.2f}"


def duration(seconds):
    return f"{int(seconds // 60)}m {int(seconds % 60):02d}s" if seconds >= 60 else f"{seconds:.0f}s"


def usage_line(usage, seconds=None, sep="·"):
    total = (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)
    parts = [f"{usage.get('calls', 0)} calls", f"{'~' if usage.get('estimated') else ''}{tokens(total)} tokens",
             money(usage.get("estimated_cost"))]
    if seconds is not None:
        parts.append(duration(seconds))
    return f" {sep} ".join(parts)


def home_path(path):
    """A path with the home folder shortened to ~."""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path and (path == home or path.startswith(home + os.sep)) else path


def suggested_prefix(command):
    """What to remember for "allow commands like this": the program and its subcommand, e.g. `npm test` or `pytest`."""
    words = command.strip().split()
    if not words or compound(command):
        return command.strip()  # Chained commands are remembered exactly as approved.
    keep = words[:2] if len(words) > 1 and not words[1].startswith(("-", "/", ".", "'", '"')) and "=" not in words[1] else words[:1]
    return " ".join(keep)


def split_blocks(text):
    """Streamed Markdown split where it is safe to print: (finished blocks, the block still being written).

    A block ends at a blank line or a closing code fence; a code block is never cut in two."""
    cut = position = 0
    fence = False
    for line in text.splitlines(keepends=True):
        position += len(line)
        if not line.endswith("\n"):
            break  # The line is still being written.
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = not fence
            if not fence:
                cut = position
        elif not stripped and not fence:
            cut = position
    return text[:cut], text[cut:]


def short_warning(message, g=None):
    """A model's failure in one short line: which model, the status, and the provider's own words; the raw JSON goes.

    "OpenRouter · Particle-1 (free): Provider request failed (HTTP 503): [...] [404]: {"error":{"message":"..."}}. Trying the
    next eligible connection." reads "Particle-1 (free) failed · 404 This model is unavailable… · trying the next model"."""
    sep = g.sep if g else "·"
    found = re.match(r"^(?P<name>.+?): Provider request failed \(HTTP (?P<http>\d+)\): (?P<rest>.*?)\.?(?P<next> Trying the next eligible connection\.)?$",
                     message, re.S)
    if not found:
        return message
    name = found["name"].split(" · ", 1)[-1]
    rest = found["rest"]
    codes = re.findall(r"\[(\d{3})\]", rest)
    words = re.search(r'"message"\s*:\s*"((?:[^"\\]|\\.)*)"', rest)
    reason = words[1] if words else re.sub(r"\[[^\]]*\]:?\s*", "", rest).strip()
    reason = reason.split(". ")[0].rstrip(".")
    status = codes[-1] if codes else found["http"]
    if status == "429" or "rate-limit" in rest.lower():
        reason = "rate-limited"
    name = " ".join(name.split())
    text = f"{name} failed {sep} {status} {reason}".rstrip()
    return text + (f" {sep} trying the next model" if found["next"] else "")


def key_hint(pairs):
    """Keys as chips, e.g. ` y  yes   n  no`, for a line printed by rich."""
    text = Text()
    for key, label in pairs:
        text.append(f" {key} ", style="leo.key")
        text.append(f" {label}   ")
    return text


class Renderer:
    """Turns a session's events into lines on the terminal."""

    def __init__(self, console, root=None, unicode=None):
        self.console, self.root = theme.apply(console), root
        self.g = glyphs(console, unicode)
        self.model = None
        self.started = None  # When the current turn's first event arrived, for the elapsed time at the end.
        self.budget = {}
        self.ratelimits = {}
        self.activity = None  # The latest tool call, for the status bar.
        self.parallel = {}  # agent -> how many tool calls its latest step made: their results then say which call they belong to.
        self.pending = {}  # stage -> streamed text not printed yet (the block still being written)
        self.streamed = {}  # stage -> all the text streamed for it
        self.answer = None  # The lead agent's latest streamed text: the answer, when the run ends after it.
        self.phase = None  # thinking, writing, or running, for the status bar
        self.printed = set()  # Stages that have printed a block of their streamed text.
        self.tree = {}  # The agents of the current run, from its tree events.
        self.doing = {}  # agent -> its latest tool call, for the tree.

    def event(self, kind, data):
        for item in self.render(kind, data):
            self.console.print(item)

    def render(self, kind, data):
        """The renderables for one event (empty for events that show nothing)."""
        show = getattr(self, f"on_{kind}", None)
        if not show:
            return []
        if self.started is None and kind != "done":
            self.started = time.monotonic()
        return show(self.short(data)) or []

    def reset(self):
        self.budget = {}
        self.ratelimits = {}
        self.model = self.started = self.activity = self.answer = self.phase = None
        self.parallel, self.pending, self.streamed, self.printed = {}, {}, {}, set()
        self.tree, self.doing = {}, {}

    @property
    def preview(self):
        """The last line of the block being written, for the status bar."""
        for text in reversed(list(self.pending.values())):
            lines = [line for line in text.splitlines() if line.strip()]
            if lines:
                return lines[-1].strip()
        return ""

    def short(self, value):
        """Paths inside the project as relative paths: the agent needs them absolute, a reader does not."""
        if not self.root:
            return value
        if isinstance(value, str):
            return value.replace(self.root + os.sep, "").replace(self.root, ".")
        if isinstance(value, dict):
            return {k: self.short(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.short(v) for v in value]
        return value

    # -- the gutter -------------------------------------------------------------------

    @staticmethod
    def tag(agent):
        return f"#{agent[4:8]}"

    def step_prefix(self, agent):
        if agent == "main":
            return Text()
        return Text.assemble((f"  {self.g.rail} ", "leo.accent"), (f"{self.tag(agent)} ", "leo.accent"))

    def result_prefix(self, agent):
        if agent == "main":
            return Text("  ")
        return Text.assemble((f"  {self.g.rail} ", "leo.accent"), " " * (len(self.tag(agent)) + 3))

    @staticmethod
    def hang(head, body):
        """T1: a gutter and its text side by side, so a wrapped line keeps its indent instead of going back to
        column 0 and looking like a new event."""
        grid = Table.grid(padding=0)
        grid.add_column(no_wrap=True)
        grid.add_column(overflow="fold")
        grid.add_row(head, body)
        return grid

    def line(self, glyph, text, style="leo.muted", indent="  "):
        return self.hang(Text(f"{indent}{glyph} ", style=style), Text(text, style=style))

    # -- events -----------------------------------------------------------------------

    def block(self, stage, text):
        """One finished Markdown block of streamed text; blocks of the same answer keep a blank line between them."""
        gap = [Text("")]  # Paragraphs printed one by one still read as paragraphs.
        self.printed.add(stage)
        return gap + [Markdown(text.strip("\n"), code_theme=theme.code())]

    def on_agent_text(self, data):
        """The lead agent's text as it is written: whole blocks are printed, the unfinished one waits in the status bar."""
        stage = data.get("stage") or "main"
        if data.get("reset"):
            self.pending.pop(stage, None)
            self.streamed.pop(stage, None)
            if stage in self.printed:
                self.printed.discard(stage)
                return [self.line(self.g.info, "that model stopped; another one starts the answer again")]
            return []
        self.phase = "writing"
        text = data.get("text", "")
        self.streamed[stage] = self.streamed.get(stage, "") + text
        ready, self.pending[stage] = split_blocks(self.pending.get(stage, "") + text)
        return self.block(stage, ready) if ready.strip() else []

    def flush(self, stage):
        """What is left of a stage's streamed text, printed when its step ends."""
        rest = self.pending.pop(stage, "")
        return self.block(stage, rest) if rest.strip() else []

    def on_tree(self, data):
        self.tree[data["id"]] = data  # Drawn above the prompt, not printed.

    def on_model(self, data):
        self.phase = "thinking"
        parts = str(data.get("stage", "")).split(":")
        if len(parts) > 1 and parts[1] in self.tree:
            self.tree[parts[1]]["model"] = data.get("model")
        if str(data.get("stage", "")).startswith("agent:main") and data.get("model") != self.model:
            self.model = data.get("model")
            return [Text.assemble((f"  {self.g.info} model ", "leo.muted"), (str(self.model), "leo.accent"))]

    def on_agent_step(self, data):
        out, agent = [], data.get("agent") or "main"
        stage = f"agent:{agent}:{data.get('step')}"
        self.phase = "running" if data.get("tools") else self.phase
        if stage in self.streamed:  # Its text was printed as it was written: print the rest, never all of it again.
            out += self.flush(stage)
            self.answer = self.streamed.pop(stage)
            self.printed.discard(stage)
        elif agent == "main" and data.get("text") and data.get("tools"):
            # Thinking out loud between tool calls, a step back from the answer; the final answer comes with done.
            out.append(Padding(Markdown(data["text"], code_theme=theme.code(), style="leo.muted"), (0, 0, 0, 2)))
        calls = data.get("tools") or []
        self.parallel[agent] = sum(1 for call in calls if call["name"] != "todo_write")
        for call in calls:
            summary = f"({clip(call['summary'], 100)})" if call.get("summary") else ""
            self.activity = self.doing[agent] = call["name"] + summary
            if call["name"] == "todo_write":
                continue  # The plan itself is shown by its todos event.
            head = self.step_prefix(agent)
            head.append(f"{self.g.dot} ", style="leo.lead" if agent == "main" else "leo.accent")
            body = Text(call["name"], style="bold")
            if call["name"] == "delegate":
                # T2: the sub-agent line that follows gives the whole task; here only who gets it.
                who = str(call.get("summary") or "").split(":", 1)[0].strip() or "sub-agent"
                body.append(f" {self.g.arrow} {who}", style="leo.accent")
            else:
                body.append(summary)
            out.append(self.hang(head, body))
        return out

    def on_agent_tool(self, data):
        output = str(data.get("output") or "")
        lines, name, agent = output.splitlines(), data.get("name"), data.get("agent") or "main"
        if name == "todo_write" and data.get("ok"):
            return []  # The plan was just shown.
        prefix = self.result_prefix(agent)
        hook = f"{self.g.hook} "
        if self.parallel.get(agent, 0) > 1:  # Several calls ran at once: say which one this result is for.
            label = data.get("summary") if len(data.get("summary") or "") > 1 else name  # "list_files" says more than ".".
            hook += f"{clip(label, 40)} {self.g.sep} "
        if not data.get("ok"):
            return [self.hang(prefix + Text(hook, style="leo.error"), Text(f"{self.g.fail} {clip(output, 160)}", style="leo.error"))]
        if name == "bash" and lines:
            body = [l for l in lines[1:] if l.strip() and l.strip() != "(no output)"]
            failed = not lines[0].startswith("exit code 0")
            note = lines[0] + (f" {self.g.sep} {plural(len(body), 'line')} of output" if body else "")
            out = [self.hang(prefix + Text(hook, style="leo.warn" if failed else "leo.muted"),
                             Text(f"{self.g.fail} {note}", style="leo.warn") if failed else Text(note, style="leo.muted"))]
            shown = body[-6:] if failed else body[-3:]  # The end of the output says how it went.
            for line in shown:
                out.append(self.hang(prefix + Text("    "), Text(clip(line, 160), style="leo.muted")))
            return out
        if name == "read_file":
            read = [l for l in lines if l[:1].isdigit()]
            return [prefix + Text(f"{hook}{plural(len(read), 'line') if read else clip(output, 140)}", style="leo.muted")]
        if lines and lines[0].startswith("[MCP result from"):  # The note for the model, not for you.
            lines = lines[1:]
        if name == "list_files" and len(lines) > 1:
            entries = [l for l in lines if not l.startswith("…")]
            return [prefix + Text(f"{hook}{plural(len(entries), 'entry', 'entries')}", style="leo.muted")]
        return [self.hang(prefix + Text(hook, style="leo.muted"), Text(clip(lines[0] if lines else 'done', 140), style="leo.muted"))]

    def on_todos(self, data):
        items = data.get("items") or []
        if not items:
            return []
        done = sum(1 for item in items if item["status"] == "completed")
        filled = round(20 * done / len(items))
        out = [Text.assemble(("  Plan ", "bold"), (self.g.bar * filled, "leo.ok"), (self.g.track * (20 - filled), "leo.border"),
                             (f" {done}/{len(items)}", "leo.muted"))]
        for item in items:
            if item["status"] == "completed":
                out.append(self.hang(Text(f"  {self.g.ok} ", style="leo.muted"), Text(item["content"], style="leo.muted")))
            elif item["status"] == "in_progress":
                out.append(self.hang(Text(f"  {self.g.now} ", style="leo.accent"), Text(item["content"], style="bold")))
            else:
                out.append(self.hang(Text(f"  {self.g.idle} "), Text(item["content"])))
        return out

    def on_subagent(self, data):
        tag = self.tag(data["agent"])
        if data.get("status") == "started":
            return [self.hang(Text(f"  {self.g.agent} ", style="leo.accent"),
                              Text.assemble((f"{data.get('skill') or 'general'} sub-agent ", "bold"), (tag, "leo.accent"), "  ",
                                            clip(data.get("task", ""), 160)))]
        return [self.hang(Text(f"  {self.g.agent} ", style="leo.accent"),
                          Text.assemble((f"{tag} finished", "leo.accent"), "  ", (clip(data.get("report", ""), 140), "leo.muted")))]

    def on_compacted(self, data):
        return [self.line(self.g.info, "older steps were summarized to save context")]

    def on_budget(self, data):
        self.budget = data

    def on_quota(self, data):
        self.ratelimits[data["model"]] = data
        if data.get("message"):
            return  # The accompanying warning already prints the tree decision.
        model = data["model"]
        reset = data.get("resets_at")
        back = f", back {datetime.fromtimestamp(reset):%H:%M}" if reset else ""
        message = (f"{model} · {data['left']:g} {data['unit'].replace('_', ' ')} left"
                   if data["reason"] == "low" else f"{model} skipped due to a provider limit{back}")
        return [self.line(self.g.warn, clip(message, max(self.console.width - 6, 20)), "leo.muted")]

    def on_warning(self, data):
        message = short_warning(str(data.get("message", "")), self.g)
        return [self.line(self.g.warn, clip(message, max(self.console.width - 6, 20)), "leo.warn")]

    def on_steer(self, data):
        return [self.hang(Text(f"  {self.g.prompt} you: ", style="leo.accent"), Text(clip(data.get("message", ""), 160), style="leo.muted"))]

    def on_approval_resolved(self, data):
        kind = data.get("kind")
        what = f"{KINDS.get(kind, kind)} " if kind else ""
        if data.get("approved"):
            return [self.line(self.g.ok, f"{what}approved", "leo.ok")]
        return [self.line(self.g.fail, f"{what}declined", "leo.warn")]

    def on_done(self, data):
        status, out = data.get("status"), []
        for stage in list(self.pending):
            out += self.flush(stage)
        if status == "completed" and data.get("output"):
            streamed, output = (self.answer or "").strip(), data["output"].strip()
            if streamed and output.startswith(streamed):  # It streamed in already; only what the engine added is new.
                rest = output[len(streamed):].strip()
                out += [Text(""), Markdown(rest, code_theme=theme.code()), Text("")] if rest else [Text("")]
            else:
                out += [Text(""), Markdown(data["output"], code_theme=theme.code()), Text("")]
        elif status == "failed":
            out.append(Text(f"{self.g.fail} {data.get('error') or 'The run failed'}", style="leo.error"))
        elif status == "cancelled":
            out.append(Text(f"{self.g.warn} Stopped.", style="leo.warn"))
        out.append(self.footer(data))
        self.budget = {}
        self.ratelimits = {}
        self.started = self.activity = self.answer = self.phase = None
        self.pending, self.streamed, self.printed = {}, {}, set()
        self.tree, self.doing = {}, {}
        return out

    def footer(self, data):
        """The rule that ends a turn: how it ended, and what it cost."""
        status = data.get("status")
        glyph, word, style = {"completed": (self.g.ok, "done", "leo.ok"), "failed": (self.g.fail, "failed", "leo.error"),
                              "cancelled": (self.g.warn, "stopped", "leo.warn")}.get(status, (self.g.info, str(status), "leo.muted"))
        title = Text.assemble((f" {glyph} {word}", style))
        seconds = time.monotonic() - self.started if self.started is not None else None
        seconds = seconds if seconds is not None and seconds >= 1 else None  # An instant turn needs no clock.
        if (data.get("usage") or {}).get("calls"):
            title.append(f" {self.g.sep} {usage_line(data['usage'], seconds, self.g.sep)}", style="leo.muted")
        elif seconds is not None:
            title.append(f" {self.g.sep} {duration(seconds)}", style="leo.muted")
        title.append(" ")
        return Rule(title, align="left", style="leo.border", characters=self.g.rule)


def tree_panel(run, store, g, width, always=False):
    """A run's tree with what each agent used. Without `always`, None
    when the root worked alone. None for a run that is not a tree."""
    nodes = treeview.nodes_of(run)
    if not nodes or (len(nodes) < 2 and not always):
        return None
    usage = treeview.agent_usage(store.call_rows(run["id"]))
    art = treeview.branch_art(nodes, usage, g, width, run["status"])
    parts = [Text.assemble(("Agent tree of the latest task", "leo.title"),
                           (f"  {g.sep}  {treeview.totals_line(nodes, usage, run['status'], g.sep)}", "leo.muted")), art]
    if len(nodes) < 2:
        parts.append(Text(treeview.alone_note(run), style="leo.muted"))
    return Group(*parts)


def models_table(store, uid, g=None, query='', synced=None):
    from backend.providers import quota_group
    from .views import ModelList

    connections = store.list_connections(uid)
    # Filtering the visible model list must not change the count for a shared allowance.
    groups = {}
    for c in connections:
        if c["name"].partition(" · ")[0] == "OpenRouter" and c["free"] and not c["local"]:
            key = quota_group(c)
            if key:
                groups.setdefault(key, set()).add(c["model"])
    now = time.time()
    day_start = now - now % 86400
    blocked = store.blocked_quotas(uid) if groups else {}
    request_quotas = {}
    for key, models in groups.items():
        limit = store.quota_limit(key, uid)
        used = store.requests_since(models, day_start, uid)
        request_quotas[key] = (used, limit, blocked.get(key))
    if not (synced or {}).get("allowances"):
        local = store.allowance_report(uid)
        if any(group["allowances"] for group in local["groups"]):
            synced = {**(synced or {}), "allowances": local, "allowances_offline": True}
    return ModelList(connections, g or glyphs(), query, request_quotas=request_quotas, synced=synced)
