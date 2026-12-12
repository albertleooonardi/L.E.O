"""The `leo` command.

    leo [FOLDER]                 work with the agent on this folder, or on FOLDER (signs in through the browser the first time)
    leocode login [--server URL]     sign in again, or to another server
    leocode -p "task"                one task, then print the answer (exit code 1 if it failed)
    leocode resume [N|NAME]          continue an earlier session on this folder (the latest one without N)
    leocode sync | models [add] | logout
    leocode update                   upgrade L.E.O.C.O.D.E to the latest version
"""
import argparse
import asyncio
import os
import sys
import webbrowser

from rich.console import Console
from rich.panel import Panel
from prompt_toolkit import PromptSession
from rich.text import Text

from rich.console import Group
from rich.table import Table

from . import NAME, __version__, models, theme
from . import art as art_module
from .account import Account, AccountError, SignedOut
from .mentions import attach
from .ui import (ANSWERS, TERMINAL, App, Renderer, answers, approval_view, choose_theme, clip, clip_left, glyphs, home_path,
                 key_hint, models_table, parse_answer, pick, tree_panel)

COMMANDS = ("login", "logout", "sync", "models", "resume", "update")
DEFAULT_SERVER = "http://localhost:8000"
SIGN_IN_FIRST = "Not signed in yet. Run [bold]leocode[/] in a terminal to sign in (or [bold]leocode login --server URL[/])."


def parser():
    p = argparse.ArgumentParser(prog="leocode", usage="leocode [FOLDER] [options]  |  leocode COMMAND",
                                description="L.E.O.C.O.D.E: the multi-agent LLM Efficiency Orchestrator in your terminal.",
                                epilog="Commands: login, logout, sync, models [add], resume [N|NAME], update. With no command, leo works on FOLDER, "
                                       "or on the current folder. In a message, @path attaches a file or folder.")
    p.add_argument("command", nargs="*", help=argparse.SUPPRESS)
    p.add_argument("-p", "--print", dest="task", metavar="TASK", help="run one task, print the answer, and exit")
    p.add_argument("--autorun", action="store_true", help="edit files and run commands without asking (risky ones still ask)")
    p.add_argument("--trust", action="store_true", help="load this folder's skills, commands, and MCP servers for this run without asking")
    p.add_argument("--worktree", action="store_true", help="work in a new git worktree and branch instead of the folder itself")
    p.add_argument("--project", default=os.getcwd(), help="the folder to work on (default: the current folder)")
    p.add_argument("--server", help=f"L.E.O. server to sign in to (default {DEFAULT_SERVER})")
    p.add_argument("--name", help="a name for this device on the server (login)")
    p.add_argument("--version", action="version", version=f"leocode {__version__}")
    p.add_argument('--no-color', action='store_true', help='plain output without colour (also respects NO_COLOR)')
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.command and args.command[0] not in COMMANDS:
        folder = os.path.expanduser(args.command[0])
        if not os.path.isdir(folder) or len(args.command) > 1:
            p.error(f"unknown command or folder {args.command[0]!r}; give a task with -p \"...\", a folder to work on, "
                    "or start leo with no command")
        args.project, args.command = folder, []  # `leo ~/my-project`: work on that folder.
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Code and box drawing in a legacy console code page.
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        return asyncio.run(dispatch(args))
    except KeyboardInterrupt:
        return 130


