# Agentic Swarm Optimization

After a brief inspection, score the current task or milestone. Use facts from the brief and workspace. Keep uncertainty explicit.

| Factor | 0 | 1 | 2 |
| --- | --- | --- | --- |
| Scope | One small change | One feature spans several files | Several features or system boundaries |
| Uncertainty | Approach and expected result are clear | Some investigation needed | Approach or failure cause remains unclear |
| Risk | Local, reversible change | Shared behavior may change | Persistence, permissions, concurrency, or migration at risk |
| Verification | One focused check | Several checks | End-to-end, failure, or concurrency checks |

Add the four scores. **Easy (0–2)** uses the lead alone. **Medium (3–5)** uses the lead alone by default and considers one worker. **Hard (6–8)** considers up to two workers, starting with one. These are default limits. Honor the user's requested limits and host permissions.

Decide separately whether a handoff is worthwhile. Compare the work a worker can remove from the lead's path or independently verify with the effort to brief the worker, duplicate context, and integrate the result. Delegate only when you can name an independent deliverable or verification question, its inputs, its scope, and the evidence to return. Keep work sequential when it depends on a shared unresolved decision or when worker tools are unavailable or unauthorized. Add a second worker only for a distinct assignment. The lead owns integration and final verification.

Record one line with the score, worker count excluding the lead, and reason. For example, `Hard 7/8 · 1 worker · independently verify concurrent completion; lead owns the transaction.` Revise the allocation when new evidence changes the risk, scope, or independence of the work. Record changes in the checkpoint when one is needed.

For benchmark runs, record the initial and final allocation, elapsed time, acceptance checks, and combined lead and worker token usage when available. Mark missing worker usage as unavailable. The score estimates difficulty and does not estimate a numeric token saving.
