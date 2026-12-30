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

## Claude Code slash commands

Type `/leo-` in the command picker to find the mode shortcuts. For a standalone install, copy the files from [`commands/`](../commands/) into the target project's `.claude/commands/` alongside the installed skill. The plugin includes them under `/leo:leo-`, such as `/leo:leo-resume`.

| Standalone command | Example argument |
| --- | --- |
| `/leo-quick` | `Fix the failing parser test` |
| `/leo-long-run` | `Implement PRD.md` |
| `/leo-multitask` | `Implement the API and settings page` |
| `/leo-review` | `Review the current diff` |
| `/leo-review-plan` | `docs/feature.md` |
| `/leo-compact` | `.leo/checkpoints/feature.md` |
| `/leo-resume` | `.leo/checkpoints/feature.md` |
| `/leo-status` | `.leo/checkpoints/feature.md` |

The original `/leo` and `/leo:leo` entrypoints also remain available.

## Agent allocation in Long Run and Multitask

L.E.O. scores scope, uncertainty, risk, and verification to classify the task as Easy, Medium, or Hard. It then decides separately whether an independent handoff is worth the coordination cost. Hard tasks can still run solo. When delegation is authorized and available, the default allocation considers one worker for Medium and up to two for Hard. See the [scoring and allocation rubric](leo/references/agent-allocation.md).

## Automatic Long Run routing in Claude Code

From the repository where you want Claude to work, start Claude Code with the path to this L.E.O. checkout:

```sh
claude --plugin-dir /path/to/L.E.O
```

The opt-in [Claude plugin](../.claude-plugin/plugin.json) includes the same `leo` skill. Its session-start hook adds a short instruction to select Long Run for substantial changes with independently verifiable milestones, risky integrations or migrations, and work likely to span sessions. A small, self-contained edit should go directly to implementation. The hook adds the routing instruction and Claude decides whether to invoke the skill for the request. The plugin's explicit invocation is `/leo:leo`.

Try asking for a multi-step feature with tests in one fresh session and a typo fix in another. Check whether Claude invokes `leo:leo` for the feature and handles the typo directly. For a plain-Claude control, start without the plugin and make sure the session cannot discover another installed copy. [Claude Code plugin loading](https://code.claude.com/docs/en/plugins/overview) · [SessionStart hooks](https://code.claude.com/docs/en/hooks#sessionstart)

A Claude Code 2.1.332 smoke test confirmed that a three-milestone migration handoff prompt invoked `leo:leo` without a slash command. A separate typo prompt completed without a skill call. These checks cover two example prompts.

See the [PRD](../docs/leo-skill-prd.md) for acceptance criteria and the benchmark plan.