async def dispatch(args, account=None, transport=None):
    account = account or Account()
    theme.use('mono' if args.no_color or 'NO_COLOR' in os.environ else account.config().get("theme"))
    console = theme.apply(Console())
    command = args.command[0] if args.command else None
    try:
        if command == "login":
            return await login(account, console, args.server, args.name)
        if command == "logout":
            await account.logout()
            console.print(Text(f"{glyphs(console).ok} Signed out. The models and API keys synced to this device were removed.", style="leo.ok"))
            return 0
        if command == "update":
            from .update import update
            return update(console)
        if command == "sync":
            summary = await account.sync()
            console.print(Text(f"{glyphs(console).ok} Synced {summary['models']} models for {summary['username']}.", style="leo.ok"))
            return 0
        if command == "models" and args.command[1:] == ["add"]:
            return 0 if await models.add_model(account, console, transport) else 1
        if command == "models":
            if args.command[1:] == ['rerank']:
                summary = await account.rerank_models()
                console.print(Text(f"Updated {summary['changed']} model profiles.", style='leo.ok'))
                return 0
            try:
                await account.sync_if_due()
            except AccountError as exc:
                console.print(Text(str(exc), style="leo.warn"))
            if not account.store().list_connections(account.user_id):
                console.print(SIGN_IN_FIRST)
                return 1
            console.print(models_table(account.store(), account.user_id, glyphs(console),
                                       query=' '.join(args.command[1:]), synced=account.config()))
            return 0
        if not args.task and not sys.stdin.isatty():
            console.print(Text('Interactive mode needs a terminal. Use leocode -p "your task" for scripts or pipes.', style='leo.warn'))
            return 1
        if not args.task and not signed_in(account) and sys.stdin.isatty():
            if not await first_sign_in(account, console, args.server, args.name):
                return 0  # Quit from the welcome screen.
        if not await ready(account, console, interactive=not args.task and sys.stdin.isatty()):
            return 1
        from .sessions import Sessions  # Imported here so `leo --help` and `leocode login` start fast.
        trusted = await folder_trust(account, args.project, console, trust=args.trust, interactive=not args.task and sys.stdin.isatty())
        sessions = Sessions(account, args.project, autorun=True if args.autorun else None, transport=transport, trusted=trusted)
        if args.task:
            return await one_shot(sessions, args.task, args.worktree, transport)
        app = App(sessions, account, console)
        show_welcome(account, sessions, console)
        if command == "resume":
            history = sessions.history()
            if not history:
                console.print("No earlier sessions on this folder; starting a new one.")
            else:
                wanted = " ".join(args.command[1:])
                found = sessions.find(wanted) if wanted else history[0]  # A number or name; the latest without one.
                if found:
                    await app.reopen(found["id"])
                else:
                    console.print(f"No session {wanted} on this folder; starting a new one. /resume lists the saved ones.")
        if args.worktree and not sessions.items:
            await app.cmd_new("--worktree")
        await app.run()
        return 0
    except AccountError as exc:  # SignedOut is one too.
        console.print(Text(f"{glyphs(console).fail} {exc}", style="leo.error"))
        return 1


async def folder_trust(account, project, console, trust=False, interactive=True, ask=None):
    """Whether to load the folder's own skills, command files, and MCP servers (None: Sessions decides; nothing to load).

    The first time leocode meets a folder that brings any, it asks; a yes is saved in the user's config, never in the folder."""
    from .trust import PROJECT_CONFIG, Trust, brings_config
    store = Trust(account.home)
    if trust or store.trusted(project):
        return True
    if not brings_config(project):
        return None
    found = ", ".join(name for name in PROJECT_CONFIG if os.path.exists(os.path.join(project, name)))
    if not interactive:
        theme.apply(Console(stderr=True)).print(Text(f"{glyphs(console).warn} This folder is not trusted, so its {found} were not loaded. "
                                        "Run leocode in it once to trust it, or pass --trust.", style="leo.warn"))
        return False
    console.print(Panel(Text.assemble(
        ("Do you trust the files in this folder?\n\n", "leo.title"), (home_path(os.path.realpath(project)), "leo.accent"),
        (f"\n\nIt brings its own {found}. Skills and commands steer the agent, and MCP servers are programs that run on this "
         "machine. Trust it only if you wrote it or know where it comes from. Your answer is saved in your own settings; "
         "/trust changes it later.", "leo.muted")), border_style="leo.warn", padding=(1, 2), expand=False))
    ask = ask or (lambda: console.input("Trust this folder? [y/N] "))
    try:
        answer = (await asyncio.to_thread(ask)).strip().lower()
    except EOFError:
        answer = ""
    if answer in ("y", "yes"):
        store.update(project, trusted=True)
        return True
    console.print(Text("Working without this folder's skills, commands, and MCP servers. /trust on loads them.", style="leo.muted"))
    return False


