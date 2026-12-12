"""The terminal: what the agent is doing, approval questions, and the prompt.

Events come from the local store, the same event log the web app streams, so this module only reads and renders them.
The prompt stays usable while sessions work: typing steers the current one, Esc stops it, a status bar lists every
session, and an approval question takes over the prompt as soon as the current session asks one.

The visual grammar, used everywhere:

    ● tool(argument)              a step of the lead agent
      └ result                    its result (✗ when it failed)
      │ #1a2b ● tool(argument)    a step of sub-agent 1a2b, on its rail
      ▲ warning   ◇ note   ✔ ok   ✗ error
    ── ✔ done · 7 calls · 12.9K tokens · $0.0123 · 42s ──   the end of a turn

Text that came from outside (paths, commands, model output) is always printed as Text, never as Rich markup, so a
"[y]" or "[add]" in it shows as typed.
"""
import asyncio
import difflib
from datetime import datetime

from .views import allowance_group, allowance_label, current_allowances
import os
import shutil
import sys
import time

from prompt_toolkit import PromptSession
from prompt_toolkit.application import get_app, get_app_session
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import DynamicStyle
from prompt_toolkit.utils import get_cwidth
from rich import box
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from . import NAME, theme, treeview
from .account import AccountError
from .mentions import attach

# Moved to their own modules (design review T8). Re-exported, so `from leo_cli.ui import X` and patches on leo_cli.ui keep working.
from .render import ASCII, BANNER, banner, clip, clip_left, duration, glyphs, home_path, key_hint, KINDS, LETTERS, LOGO_WIDTH, models_table, money, plural, Renderer, short_warning, split_blocks, suggested_prefix, TERMINAL, tokens, tree_panel, UNICODE, usage_line  # noqa: F401
from .approval import ANSWERS, answers, approval_hint, approval_view, CHOICES, choices_text, choose_answer, DIFF_LINES, menu_labels, menu_options, parse_answer, PREVIEW_LINES, remembers  # noqa: F401
from .pickers import choose_theme, pick, pick_many, theme_preview  # noqa: F401
from .toolbar import fit, liquid_wave, shimmer, SlashCompleter, SUBCOMMANDS  # noqa: F401

INTERRUPTED = "\0interrupted"  # The prompt was closed to show an approval question.


HELP = [
    ("Sessions", [("/new [NAME] [--worktree]", "start another session, e.g. /new frontend (its own git worktree with --worktree)"),
                  ("/rename NAME", "name this session, so /switch NAME and /resume NAME find it"),
                  ("/sessions", "list sessions in this window"), ("/switch N|NAME", "show session N (reopens a saved one)"),
                  ("/resume [N|NAME]", "list earlier sessions on this folder, or reopen one"),
                  ("/cd PATH", "work on another folder in this window"), ("/clear", "start over in this session"),
                  ("/retry", "send your last task again"), ("/tree", "draw the agents of the latest task as a tree")]),
    ("Workspace", [("!command", "run a shell command in this folder, e.g. !git status"),
                   ("/diff [path]", "what changed in this folder since the last commit"),
                   ("/voice", "speak your message: records until Enter, then types what it heard"),
                   ("/copy", "copy the last answer to the clipboard"), ("/status", "the welcome card: project, models, mode")]),
    ("Models and account", [("/models [add]", "list your models, or add some (account sign-in or API key)"),
                            ("/sync", "fetch model changes made on the website"), ("/cost", "tokens and cost of this session"),
                            ("/usage [7d|30d|device]", "account calls, tokens, cost and allowances"),
                            ("/context", "open the tool and skill graph and context window breakdown"),
                            ("/mcp", "MCP servers: L.E.O. Chat's connectors and the CLI's own"),
                            ("/login [server]", "sign in in the browser (another account or server)"),
                            ("/logout", "sign out and remove the synced models")]),
    ("Settings", [("/autorun on|off [--save]", "run edits and commands without asking (risky ones still ask)"),
                  ("/trust [on|off]", "load this folder's own skills, commands, and MCP servers"),
                  ("/theme [name]", "change the colours (dark, light, contrast, terminal, mono)")]),
    ("L.E.O.", [("/help", "this list"), ("/exit", "quit (Ctrl-C twice also quits)")]),
]
KEYS = [("Enter", "send a task; while the agent works, your message steers it"), ("Esc", "stop the current task"),
        ("@path", "attach a file's text or a folder's listing to your message, e.g. @src/app.py"),
        ("Tab", "complete a /command or an @path"), ("Up", "earlier messages"), ("Ctrl-L", "clear the screen"),
        ("Ctrl-C x2", "quit; unfinished sessions keep their progress")]


async def run_shell(command, cwd, timeout=60):
    """(exit code, output) of a command (a list runs without a shell, a string through one); exit code None on timeout,
    127 when the program is missing."""
    try:
        if isinstance(command, str):
            process = await asyncio.create_subprocess_shell(command, cwd=cwd, stdout=asyncio.subprocess.PIPE,
                                                            stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL)
        else:
            process = await asyncio.create_subprocess_exec(*command, cwd=cwd, stdout=asyncio.subprocess.PIPE,
                                                           stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL)
    except FileNotFoundError:
        return 127, ""
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None, ""
    return process.returncode, output.decode("utf-8", "replace")


async def copy_to_clipboard(text):
    """Put text on the system clipboard; False when no clipboard tool is installed."""
    for tool in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["clip.exe"], ["clip"]):
        if not shutil.which(tool[0]):
            continue
        process = await asyncio.create_subprocess_exec(*tool, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
                                                       stderr=asyncio.subprocess.DEVNULL)
        await process.communicate(text.encode())
        if process.returncode == 0:
            return True
    return False


