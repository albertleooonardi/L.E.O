---
name: leo
description: Apply L.E.O. to coding tasks when asked for a quick verified change, long run, checkpoint, resume, compaction, status, review of a plan or change, or coordination of independent workstreams. Choose effort by acceptance criteria and verification evidence.
---

# L.E.O.

Use the host's available tools and permissions. Interpret mode names in the user's request. When invoked without a mode, choose Quick for narrow, well-understood work and Long run when the task needs milestones or continuity across sessions.

## Quick

Identify the target in one sentence. Inspect the relevant code, make the scoped change directly, and perform the smallest check that establishes the result. For a text edit this can be a diff inspection. For a behavior change, prefer a targeted test. Stop once the target is verified. Keep routine Quick work in the conversation. Switch to Long run if the work grows into multiple milestones or needs a handoff across sessions.

## Long run and Multitask

1. Define observable acceptance criteria from the request. Give each criterion a verification method and break the work into milestones only where useful.
2. Pick the next unresolved criterion. Execute directly unless a bounded worker assignment can reduce repeated investigation or advance independent work. Follow the host's delegation permissions and constraints. Give a worker the criterion, relevant context, scope, and expected evidence. Use sequential work if delegation is unavailable. In Multitask, partition ownership before work begins and check how the completed pieces interact.
3. Review the change against the criterion and run the relevant check. Record the result and what it depends on. A check that was skipped, unavailable, or failed leaves the criterion open.
4. Repeat only if a remaining criterion has a concrete next action. After a failure, use the failure evidence to change the next attempt. End when the target is verified. Pause when a blocker or budget prevents progress and record the outstanding criteria.

Use [checkpoint guidance](references/checkpoint.md) during extended work and for Compact, Resume, and Status. Checkpoint at verified milestones and before a controlled pause.

## Review and Review plan

Review changes against the requested behavior, relevant edge cases, and verification evidence. Report actionable findings with locations and observed or expected impact, then identify any gaps in coverage. Review plan checks whether the PRD or plan defines observable acceptance criteria, identifies important dependencies, and specifies verification that would establish completion. Review modes produce findings. Modify the reviewed material when the user asks for edits.

## Effort and context

Use a user-specified context target when available. Otherwise use 200,000 tokens as a planning ceiling for lead context, bounded by the host's actual limits. Leave room for upcoming tool output and the response. Use telemetry when available and inspect only context needed for the current criterion. Treat total token spend separately and include workers and retries when usage is available. Prefer summarizing stable findings once and passing workers only the relevant evidence. When usage cannot be measured, use milestone boundaries and repeated rereading as signals to refresh the checkpoint.

Report verified outcomes and the checks behind them. For paused runs, include the blocker and next action. Report token counts only when observed.
