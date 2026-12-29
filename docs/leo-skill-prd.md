# L.E.O. Skill PRD

L.E.O. stands for **LLM Execution Orchestrator**.

## Goal

Reduce the tokens needed to reach a verified coding outcome. Support both small changes that fit in one exchange and work that spans sessions. Distribute one Agent Skills package for Codex, Gemini CLI, and Claude Code. The package requires no L.E.O. service or dependencies of its own.

## User workflows

| Mode | Outcome |
| --- | --- |
| Quick (default on small tasks) | Define success in one sentence, make the scoped change directly, run the smallest relevant check, and stop. |
| Long run | Track observable acceptance criteria, work through unresolved criteria, verify each milestone, and checkpoint progress. |
| Resume | Restore the saved target and continue from the next unresolved criterion after checking whether earlier evidence still applies. |
| Compact | Save a concise, resumable record and use native compaction when the host exposes it. |
| Review | Review changes against the target and report findings with evidence. |
| Review plan | Find gaps in a PRD or plan that prevent implementation or verification. |
| Multitask | Coordinate independent workstreams and verify both their individual and combined behavior. |
| Status | Report progress, blockers, next action, and available usage data. |

## Requirements

1. Start with a target and checks that can establish success. On a small task, keep this in the session. For larger tasks, choose verification by risk and reuse existing checks across iterations.
2. Follow plan → execute or delegate → review or test. Repeat only when a criterion is unresolved and an authorized action can advance it. A satisfied target ends the run. A block or budget limit pauses it with the unmet criteria recorded.
3. Delegate only when a bounded handoff has a concrete benefit. Give each worker a narrow scope and request concise evidence. Use sequential execution if delegation is unavailable or unauthorized.
4. Use a configurable lead-context ceiling with 200,000 tokens as a planning default, bounded by the host's limits. Track total lead and worker spend separately when the host exposes it. If telemetry or native compaction is unavailable, checkpoint at useful boundaries and support a fresh-session resume.
5. Store a Markdown checkpoint for extended work. Record the target, evidence, evidence dependencies, decisions, current state, and next action. Update at verified milestones when the work is likely to span sessions, on request, and before controlled pauses or compaction. Keep evidence in-session for uninterrupted runs. Detect changed dependencies on resume and rerun affected checks.
6. Expose mode names in natural language across hosts. Use native command discovery where supported. A host may expose the skill as one command with mode arguments.

## Acceptance

- A simple task completes directly with scoped verification and no checkpoint unless requested or the task grows.
- A multi-session task can resume using the checkpoint and current workspace without the previous transcript.
- A change to an evidence dependency reopens affected criteria.
- Delegation has a sequential fallback. Tasks with interacting features receive an integration check.
- A run reports whether the target was reached and identifies remaining work if paused.
- The package validates and its directory can be installed in each supported host's skill discovery location.

## Evaluation

Compare the same model and host with and without the skill. Use a small fix, a feature with independent workstreams, and a long task with an interruption and a change to an evidence dependency. Keep acceptance checks the same between runs. Measure pass rate, total tokens per passing result across all attempts, median elapsed time, peak local RAM, and tokens from resume to productive work where telemetry allows. Compare delegation separately on independent workstreams.

The workspace distributes the skill only. Use the benchmark results to assess efficiency across hosts and tune the skill's context and delegation rules.
