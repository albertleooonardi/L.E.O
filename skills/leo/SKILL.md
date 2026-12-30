---
name: leo
description: Use when the user asks to implement and verify a multi-step change, build and test an app against acceptance criteria, coordinate independent coding tasks, review a plan for testable requirements, or checkpoint or resume unfinished coding work. Also use for explicit L.E.O. mode requests.
---

# L.E.O.

When the user submits a bare `/leo` or `/leo:leo` with no task or mode, show these options and wait for their choice: **Quick** (small change), **Long Run** (milestone execution), **Multitask** (independent workstreams), **Review** (check a change), **Review Plan** (check a spec), **Compact** (save progress), **Resume** (continue a checkpoint), and **Status** (report progress). Accept a mode by name in the next reply. If a task or mode was supplied, proceed with it directly. Automatic invocations should use the current task.

Use the target and acceptance criteria already supplied. Fill in gaps that affect correctness. Choose Quick for narrow work and Long Run for work with meaningful verification or handoff boundaries.

Apply the selected workflow to follow-up turns that continue the same task until the target is verified, paused, or replaced. Keep the same acceptance criteria across those turns unless the user changes them.

## Quick and Long Run

- Inspect the code relevant to the next unresolved criterion. For Quick, make the scoped change directly and run the smallest useful check.
- For Long Run, work through the unresolved criteria. Reuse the project's verification command. Keep passing evidence to the command and result. Read detailed output only to diagnose failures or confirm required coverage. Switch to an available equivalent when a tool is blocked and report any remaining coverage gap.
- Spend extra effort on the highest-risk behavior the existing checks miss. For a write spanning multiple records, verify state after a failure when rollback matters. For visual work, inspect the rendered result when possible and fix specific issues. Read [verification examples](references/verification.md) when the right check is unclear.
- In Long Run and Multitask, use [agent allocation](references/agent-allocation.md) to score the task and decide whether to work solo or delegate. In Multitask, verify how the pieces work together.
- Stop once the target is verified. Continue only when a concrete next action can resolve a remaining criterion. Report what passed and what remains open.

## Checkpoint and context

Read [checkpoint guidance](references/checkpoint.md) for Compact, Resume, and Status. Write a checkpoint on request, before a controlled pause or compaction, or when verified work is likely to span sessions. Keep evidence in-session for uninterrupted work. On resume, recheck only evidence affected by changed dependencies.

Use the user's context target or a planning ceiling of 200,000 lead-context tokens, within host limits. Leave room for tool output and the response. Track total spend separately when available, including retries and workers. Report counts only when observed.

## Review and Review Plan

Review code against the requested behavior and report actionable findings with locations and evidence. Review Plan checks whether the PRD defines observable acceptance criteria, dependencies, and verification. Edit reviewed material when requested.