def signed_in(account):
    return bool(account.secrets.get("device-token") or account.store().list_connections(account.user_id))


async def first_sign_in(account, console, server=None, name=None):
    """Sign in, change server, or optionally adjust appearance without a mandatory setup tour.

    Signing in opens the L.E.O. website, where the user signs in or creates an account and allows this device.
    True once signed in; False if the user quit."""
    console.print(Text.assemble('\n', (NAME, 'leo.title'), (f'  v{__version__}\n', 'leo.muted'),
                                ('Your coding workspace, in the terminal.\n', 'leo.muted')))
    server = server or account.server or os.getenv("LEO_SERVER") or DEFAULT_SERVER
    while True:
        choice = await pick("Connect your L.E.O. account", [
            ("sign-in", f"Sign in · {server}"),
            ("server", "Use another L.E.O. server"),
            ("quit", "Quit"),
            ('theme', 'Appearance · change your terminal theme')])
        if choice in (None, "quit"):
            return False
        if choice == 'theme':
            await choose_theme(account, console)
            continue
        if choice == "server":
            try:
                server = (await PromptSession().prompt_async("L.E.O. server address: ", default=server)).strip() or server
            except (EOFError, KeyboardInterrupt):
                pass
            continue
        try:
            await login(account, console, server, name, inside=True)
            return True
        except AccountError as exc:  # Unreachable server, denied, expired: say so and offer the menu again.
            console.print(Text(f"{glyphs(console).fail} {exc}", style="leo.error"))


def step(number, total, title):
    return Text.assemble((f"Step {number} of {total} · ", "leo.muted"), (title, "leo.title"))


async def login(account, console, server=None, name=None, inside=False):
    server = server or account.server or os.getenv("LEO_SERVER") or DEFAULT_SERVER
    g = glyphs(console)

    def show(code, url):
        try:
            opened = webbrowser.open(url)
        except Exception:  # No browser here (SSH): the link below works from any device.
            opened = False
        steps = Table.grid(padding=(0, 2))
        steps.add_column(style="leo.accent")
        steps.add_column()
        steps.add_row("1", "Your browser opens the L.E.O. website" if opened else "Open the link below on any device")
        steps.add_row("2", "Sign in, or create an account")
        steps.add_row("3", "Check the page shows this code, then click Allow")
        code_line = Text.assemble(("code  ", "leo.muted"), (f" {code} ", "leo.key"))
        console.print(Panel(Group(steps, Text(""), code_line), box=g.box, title=f"Sign in to {server}", title_align="left",
                            border_style="leo.brand", padding=(1, 2)))
        # The link goes outside the box, on one line, so it copies cleanly.
        console.print(Text("If the browser did not open, go to:" if opened else "Open this link on any device:", style="leo.muted"))
        console.print(Text(url, style="underline"), soft_wrap=True)
        console.print(Text(f"{g.spinner[0]} Waiting for you to allow this device… (Ctrl-C to cancel)", style="leo.muted"))

    summary = await account.login(server, name, show)
    relayed = f" ({summary['relayed']} through your L.E.O. server)" if summary.get("relayed") else ""
    console.print(Text.assemble((f"{g.ok} Signed in as {summary['username']}", "leo.ok"),
                                f": {summary['models']} models synced{relayed}. Keys are kept in {account.secrets.where}.",
                                "" if inside else " Run leocode in a project folder to start."))
    return 0


