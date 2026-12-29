# Checkpoint and resume

Use a user-specified path or `.leo/checkpoints/<task-slug>.md` in the workspace. Reuse the run's path on updates. Give separate runs distinct paths. If resuming with several plausible checkpoints, select by the user's task or ask which one they mean. Preserve existing unrelated edits. Keep secrets, raw transcripts, and large command outputs out of the file.

Use this structure and omit fields that do not apply:

```markdown
# Checkpoint for <task>

Status: active | paused | verified

## Target
- <criterion and intended check>

## Verification
- <criterion> — passed | open | blocked
  - Evidence: <command and observed result, or reason pending>
  - Dependencies: <files, inputs, environment, or assumptions>
  - Recorded state: <revision and relevant working-tree state, if available>

## Decisions and current work
- <decision, reason, and affected paths>

## Next action
- <next concrete step or blocker>
```

For **Compact**, update the checkpoint before triggering native compaction if available. If native compaction is unavailable, the saved file supports a fresh session. Capture relevant uncommitted state as well as the revision. A revision alone cannot identify working-tree changes.

For **Resume**, read the checkpoint and inspect the current workspace. Compare each relevant dependency with the state recorded at verification. Reopen criteria affected by changes or whose evidence can no longer be trusted. Keep evidence for unaffected criteria and continue at the first open item that can be advanced. Preserve the saved target unless the user changes it.

For **Status**, read the checkpoint if one exists and report verified criteria, pending work, the blocker, and the next action. Include usage only when measured.