class App:
    """The interactive session: prompt, background event printing, approvals, and slash commands."""

    def __init__(self, sessions, account, console=None):
        self.sessions, self.account = sessions, account
        self.console = theme.apply(console or Console())
        self.renderer = Renderer(self.console, sessions.project)
        self.cursors, self.notified, self.saved_text, self.last_interrupt = {}, set(), "", 0.0
        self.last_task = self.last_answer = None  # For /retry and /copy.
        self.opened = time.monotonic()  # For the summary on the way out.
        self.prompt = None
        self.page_open = False
        self.page_notifications = []
        self._commands = (0.0, [])
        self._node_usage = (0.0, None, {})

    @property
    def g(self):
        return self.renderer.g

    def root(self):
        """The folder the current session works in (its worktree, if it has one)."""
        current = self.sessions.current
        return current.root if current else self.sessions.project

    # -- printing -----------------------------------------------------------------

    def say(self, text, style="leo.muted"):
        """One line; ok, warning, and error lines get their symbol."""
        glyph = {"leo.ok": self.g.ok, "leo.warn": self.g.warn, "leo.error": self.g.fail}.get(style)
        self.console.print(Text(f"{glyph} {text}" if glyph else str(text), style=style))

    def notify(self, session, message):
        if self.page_open:
            self.page_notifications.append((session, message))
            return
        prefix = f"[{session.number}] " if session is not None and len(self.sessions.items) > 1 else ""
        self.say(prefix + message, "leo.warn")

    def answer(self, markdown):
        self.console.print(Markdown(markdown, code_theme=theme.code()))

    def follow(self, session):
        """Print new events: the current session in full, others only when they need you or finish."""
        if not session.run_id:
            return
        cursor = self.cursors.get(session.run_id, 0)
        while True:
            batch = self.sessions.events(session, cursor)
            for event in batch:
                cursor = event["id"]
                if session is self.sessions.current:
                    self.renderer.event(event["kind"], event["data"])
                    if event["kind"] == "done":
                        self.last_answer = event["data"].get("output") or self.last_answer
                        tree = tree_panel(session.run, self.sessions.store, self.g, self.console.width)
                        if tree:
                            self.console.print(tree)
                elif event["kind"] == "approval":
                    self.say(f"Session {session.number} is waiting for your approval: /switch {session.number}", "leo.warn")
                elif event["kind"] == "done":
                    self.say(f"Session {session.number} {event['data'].get('status')}: /switch {session.number} to see it", "leo.warn")
            self.cursors[session.run_id] = cursor
            if len(batch) < 200:
                return

    def skip_history(self, session):
        """Show only what happens from now on (used when reopening or switching to a session)."""
        if session.run_id:
            events = self.sessions.store.get_events(session.run_id, self.cursors.get(session.run_id, 0))
            while events:
                self.cursors[session.run_id] = events[-1]["id"]
                events = self.sessions.store.get_events(session.run_id, self.cursors[session.run_id])

    async def watch(self):
        previous = None
        while True:
            try:
                if self.page_open:
                    await asyncio.sleep(0.15)
                    continue
                for session in list(self.sessions.items):
                    self.follow(session)
                current = self.sessions.current
                approval = current.approval if current else None
                if approval and approval["id"] not in self.notified and self.prompt and self.prompt.app.is_running:
                    # Close the prompt (keeping what was typed) so the loop can ask the question.
                    self.saved_text = self.prompt.default_buffer.text
                    self.interrupt(self.prompt.app)
                state = tuple((s.number, s.status, s.title, bool(s.approval)) for s in self.sessions.items)
                if self.prompt and self.prompt.app.is_running and (self.busy() or state != previous):
                    self.prompt.app.invalidate()
                previous = state
            except Exception as exc:  # Printing must never take the session down.
                self.say(f"(display error: {exc})", "leo.error")
            await asyncio.sleep(0.15)

    # -- prompt -------------------------------------------------------------------

    @staticmethod
    def interrupt(app):
        """Close the prompt to show something else, leaving no half-typed prompt line behind on the screen."""
        app.erase_when_done = True
        app.exit(result=INTERRUPTED)

    def busy(self):
        current = self.sessions.current
        return bool(current and current.busy)

    def completes_while_typing(self):
        """Not while the agent works (Tab still completes): the room that keeps free for the menu is the tree's."""
        return not self.busy()

    def size(self):
        """The terminal's columns and rows."""
        try:
            found = get_app().output.get_size()
            return found.columns, found.rows
        except Exception:
            found = shutil.get_terminal_size()
            return found.columns, getattr(found, "lines", 24)

    def node_usage(self):
        """What each agent of the current run has used, looked up at most once a second: this runs on every redraw."""
        current = self.sessions.current
        run_id = current.run_id if current else None
        stamp, known, usage = self._node_usage
        if known != run_id or time.monotonic() - stamp > 1:
            usage = treeview.agent_usage(self.sessions.store.call_rows(run_id)) if run_id else {}
            self._node_usage = (time.monotonic(), run_id, usage)
        live_usage = {key: dict(value) for key, value in usage.items()}
        for node_id, node in self.renderer.tree.items():
            reading = self.renderer.ratelimits.get(node.get("model"))
            if node_id in live_usage and reading and reading["state"] == "low":
                live_usage[node_id]["allowance"] = allowance_label(
                    {**reading, "limit": None, "source": "headers"}, compact=True)
        return live_usage

    def message(self):
        if self.busy():
            width, height = self.size()
            tree = treeview.live(self.renderer.tree, self.node_usage(), width, height, self.g, int(time.monotonic() * 8), self.renderer.doing)
            return tree + [("class:prompt.steer", f"steer {self.g.prompt} ")]
        return [("class:prompt", f"{self.g.prompt} ")]

    def placeholder(self):
        if self.busy():
            return [("class:placeholder", "type to steer the agent · Esc stops it")]
        return [("class:placeholder", "describe a task · @ attaches a file · / for commands")]

    def live(self, width):
        """While the current session works: a rolling wave, what it is doing (shimmering), how long, and the line the
        agent is writing right now."""
        frame, r = int(time.monotonic() * 12), self.renderer
        seconds = time.monotonic() - r.started if r.started else 0
        if r.phase == "writing" and r.preview:
            label = "Writing"
        elif r.phase == "running" and r.activity:
            label = f"Running {clip(r.activity, 48)}"
        else:
            label = "Thinking"
        line = [("", " ")] + liquid_wave(self.g, frame) + [("", "  ")] + shimmer(label + "…", frame)
        line.append(("class:tb", f"  {duration(seconds)}" if seconds >= 1 else ""))
        if r.budget:
            c, t, cost = (r.budget[k] for k in ("calls", "tokens", "cost"))
            line.append(("class:tb", f"  {c[0]}/{c[1]} calls · {tokens(t[0])}/{tokens(t[1])} tok · ${cost[0]:.2f}/${cost[1]:.2f}"))
        if r.phase == "writing" and r.preview:
            line.append(("class:tb", f"  {self.g.sep}  "))
            line.append(("class:placeholder", r.preview))
        return fit(line, width - 1)

    def toolbar(self):
        """Every session with its state on the left, the mode and the keys that matter now on the right; above them,
        while the agent works, a live line with what it is doing."""
        g, left = self.g, [("class:tb", " ")]
        spin = g.spinner[int(time.monotonic() * 8) % len(g.spinner)]
        for session in self.sessions.items:
            current = session is self.sessions.current
            if session.approval:
                left += [("class:tb.wait", f" {g.warn} {session.number} needs approval "), ("class:tb", "  ")]
                continue
            icon, style = ((spin, "class:tb.spin") if session.busy else
                           (g.ok, "class:tb.ok") if session.status == "completed" else
                           (g.fail, "class:tb.error") if session.status in ("failed", "cancelled") else (g.idle, "class:tb"))
            left += [(style, f"{icon} "), ("class:tb.current" if current else "class:tb", f"{session.number} {clip(session.title or 'new', 24)}")]
            if current:
                detail = clip(self.renderer.activity, 40) if session.busy and self.renderer.activity else session.status
                left.append(("class:tb", f" · {detail}" + (f" · {session.branch}" if session.branch else "")))
            left.append(("class:tb", "  "))
        if not self.sessions.items:
            left.append(("class:tb", "no session yet"))
        try:
            width = get_app().output.get_size().columns
        except Exception:
            width = shutil.get_terminal_size().columns
        keys = ([("class:tb.key", "esc"), ("class:tb", " stop  "), ("class:tb.key", "enter"), ("class:tb", " steer ")] if self.busy() else
                [("class:tb.key", "/help"), ("class:tb", "  "), ("class:tb.key", "tab"), ("class:tb", " complete ")])
        if width < 36:
            keys = [('class:tb.key', 'esc stop' if self.busy() else '/help')]
        mode = [("class:tb.autorun", "autorun on"), ("class:tb", "  ")] if self.sessions.policy.autorun and width >= 50 else []
        if not mode and width >= 80:
            mode = [("class:tb", "asks before edits"), ("class:tb", "  ")]
        right = mode + keys
        if self.busy() and self.renderer.model:
            group = allowance_group(self.account.config().get("allowances"), self.renderer.model)
            rows = current_allowances(group)
            recent = self.renderer.ratelimits.get(self.renderer.model)
            if recent and (not recent["resets_at"] or recent["resets_at"] > time.time()):
                rows.append({**recent, "limit": recent.get("limit"), "source": "learned"})
            if rows:
                priority = {"blocked": 0, "low": 1, "ok": 2, "unknown": 3}
                row = min(rows, key=lambda a: priority.get(a.get("state"), 3))
                status = row["state"]
                if status != "unknown":
                    style = {"blocked": "class:tb.error", "low": "class:tb.autorun", "ok": "class:tb.ok"}[status]
                    plain = g.dot != UNICODE["dot"] or theme.current() == "mono"
                    marker = {"blocked": "×", "low": "!", "ok": ""}[status] if plain else "◆"
                    reset = row["resets_at"]
                    label = "blocked" + (f" {datetime.fromtimestamp(reset):%H:%M}" if reset else "") if status == "blocked" else allowance_label(row, compact=True)
                    chip = f"{marker + ' ' if marker else ''}{label}  "
                    if sum(get_cwidth(t) for _, t in left + right) + get_cwidth(chip) + 2 <= width:
                        right.insert(0, (style, chip))
        # The sessions give way first on a narrow terminal: the keys that work now must stay visible.
        left = fit(left, max(width - get_cwidth("".join(t for _, t in right)) - 2, 0))
        gap = width - sum(get_cwidth(t) for _, t in left + right) - 1
        bar = fit(left + [("class:tb", " " * max(gap, 0))] + right, max(width, 0))
        return self.live(width) + [("", "\n")] + bar if self.busy() else bar

    def command_list(self):
        """Built-in commands, then your skills and command files (looked up again every few seconds)."""
        stamp, cached = self._commands
        if time.monotonic() - stamp > 5:
            skills, commands = self.sessions.skills.discover(), self.sessions.skills.commands()
            cached = [(f"/{name}", (skills.get(name) or {}).get("description") or f"command file {commands[name].name}")
                      for name in sorted(set(skills) | set(commands))]
            self._commands = (time.monotonic(), cached)
        return [row for _, rows in HELP for row in rows] + cached

    def keys(self):
        bindings = KeyBindings()

        @bindings.add("escape", eager=True, filter=Condition(lambda: bool(self.sessions.current and
                                                                          (self.sessions.current.busy or self.sessions.current.approval))))
        def _stop(event):
            if self.sessions.stop(self.sessions.current):
                self.say("Stopping…", "leo.warn")

        @bindings.add("c-l")
        def _clear(event):
            event.app.renderer.clear()

        @bindings.add("c-c")
        def _interrupt(event):
            buffer = event.app.current_buffer
            if buffer.text:
                buffer.reset()
            elif time.monotonic() - self.last_interrupt < 2:
                event.app.exit(exception=EOFError())
            else:
                self.last_interrupt = time.monotonic()
                self.say("Press Ctrl-C again to quit (sessions keep their progress: leocode resume).", "leo.warn")

        return bindings

    async def run(self):
        color, width = self.console.color_system, shutil.get_terminal_size().columns
        with patch_stdout(raw=True):
            # Print through prompt_toolkit's stdout, so output appears above the prompt instead of through it.
            self.console = theme.apply(Console(file=sys.stdout, force_terminal=True, color_system=color or "standard", width=width))
            self.renderer = Renderer(self.console, self.sessions.project)
            self.sessions.notify = self.notify
            self.prompt = PromptSession(history=FileHistory(str(self.account.home / "history")), key_bindings=self.keys(),
                                        bottom_toolbar=self.toolbar, refresh_interval=None, style=DynamicStyle(theme.prompt_style),
                                        completer=SlashCompleter(self), complete_while_typing=Condition(self.completes_while_typing),
                                        placeholder=self.placeholder, input=get_app_session().input, output=get_app_session().output)
            self.prompt.app.ttimeoutlen = 0.1  # Distinguish Esc from terminal key sequences without a half-second pause.
            watcher = asyncio.create_task(self.watch())
            try:
                await self.loop()
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
                await self.sessions.close()
        # The console above wrote through prompt_toolkit's stdout, which is closed now.
        self.console = theme.apply(Console(force_terminal=True, color_system=color or "standard", width=width))
        self.console.print(self.goodbye())
        if any(s.status in ("running", "queued", "waiting") for s in self.sessions.items):
            self.say("Unfinished sessions keep their progress; continue with: leocode resume")

    def goodbye(self):
        """The line printed on the way out: what this window did and what it cost."""
        calls = inputs = outputs = 0
        cost, tasks = 0.0, 0
        for session in self.sessions.items:
            totals = self.sessions.cost(session) or {}
            calls += totals.get("calls") or 0
            inputs += totals.get("input_tokens") or 0
            outputs += totals.get("output_tokens") or 0
            cost += totals.get("cost") or 0
            tasks += 1 if session.run_id else 0
        g = self.g
        parts = [plural(tasks, "session")] if tasks else []
        if calls:
            parts += [plural(calls, "call"), f"{tokens(inputs + outputs)} tokens", money(cost)]
        parts.append(duration(time.monotonic() - self.opened))
        sign = "✦" if g.dot == UNICODE["dot"] else "*"
        return Text.assemble((f"\n {sign} ", "leo.accent"), ("see you", "leo.title"), (f"  {g.sep}  " + f" {g.sep} ".join(parts), "leo.muted"))

    async def loop(self):
        while True:
            current = self.sessions.current
            approval = current.approval if current else None
            if approval and approval["id"] not in self.notified:
                await self.ask(current, approval)
                continue
            text, self.saved_text = self.saved_text, ""
            self.prompt.app.erase_when_done = False  # A sent message stays on the screen, above what it started.
            try:
                text = await self.prompt.prompt_async(self.message, default=text)
            except EOFError:
                return
            except KeyboardInterrupt:
                continue
            if text == INTERRUPTED:
                continue
            text = text.strip()
            if not text:
                continue
            try:
                if text.startswith("/"):
                    if await self.command(text) == "exit":
                        return
                    continue
                if text.startswith("!"):
                    await self.shell(text[1:].strip())
                    continue
                await self.submit(text)
            except Exception as exc:  # One failed command must not close the window and every session in it.
                self.say(f"{text.split()[0] if text.startswith('/') else 'That message'} failed: {exc}", "leo.error")

    async def ask(self, session, approval):
        """Show an approval menu. Esc stops the run while No declines the action."""
        self.notified.add(approval["id"])
        self.console.print(approval_view(approval, unicode=self.g.dot == UNICODE["dot"], width=self.console.width))
        command = (approval.get("detail") or {}).get("command") if approval.get("kind") == "command" else None
        prefix = suggested_prefix(command) if command else None
        decision = await choose_answer(approval, prefix, self.g, escape="stop")
        if decision == "stop":
            if self.sessions.stop(session):
                self.say("Stopping…", "leo.warn")
            return
        if session.approval and session.approval["id"] == approval["id"]:
            self.sessions.answer(session, decision, prefix if decision in ("session", "project") else None)

    async def submit(self, text):
        session = self.sessions.current or await self.sessions.open()
        if not (session.busy or session.approval):
            self.last_task = text
        text, notes = attach(text, session.root)
        for note in notes:
            self.console.print(self.renderer.line(self.g.info, f"attached {note}"))
        if session.busy or session.approval:
            # A message sent while the agent works, or just as it asks a question, steers it: it reads the message
            # before its next step. (A new run cannot start while this one waits for an answer.)
            self.sessions.steer(session, text)
            return
        await self.sessions.send(session, text)

    # -- slash commands -------------------------------------------------------------

    async def command(self, text):
        name, _, arguments = text[1:].partition(" ")
        arguments = arguments.strip()
        handler = getattr(self, f"cmd_{name}", None) if name.isidentifier() else None  # Skill names with dashes are never built-ins.
        if handler:
            return await handler(arguments)
        expanded = self.sessions.skills.expand(name, arguments)
        if expanded is None:
            names = [usage.split()[0].lstrip('/') for usage, _ in self.command_list()]
            closest = difflib.get_close_matches(name, names, n=1, cutoff=.6)
            hint = f'Did you mean /{closest[0]}? ' if closest else ''
            self.say(f"Unknown command /{name}. {hint}/help lists commands.", "leo.error")
            return None
        await self.submit(expanded)

    async def cmd_help(self, arguments):
        from .views import help_section
        query, g = arguments.lower().strip(), self.g
        width = min(self.console.width, 100)
        inner = width - 6
        parts = [Text.assemble(("Type ", "leo.muted"), ("/", "leo.accent"), (" to browse commands, ", "leo.muted"), ("Tab", "leo.accent"),
                               (" completes names and @paths.", "leo.muted")), Text("")]
        found = 0
        for title, rows in HELP:
            visible = [(usage, description) for usage, description in rows if not query or query in f'{title} {usage} {description}'.lower()]
            if visible:
                found += 1
                parts += [help_section(f"{g.agent} {title}", visible, inner), Text('')]
        mine = self.command_list()[sum(len(rows) for _, rows in HELP):]
        if query:
            mine = [(usage, description) for usage, description in mine if query in f'{usage} {description}'.lower()]
        if mine:
            found += 1
            parts += [help_section(f'{g.agent} Your skills and commands', mine, inner), Text('')]
        if not query:
            parts += [help_section(f'{g.agent} Keys', KEYS, inner)]
        elif not found:
            parts += [Text(f'No commands match {arguments!r}. Use /help to see all commands.', style='leo.muted')]
        if isinstance(parts[-1], Text) and not parts[-1].plain:
            parts.pop()  # No blank line above the border.
        title = Text.assemble((f" {NAME} ", "leo.title"), ("· commands ", "leo.muted"))
        if query:
            title.append(f"matching {arguments!r} ", style="leo.muted")
        self.console.print(Panel(Group(*parts), box=g.box, border_style="leo.border", title=title, title_align="left",
                                 padding=(1, 2), width=width))

    async def cmd_status(self, arguments):
        from .app import welcome  # app imports this module.
        self.console.print(welcome(self.account, self.sessions, width=self.console.width, unicode=self.g.dot == UNICODE["dot"]))

    async def cmd_retry(self, arguments):
        if not self.last_task:
            self.say("Nothing to retry yet: send a task first.")
            return
        current = self.sessions.current
        if current and (current.busy or current.approval):
            self.say("This session is still working; stop it with Esc first.", "leo.error")
            return
        self.console.print(Text.assemble((f"{self.g.prompt} ", "leo.accent"), (self.last_task, "bold")))
        await self.submit(self.last_task)

    async def cmd_copy(self, arguments):
        text = self.last_answer
        if not text:
            current = self.sessions.current
            conversation = self.sessions.store.conversation(current.id, self.sessions.uid) if current and current.id else None
            last = next((m for m in reversed(conversation["messages"]) if m["role"] == "assistant"), None) if conversation else None
            text = last["content"] if last else None
        if not text:
            self.say("No answer to copy yet.")
            return
        if await copy_to_clipboard(text):
            self.say(f"Copied the last answer ({plural(len(text.splitlines()) or 1, 'line')}).", "leo.ok")
        else:
            self.say("No clipboard tool found (pbcopy, wl-copy, xclip, xsel, or clip).", "leo.error")

    async def cmd_voice(self, arguments):
        from . import voice

        try:
            voice.settings()  # Fail before recording when there is nothing to transcribe with.
            recorder = voice.Recorder()
            self.say(f"Recording… speak, then press Enter to stop (up to {voice.MAX_SECONDS}s).", "leo.accent")
            try:
                await asyncio.wait_for(PromptSession(input=get_app_session().input, output=get_app_session().output)
                                       .prompt_async("● "), voice.MAX_SECONDS)
            except (asyncio.TimeoutError, EOFError, KeyboardInterrupt):
                pass
            finally:
                pcm = recorder.stop()
            self.say("Transcribing…")
            text = await voice.transcribe(pcm)
        except voice.VoiceError as exc:
            self.say(str(exc), "leo.error")
            return
        self.saved_text = text  # Fills the next prompt, so you can read and fix it before sending.
        self.say("Heard it. Edit if needed, then press Enter to send.", "leo.ok")

    async def cmd_diff(self, arguments):
        root = self.root()
        stat = await run_shell(["git", "diff", "--stat", "HEAD", "--", *arguments.split()], root)
        if stat[0] != 0:
            self.say("Not a git repository here, or git is not installed." if "not a git" in stat[1].lower() or stat[0] == 127
                     else stat[1].strip() or "git diff failed.", "leo.error")
            return
        untracked = (await run_shell(["git", "ls-files", "--others", "--exclude-standard", "--", *arguments.split()], root))[1].split()
        if not stat[1].strip() and not untracked:
            self.say("No changes since the last commit.", "leo.ok")
            return
        diff = (await run_shell(["git", "diff", "HEAD", "--", *arguments.split()], root))[1]
        lines = diff.splitlines()
        shown = "\n".join(lines[:400])
        parts = [Text(stat[1].rstrip(), style="leo.muted")] if stat[1].strip() else []
        if untracked:
            parts.append(Text(f"new, not yet tracked: {', '.join(untracked[:8])}{self.g.ellipsis if len(untracked) > 8 else ''}", style="leo.ok"))
        if shown:
            parts += [Text(""), Syntax(shown, "diff", theme=theme.code(), background_color="default", word_wrap=True)]
        if len(lines) > 400:
            parts.append(Text(f"{self.g.ellipsis} {len(lines) - 400} more lines; git diff shows them all", style="leo.muted"))
        self.console.print(Panel(Group(*parts), box=self.g.box, border_style="leo.border", title=Text(" diff ", style="leo.title"),
                                 title_align="left", padding=(0, 1)))

    async def shell(self, command):
        """`!command`: run it in the session's folder, as the user (no approval: they typed it), and show the output."""
        if not command:
            self.say("Usage: !command, e.g. !git status")
            return
        started = time.monotonic()
        code, output = await run_shell(command, self.root(), timeout=120)
        lines = output.rstrip().splitlines()
        body = Text("\n".join(lines[-200:]) if lines else "(no output)", style="" if lines else "leo.muted")
        if len(lines) > 200:
            body = Text.assemble((f"{self.g.ellipsis} {len(lines) - 200} earlier lines\n", "leo.muted"), body)
        ok = code == 0
        status = Text.assemble((f" {self.g.ok if ok else self.g.fail} ", "leo.ok" if ok else "leo.error"),
                               ("exit 0" if ok else "timed out" if code is None else f"exit {code}", "leo.ok" if ok else "leo.error"),
                               (f" {self.g.sep} {duration(time.monotonic() - started)} ", "leo.muted"))
        self.console.print(Panel(body, box=self.g.box, border_style="leo.border", title=Text(f" ! {clip(command, 60)} ", style="leo.accent"),
                                 title_align="left", subtitle=status, subtitle_align="right", padding=(0, 1)))

    async def cmd_exit(self, arguments):
        return "exit"

    cmd_quit = cmd_exit

    async def cmd_new(self, arguments):
        name = " ".join(word for word in arguments.split() if word != "--worktree")
        session = await self.sessions.open(worktree="--worktree" in arguments.split(), name=name or None)
        self.renderer.reset()
        where = f" on branch {session.branch} in {session.root}" if session.branch else ""
        called = f" ({name})" if name else ""
        self.say(f"Session {session.number}{called}{where}. Earlier sessions keep running; /sessions lists them, "
                 f"/switch {session.number} comes back here.", "leo.ok")

    async def cmd_rename(self, arguments):
        name = arguments.strip()
        if not name:
            self.say("Usage: /rename NAME, e.g. /rename backend", "leo.error")
            return
        session = self.sessions.current or await self.sessions.open()
        self.sessions.rename(session, name)
        self.say(f"Session {session.number} is now {name}: /switch {name} or /resume {name} finds it.", "leo.ok")

    def status_cell(self, session):
        if session.approval:
            return Text(f"{self.g.warn} needs approval", style="leo.warn")
        glyph, style = {"completed": (self.g.ok, "leo.ok"), "failed": (self.g.fail, "leo.error"), "cancelled": (self.g.warn, "leo.warn"),
                        "idle": (self.g.idle, "leo.muted")}.get(session.status, (self.g.dot, "leo.accent"))
        return Text(f"{glyph} {session.status}", style=style)

    async def cmd_sessions(self, arguments):
        if not self.sessions.items:
            self.say("No sessions yet: type a task to start one.")
            return
        table = Table(box=box.SIMPLE_HEAD, header_style="leo.muted", border_style="leo.border", pad_edge=False, show_edge=False)
        for column in ("", "#", "Session", "Status", "Branch"):
            table.add_column(column)
        for session in self.sessions.items:
            current = session is self.sessions.current
            table.add_row(Text(self.g.prompt if current else " ", style="leo.accent"), str(session.number),
                          Text(session.title or "new session", style="bold" if current else ""), self.status_cell(session),
                          Text(session.branch or "", style="leo.muted"))
        self.console.print(table)
        self.say("Show one with /switch N.")

    def open_session(self, query):
        """A session open in this window by its number or name (whole, start, or any part)."""
        query = query.strip().lower()
        if query.isdigit():
            return next((s for s in self.sessions.items if s.number == int(query)), None)
        for matches in (lambda title: title == query, lambda title: title.startswith(query), lambda title: query in title):
            found = next((s for s in self.sessions.items if query and matches((s.title or "").lower())), None)
            if found:
                return found
        return None

    async def cmd_switch(self, arguments):
        if not arguments:
            return await self.cmd_sessions(arguments)
        session = self.open_session(arguments)
        if not session:
            saved = self.sessions.find(arguments)  # Not open in this window: reopen it, as /resume would.
            if saved:
                return await self.reopen(saved["id"])
            self.say(f"No session {arguments} on this folder; /sessions lists this window's, /resume the saved ones.", "leo.error")
            return
        self.sessions.current = session
        self.renderer.reset()
        self.renderer.tree = dict(treeview.nodes_of(session.run))
        self.say(session.label(), "leo.ok")
        run = session.run
        if run and run["status"] in TERMINAL and run.get("output"):
            self.answer(run["output"])  # Its events went by while another session was shown.

    async def cmd_resume(self, arguments):
        if not arguments:
            history = self.sessions.history()
            if not history:
                self.say("No earlier sessions on this folder.")
                return
            table = Table(box=box.SIMPLE_HEAD, header_style="leo.muted", border_style="leo.border", pad_edge=False, show_edge=False)
            for column in ("#", "Session", "Last active", ""):
                table.add_column(column)
            here = {s.id for s in self.sessions.items}
            for item in history[:20]:  # Newest first; the numbers never change.
                table.add_row(Text(str(item["number"]), style="leo.accent"), Text(item["title"] or "untitled"),
                              Text(time.strftime("%d %b %H:%M", time.localtime(item["updated_at"])), style="leo.muted"),
                              Text("open here" if item["id"] in here else "", style="leo.muted"))
            self.console.print(table)
            self.say("Reopen one with /resume N or /resume NAME.")
            return
        item = self.sessions.find(arguments)
        if not item:
            self.say(f"No saved session {arguments} on this folder (see /resume).", "leo.error")
            return
        await self.reopen(item["id"])

    async def reopen(self, conversation_id):
        session = next((s for s in self.sessions.items if s.id == conversation_id), None)
        if session:
            self.sessions.current = session
        else:
            session = self.sessions.resume(conversation_id)
            self.skip_history(session)
        self.renderer.reset()
        conversation = self.sessions.store.conversation(conversation_id, self.sessions.uid)
        last = next((m for m in reversed(conversation["messages"]) if m["role"] == "assistant"), None) if conversation else None
        self.say(f"Resumed {session.number}: {session.title}", "leo.ok")
        if last:
            self.answer(last["content"])
        if session.elsewhere:
            self.say("Another leocode window was working on it seconds ago. If that window is open, follow it there "
                     "(a message sent here still steers it); if it closed, this window carries the task on within 30 seconds.",
                     "leo.warn")
        elif session.approval:
            self.say("It is waiting for your answer to a question; answer it here or in the window that asked.", "leo.warn")
        elif session.busy:
            self.say("Its last task was interrupted and continues now.", "leo.warn")

    async def cmd_cd(self, arguments):
        """Move this window to another folder: new sessions work there, with that folder's own rules and skills."""
        if not arguments:
            self.say(f"Working in {home_path(self.sessions.project)}. Usage: /cd PATH")
            return
        folder = os.path.expanduser(arguments.strip().strip('"'))
        folder = os.path.realpath(folder if os.path.isabs(folder) else os.path.join(self.root(), folder))
        if not os.path.isdir(folder):
            self.say(f"No such folder: {home_path(folder)}", "leo.error")
            return
        if any(s.busy or s.approval for s in self.sessions.items):
            self.say("A session is still working; stop it with Esc (or wait for it) before changing folders.", "leo.error")
            return
        from .sessions import Sessions  # sessions imports the engine; this module stays light.
        old = self.sessions
        await old.close()
        self.sessions = Sessions(self.account, folder, transport=old.transport, notify=old.notify)
        self.renderer = Renderer(self.console, folder)
        self.cursors, self._commands = {}, (0.0, [])
        mode = "autorun on" if self.sessions.policy.autorun else "asks before edits and commands"
        self.say(f"Now working in {home_path(folder)} ({mode}).", "leo.ok")
        if not self.sessions.trusted:
            self.say("This folder is not trusted, so its own skills, commands, and MCP servers are not loaded. /trust on loads them.",
                     "leo.warn")
        if old.items:
            self.say(f"Sessions on {home_path(old.project)} are saved; /cd back and /resume to reopen them.")

    async def cmd_clear(self, arguments):
        current = self.sessions.current
        if current and (current.busy or current.approval):
            self.say("This session is working; stop it with Esc first, or open another with /new.", "leo.error")
            return
        if current:
            self.sessions.clear(current)
        self.renderer.reset()
        self.say("Started over: the next message begins a new conversation.", "leo.ok")

    async def cmd_autorun(self, arguments):
        words = arguments.split()
        if not words or words[0] not in ("on", "off"):
            self.say(f"Autorun is {'on' if self.sessions.policy.autorun else 'off'}. Usage: /autorun on|off [--save]")
            return
        self.sessions.policy.set_autorun(words[0] == "on", remember="--save" in words)
        state = "on: edits and commands run without asking; risky commands, pushes, and skill installs still ask" if words[0] == "on" \
            else "off: edits and commands ask first"
        self.say(f"Autorun {state}{' (saved for this project)' if '--save' in words else ''}.", "leo.ok")

    async def cmd_trust(self, arguments):
        """Trust this folder (load its skills, command files, and MCP servers) or stop trusting it; saved in the user's config."""
        from .trust import Trust
        words = arguments.split()
        sessions = self.sessions
        if not words or words[0] not in ("on", "off"):
            state = "trusted: its skills, commands, and MCP servers load" if sessions.trusted else \
                "not trusted: its skills, commands, and MCP servers are not loaded"
            self.say(f"{home_path(sessions.project)} is {state}. Usage: /trust on|off")
            return
        on = words[0] == "on"
        Trust(self.account.home).update(sessions.project, trusted=on)
        sessions.trusted = sessions.skills.trusted = on
        restart = sessions.mcp.started and sessions.mcp.trusted != on
        sessions.mcp.trusted = on
        self.say(f"This folder is {'trusted' if on else 'no longer trusted'} (saved in your settings)."
                 + (" Its MCP servers change when leocode starts again." if restart else ""), "leo.ok")

    async def cmd_models(self, arguments):
        if arguments == "add":
            from .models import add_model  # models imports this module.
            try:
                await add_model(self.account, self.console, self.sessions.transport)
            except AccountError as exc:
                self.say(str(exc), "leo.error")
            return
        if arguments == "rerank":
            try:
                changed = (await self.account.rerank_models())["changed"]
            except AccountError as exc:
                self.say(str(exc), "leo.error")
                return
            self.say(f"Ranked {plural(changed, 'model')} of your signed-in accounts again." if changed else "The ranks of your signed-in accounts are up to date.", "leo.ok")
            return
        try:
            await self.account.sync_if_due()
        except AccountError as exc:
            self.say(str(exc), "leo.warn")
        config = self.account.config()
        if config.get("allowances") is not None:
            report = await self.account.read_allowances()
            config = {**config, "allowances": report}
            if report is None:
                config.update(allowances=self.sessions.store.allowance_report(self.sessions.uid), allowances_offline=True)
        self.console.print(models_table(self.sessions.store, self.sessions.uid, self.g, query=arguments, synced=config))
        self.say('/models add connects a provider · /sync refreshes quotas · /context shows session tokens')

    cmd_model = cmd_models

    async def cmd_sync(self, arguments):
        try:
            summary = await self.account.sync()
        except AccountError as exc:
            self.say(str(exc), "leo.error")
            return
        self.say(f"Synced {summary['models']} models.", "leo.ok")

    async def cmd_login(self, arguments):
        from .app import login  # app imports this module.
        try:
            await login(self.account, self.console, arguments or None, inside=True)
        except AccountError as exc:
            self.say(str(exc), "leo.error")
        except asyncio.CancelledError:
            self.say("Sign-in cancelled.", "leo.warn")

    async def cmd_theme(self, arguments):
        if arguments and arguments not in theme.THEMES:
            self.say(f"Unknown theme {arguments!r}; choose one of: {', '.join(theme.THEMES)}.", "leo.error")
            return
        if arguments:
            self.console.push_theme(theme.use(arguments))
            self.account.save(theme=arguments)
            self.console.print(theme_preview(self.g.dot == UNICODE["dot"]))
        else:
            await choose_theme(self.account, self.console)

    async def cmd_logout(self, arguments):
        await self.account.logout()
        self.say("Signed out; the models and API keys synced to this device were removed. /login signs in again.", "leo.ok")

    async def show_page(self, title, render):
        if self.prompt is None or not self.console.is_terminal:
            self.console.print(render(self.console.width))
            return

        from .pages import open_page

        self.page_open = True
        try:
            await open_page(title, render, self.console.color_system)
        finally:
            self.page_open = False
            for session, message in self.page_notifications:
                self.notify(session, message)
            self.page_notifications.clear()

    async def cmd_usage(self, arguments):
        from .panels import account_usage_view, usage_view

        unavailable = False
        if arguments in ("", "today", "7d", "30d"):
            window = arguments or "today"
            report, synced = await asyncio.gather(self.account.account_usage(window), self.account.read_allowances())
            if report is not None:
                await self.show_page("Usage", lambda width: account_usage_view(report, synced, window, self.g, width))
                return
            unavailable = True

        current = self.sessions.current
        run = current.run if current else None
        folders = [c["id"] for c in self.sessions.history()]
        query = "" if arguments in ("device", "today", "7d", "30d") else arguments

        def render(width):
            usage = usage_view(self.sessions.store, self.sessions.uid, current.id if current else None, folders, self.g,
                               tree=tree_panel(run, self.sessions.store, self.g, width), query=query, width=width)
            if unavailable:
                return Group(Text("Account usage unavailable · this device only", style="leo.muted"), usage)
            return usage

        await self.show_page("Usage", render)

    async def cmd_tree(self, arguments):
        current = self.sessions.current
        run = current.run if current else None

        def render(width):
            return tree_panel(run, self.sessions.store, self.g, width, always=True) or Text(
                "No task yet in this session: send one, then /tree draws its agents.", style="leo.muted")

        await self.show_page("Agent tree", render)

    async def cmd_context(self, arguments):
        from .panels import context_graph, context_view

        current = self.sessions.current
        run = current.run if current else None
        store = self.sessions.store
        breakdown = context_view(run, store, self.sessions.uid, self.renderer.model, self.g)
        await self.show_page("Context", lambda width: Group(context_graph(run, store, self.g, width), Text(""), breakdown))

    async def cmd_mcp(self, arguments):
        from . import mcp
        try:
            await self.account.sync_if_due()
        except AccountError as exc:
            self.say(str(exc), "leo.warn")
        servers = mcp.configured(self.sessions.project, self.account.home, self.sessions.trusted)
        if servers:
            self.say(f"Checking {plural(len(servers), 'MCP server')}…")
        results = await asyncio.gather(*(mcp.check(server) for server in servers))
        self.console.print(mcp.view(mcp.chat_connectors(self.account.home), servers, results, self.g, self.account.home,
                                    self.sessions.project))

    async def cmd_cost(self, arguments):
        current = self.sessions.current
        totals = self.sessions.cost(current) if current else None
        if not totals or not totals.get("calls"):
            self.say("No model calls in this session yet.")
            return
        self.console.print(Text.assemble(("Session cost  ", "bold"), usage_line(
            {"calls": totals["calls"], "input_tokens": totals["input_tokens"], "output_tokens": totals["output_tokens"],
             "estimated_cost": totals["cost"], "estimated": totals["estimated"]})))
        self.say(f"  {tokens(totals['input_tokens'])} in · {tokens(totals['output_tokens'])} out"
                 + (" · estimated (the model did not report usage)" if totals.get("estimated") else ""))