async def ready(account, console, interactive=False, transport=None):
    """Fresh models before working: re-sync when the last sync is old, but keep working offline with what is here.

    With no usable model, an interactive leo offers to set one up right here instead of stopping."""
    signed_out = False
    try:
        await account.sync_if_due()
    except AccountError as exc:
        signed_out = isinstance(exc, SignedOut)
        console.print(Text(f"{glyphs(console).warn} {exc}", style="leo.warn"))
    if models.usable(account):
        return True
    if interactive:
        return await models.setup(account, console, transport, signed_out=signed_out or not signed_in(account),
                                  login=lambda account, console: login(account, console, inside=True))
    if not signed_in(account):
        console.print(SIGN_IN_FIRST)
        return False
    console.print("No model on this device can run the agent (it needs tool calling). Run [bold]leocode[/] to add one, "
                  "or add one in L.E.O. Settings → Models and run [bold]leocode sync[/].")
    return False


def welcome(account, sessions, art=True, width=100, reveal=None, glow=None, unicode=None):
    """The starting card: the logo, then project, branch, models, mode, and account; on a narrow terminal, the same
    facts as plain lines. `reveal` and `glow` are the logo's sweep (see art.sweep)."""
    from rich import box as boxes
    config, g = account.config(), glyphs(unicode=unicode)
    unicode = g.dot == "●"
    count = len(models.usable(account))
    branch = sessions.current.branch if sessions.items and sessions.current else None
    facts = [("project", Text(clip_left(home_path(sessions.project), max(width - 10, 4)), style="leo.accent")),
             ("models", Text(f"{count} agent-ready", style="leo.ok" if count else "leo.warn")),
             ("mode", Text("autorun", style="leo.warn") if sessions.policy.autorun else Text("asks before edits", style="leo.muted"))]
    if branch:
        facts.insert(1, ("branch", Text(branch)))
    if config.get("username"):
        facts.append(("account", Text(config["username"])))
    hint = "/help commands · @ attach · ! shell" if width >= 44 else "/help · /models"
    resume = continue_line(sessions, g, min(width, 78))
    if not art or width < art_module.LOGO_MIN_WIDTH:
        parts = [Text(""), Text.assemble((NAME, "leo.title"), (f"  v{__version__}", "leo.muted"))]
        parts += [Text.assemble((f"{label:<9}", "leo.muted"), value) for label, value in facts]
        parts += [Text(""), *([resume] if resume else []), Text("Describe a task. @path adds context.", style="leo.muted"),
                  Text(hint, style="leo.muted"), Text("")]
        return Group(*parts)
    inner = min(width, 78) - 6
    columns = 2 if inner >= 64 else 1
    grid = Table.grid(padding=(0, 2), expand=True)
    for _ in range(columns):
        grid.add_column(style="leo.muted", no_wrap=True, min_width=7)
        grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    project, rest = facts[0], facts[1:]
    # The project gets a row of its own, so a long path keeps its folder name.
    grid.add_row(project[0], Text(clip_left(home_path(sessions.project), max(inner - 9, 4)), style="leo.accent"),
                 *([""] * (2 * columns - 2)))
    for i in range(0, len(rest), columns):
        row = rest[i:i + columns]
        cells = []
        for label, value in row + [("", Text(""))] * (columns - len(row)):
            cells += [label, value]
        grid.add_row(*cells)
    tagline = Text.assemble((f"v{__version__}", "leo.accent"), (f"  {g.sep}  {art_module.TAGLINE}", "leo.muted"))
    body = Group(art_module.logo(unicode, reveal, glow), tagline, Text(""), grid)
    card = Panel(body, box=boxes.ROUNDED if unicode else boxes.ASCII, border_style="leo.border", padding=(0, 2),
                 width=min(width, 78), title=Text(f" {NAME} ", style="leo.title"), title_align="left",
                 subtitle=Text(f" {hint} ", style="leo.muted"), subtitle_align="right")
    return Group(card, *([resume] if resume else []), Text.assemble((f" {'✦' if unicode else '*'} tip  ", "leo.accent"),
                                     (clip(art_module.tip(os.getpid()), max(min(width, 78) - 9, 4)), "leo.muted")), Text(""))


