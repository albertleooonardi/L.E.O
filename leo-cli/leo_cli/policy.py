"""What the agent may do on the user's machine without asking.

Reading is always free. In ask mode (the default) edits, commands, and MCP tools that change things need an answer: once,
for this session, always in this project, or no. Autorun skips the questions, except for actions that are never
automatic: installing a skill, pushing, and commands that match the risk list.

Remembered answers and a saved autorun are kept in the user's own config (see trust.py), never in the project folder:
a cloned repository's .leo-cli/settings.json is ignored, so it cannot turn on autorun or pre-approve commands.
"""
import json
import posixpath
import re
import shlex
from pathlib import Path

from .trust import Trust

GUARDED = {"write_file", "edit_file", "bash", "install_skill", "git_push"}
RISKY = [re.compile(p) for p in (
    r"\bsudo\b",
    r"\brm\s+-[a-zA-Z]*[rR][a-zA-Z]*\s+(-\S+\s+)*(/|~|\$HOME|/\*)(\s|$)",
    r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b",
    r"\bgit\s+push\b",
    r"\bmkfs\b|\bdd\s+if=",
    r":\(\)\s*\{",
    # Throwing away the user's work: untracked files, uncommitted changes, stashes, branches.
    r"\bgit\s+clean\b",
    r"\bgit\s+reset\b[^|;&\n]*\s--hard\b",
    r"\bgit\s+(checkout|restore)\b[^|;&\n]*\s(--\s+)?\.(\s|$)",
    r"\bgit\s+stash\s+(drop|clear)\b",
    r"\bgit\s+branch\s+(-\S+\s+)*-[a-zA-Z]*D\b",
    # Deleting without rm: find -delete, find -exec rm, xargs rm, Python's shutil.rmtree.
    r"\bfind\b[^|;&\n]*\s-(delete\b|exec(dir)?\s+rm\b)",
    r"\bxargs\s+(-\S+\s+)*rm\b",
    r"\brmtree\b",
)]
# Folders a build or install recreates, so deleting them under autorun loses nothing.
REBUILDABLE = {"build", "dist", "node_modules", "coverage", "htmlcov", "target", ".venv", "venv", ".tox", ".nox", ".cache",
               "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".next", ".nuxt", ".turbo", ".parcel-cache"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


# Where one command ends and the next begins (2>&1 and &> are redirections, not a background &), and substitutions that
# run a command inside another one.
CHAIN = re.compile(r"&&|\|\|?|;|\n|(?<!>)&(?!>)")
SUBSTITUTION = re.compile(r"`|\$\(|[<>]\(")


def rebuildable(target):
    """Whether rm may delete this path without asking: a relative path inside a folder a build recreates."""
    if target.startswith(("/", "~", "$")):
        return False
    path = posixpath.normpath(target)
    if path in (".", "..") or path.startswith("../"):
        return False
    parts = path.split("/")
    if "*" in parts[-1] or "?" in parts[-1]:
        parts = parts[:-1]  # rm build/*.o deletes inside build; rm *.py deletes the user's files.
    return any(p in REBUILDABLE or p.endswith(".egg-info") for p in parts)


def risky_rm(part):
    """An rm that deletes a folder tree, or files by pattern, outside the folders a build recreates."""
    try:
        words = shlex.split(part)
    except ValueError:
        return "rm" in part.split()
    while words and (ASSIGNMENT.match(words[0]) or words[0] in ("command", "env", "nohup", "time")):
        words = words[1:]
    if not words or words[0] != "rm":
        return False
    recursive, targets, options = False, [], True
    for word in words[1:]:
        if options and word == "--":
            options = False
        elif options and word.startswith("--"):
            recursive = recursive or word == "--recursive"
        elif options and word.startswith("-") and len(word) > 1:
            recursive = recursive or "r" in word.lower()
        else:
            targets.append(word)
    return any((recursive or "*" in t or "?" in t) and not rebuildable(t) for t in targets)


def risky(command):
    return any(p.search(command) for p in RISKY) or any(risky_rm(part.strip()) for part in CHAIN.split(command))


def compound(command):
    """Whether a command line runs more than one command."""
    return bool(CHAIN.search(command) or SUBSTITUTION.search(command))


class Policy:
    def __init__(self, root, autorun=None, home=None):
        self.root = Path(root)
        self.trust = Trust(home)
        saved = self.load()
        allow = saved.get("allow") if isinstance(saved.get("allow"), dict) else {}
        self.autorun = saved.get("autorun") is True if autorun is None else autorun
        self.project_commands = [c for c in allow.get("commands") or [] if isinstance(c, str)]
        self.project_edits = allow.get("edits") is True
        self.project_tools = [t for t in allow.get("mcp") or [] if isinstance(t, str)]
        self.session_commands, self.session_edits, self.session_tools = [], False, []
        self.external = None  # name -> {server, tool, read_only, allowed} for MCP tools, set by the session's MCP servers.

    def load(self):
        """This project's saved answers, from the user's own config. The folder's .leo-cli/settings.json is never read."""
        return self.trust.entry(self.root)

    def save(self):
        self.trust.update(self.root, autorun=self.autorun,
                          allow={"commands": self.project_commands, "edits": self.project_edits, "mcp": self.project_tools})

    def set_autorun(self, on, remember=False):
        self.autorun = on
        if remember:
            self.save()

    def command_allowed(self, command):
        """A remembered rule covers a command it starts, and a chained command only when it covers every part of it:
        allowing `npm test` must not allow `npm test && rm -rf src`."""
        command, rules = command.strip(), self.session_commands + self.project_commands
        if command in rules:
            return True  # Exactly what was approved.
        if SUBSTITUTION.search(command):
            return False
        parts = [part.strip() for part in CHAIN.split(command)]
        return all(part and any(part == rule or part.startswith(rule + " ") for rule in rules) for part in parts)

    def check(self, agent, call):
        """None when the call may run; otherwise the question for the user: {kind, message, detail}."""
        name, args = call["name"], call.get("arguments") or {}
        tool = self.external(name) if self.external and name not in GUARDED else None
        if tool:
            # An MCP tool: one that only reads, or that L.E.O. Chat's settings allow, runs; the others ask first.
            if tool["read_only"] or tool["allowed"] or self.autorun or name in self.session_tools + self.project_tools:
                return None
            shown = json.dumps({k: v for k, v in args.items() if k != "_invalid_json"}, indent=2, ensure_ascii=False)
            return {"kind": "mcp", "message": f"Use {tool['tool']} from the {tool['server']} MCP server?",
                    "detail": {"name": name, "server": tool["server"], "tool": tool["tool"], "arguments": shown[:4000]}}
        if name not in GUARDED:
            return None
        if name == "install_skill":
            return {"kind": "install_skill", "message": f"Install the skill from {args.get('source', '')}?", "detail": {"source": args.get("source", "")}}
        if name == "git_push":
            return {"kind": "git_push", "message": f"Push branch {args.get('branch', '')}?", "detail": args}
        if name == "bash":
            command = str(args.get("command", ""))
            if risky(command):
                return {"kind": "command", "message": "Run this command? It matches L.E.O.'s list of risky commands.", "detail": {"command": command, "risky": True}}
            if self.autorun or self.command_allowed(command):
                return None
            return {"kind": "command", "message": "Run this command?", "detail": {"command": command, "risky": False}}
        if self.autorun or self.session_edits or self.project_edits:
            return None
        path = str(args.get("path", ""))
        if name == "edit_file":
            return {"kind": "edit", "message": f"Edit {path}?", "detail": {"path": path, "old": str(args.get("old_string", ""))[:2000],
                                                                         "new": str(args.get("new_string", ""))[:2000]}}
        content = str(args.get("content", ""))
        return {"kind": "edit", "message": f"Write {path}?", "detail": {"path": path, "new": content[:2000], "lines": content.count("\n") + 1}}

    def allow(self, question, scope, prefix=None):
        """Remember a yes beyond this one call: scope is "session" or "project"; commands remember `prefix` (default: the command)."""
        if scope not in ("session", "project") or question["kind"] not in ("command", "edit", "mcp") or question["detail"].get("risky"):
            return
        if question["kind"] == "mcp":
            (self.session_tools if scope == "session" else self.project_tools).append(question["detail"]["name"])
        elif question["kind"] == "edit":
            if scope == "session":
                self.session_edits = True
            else:
                self.project_edits = True
        else:
            rule = (prefix or question["detail"]["command"]).strip()
            (self.session_commands if scope == "session" else self.project_commands).append(rule)
        if scope == "project":
            self.save()
