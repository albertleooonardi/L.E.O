# L.E.O. Agent Skill

Install the entire [leo](leo/) folder in a skill discovery location in the repository where you want to use it:

| Host | Repository location |
| --- | --- |
| Codex | `.agents/skills/leo/` |
| Gemini CLI | `.agents/skills/leo/` |
| Claude Code | `.claude/skills/leo/` |

For example, from the L.E.O. repository root, install for Codex and Gemini CLI here with `mkdir -p .agents/skills && cp -R skills/leo .agents/skills/`. For Claude Code, use `mkdir -p .claude/skills && cp -R skills/leo .claude/skills/`. For a different repository, use the path to this checkout's `skills/leo/` directory as the copy source and the paths in the table as destinations in that repository.

Start a session in the target repository and ask for a mode:

- “Use L.E.O. to fix this failing test in Quick mode.”
- “Use L.E.O. Long run to implement this PRD and verify each milestone.”
- “Use L.E.O. Review plan on docs/feature.md.”
- “Use L.E.O. Compact, then save the checkpoint path.”
- “Use L.E.O. Resume from .leo/checkpoints/feature.md.”

In Codex you can reference `$leo`. In Claude Code you can invoke `/leo` with a mode and task. Gemini CLI lists discovered skills with `/skills list` and can activate the skill from a request. Mode names travel with the skill.

See the [PRD](../docs/leo-skill-prd.md) for acceptance criteria and the benchmark plan.