def continue_line(sessions, g, width):
    """T7: the latest earlier session on this folder, one /resume away; None when there is none."""
    try:
        current = sessions.current.id if sessions.current else None
        last = next((item for item in sessions.history() if item.get("id") != current and item.get("title")), None)
    except Exception:  # noqa: BLE001 - the welcome card must never fail over a saved session.
        return None
    if not last:
        return None
    command = f"/resume {last['number']}" if last.get("number") else "/resume"
    room = max(width - len(command) - 18, 8)  # " ↻ Continue: " and "  · " take 17 cells.
    return Text.assemble((f" {'↻' if g.unicode else '>'} ", "leo.accent"), ("Continue: ", "leo.muted"), (clip(" ".join(str(last["title"]).split()), room), ""),
                         (f"  {g.sep} ", "leo.muted"), (command, "leo.accent"))


def show_welcome(account, sessions, console):
    """The welcome card, its logo drawn by a short sweep on a real terminal."""
    art_module.sweep(console, lambda reveal, glow: welcome(account, sessions, width=console.width, reveal=reveal, glow=glow,
                                                           unicode=glyphs(console).dot == "●"))


async def one_shot(sessions, task, worktree=False, transport=None, stdin=None):
    """Run one task. Progress goes to stderr and the answer to stdout, so `leocode -p` works in pipes and scripts.

    Approvals are asked on the terminal when there is one; without a terminal, anything that needs approval is
    declined (use --autorun for unattended runs)."""
    stdin = stdin or sys.stdin
    err = Console(stderr=True)
    renderer = Renderer(err, sessions.project)
    sessions.notify = lambda session, message: err.print(Text(f"{renderer.g.warn} {message}", style="leo.warn"))

    def show(event):
        if event["kind"] == "done":  # The answer goes to stdout; stderr gets the closing line with what the run cost.
            tree = tree_panel(session.run, sessions.store, renderer.g, err.width)
            if tree:
                err.print(tree)
            err.print(renderer.footer(event["data"]))
        else:
            renderer.event(event["kind"], event["data"])
    session = await sessions.open(worktree=worktree)
    expanded = sessions.skills.expand(task[1:].partition(" ")[0], task[1:].partition(" ")[2].strip()) if task.startswith("/") else None
    task, notes = attach(expanded or task, session.root)
    for note in notes:
        err.print(renderer.line(renderer.g.info, f"attached {note}"))
    await sessions.send(session, task)
    cursor = 0
    try:
        while True:
            await asyncio.sleep(0.15)
            for event in sessions.events(session, cursor):
                cursor = event["id"]
                show(event)
            if session.task and not session.task.done():
                continue
            run = session.run
            if run["status"] in TERMINAL:
                break
            approval = session.approval
            if not approval:
                break  # Neither working, waiting, nor finished: another leocode window holds it (the session said so).
            err.print(approval_view(approval, unicode=renderer.g.dot != "*"))
            sessions.answer(session, await ask_line(approval, stdin, err))
    finally:
        await sessions.close()
    for event in sessions.events(session, cursor):
        show(event)
    if run["status"] == "completed":
        print(run["output"])
        return 0
    err.print(Text(f"{renderer.g.fail} {run.get('error') or run['status']}", style="leo.error"))
    return 1


async def ask_line(approval, stdin, err):
    """The approval answer from a plain terminal line (the full-screen prompt is not used by `leocode -p`)."""
    g = glyphs(err)
    if not stdin.isatty():
        hint = ("Risky commands always ask, even with --autorun." if approval.get("detail", {}).get("risky")
                else "Use --autorun for unattended runs.")
        err.print(Text(f"{g.warn} Declined: no terminal to ask on. {hint}", style="leo.warn"))
        return "deny"
    options = answers(approval)
    while True:
        err.print(key_hint([(f"{number}", ANSWERS[decision]) for number, decision in enumerate(options.values(), 1)])
                  + Text(f"{g.prompt} ", style="leo.accent"), end="")
        answer = parse_answer(await asyncio.to_thread(stdin.readline), options)
        if answer:
            return options[answer]
        err.print(Text(f"{g.warn} Answer with a number, 1 to {len(options)}.", style="leo.warn"))


if __name__ == "__main__":
    sys.exit(main())
