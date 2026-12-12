"""Which folders the user trusts, and what they allowed in each one.

These choices live in the user's own config (~/.config/leo-cli/projects.json), keyed by the folder's real path, and never
in the folder itself: a cloned repository must not be able to turn on autorun, pre-approve commands, or start MCP
servers. Until the user trusts a folder, leocode loads none of its skills, command files, or MCP servers.
"""
import json
import os
from pathlib import Path

# What a folder can bring with it that runs or steers the agent.
PROJECT_CONFIG = (".leo-cli/skills", ".leo-cli/commands", ".leo-cli/mcp.json", ".mcp.json")


def key(project):
    return os.path.realpath(project)


def brings_config(project):
    """Whether the folder has skills, command files, or MCP servers that trusting it would load."""
    return any((Path(project) / name).exists() for name in PROJECT_CONFIG)


class Trust:
    def __init__(self, home):
        self.path = Path(home) / "projects.json" if home else None
        self.memory = {}  # Without a home (tests, throwaway policies) nothing is saved.

    def load(self):
        if not self.path:
            return self.memory
        try:
            value = json.loads(self.path.read_text())
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def entry(self, project):
        value = self.load().get(key(project))
        return value if isinstance(value, dict) else {}

    def trusted(self, project):
        return self.entry(project).get("trusted") is True

    def update(self, project, **values):
        projects = self.load()
        projects[key(project)] = {**self.entry(project), **values}
        if not self.path:
            self.memory = projects
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(projects, indent=2) + "\n")
        os.replace(temporary, self.path)
