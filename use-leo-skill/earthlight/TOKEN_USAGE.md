# Token usage: Earthlight (with L.E.O.)

| Field | Value |
| --- | --- |
| Model | `claude-opus-5-6` |
| Run type | `/leo` Long Run, in an existing Claude Code session (VS Code extension) |
| Subagents | None |
| Model calls | 9 |
| Uncached input | 24 |
| Cache-read input | 2,955,987 |
| Cache-write input | 64,125 |
| Output | 33,902 |
| **Total** | **3,054,038** |
| Wall time | 8 min 9 s |
| Largest context in one call | 372,696 |
| Cost | Unavailable: not in the figures used here |

## Source and window

Summed from the usage recorded in the Claude Code session transcript, counting each model call once. The window
runs from the `/leo` prompt (2026-12-29 16:02:20 UTC) to the end of the command that read the counts (16:10:29 UTC).

**Included:** finding and preparing the textures (one source timed out and was replaced), design, code, builds,
browser checks, fixes, retries, screenshots, the clip and the frame rate test.

**Not included:** the call that wrote this file and the final report after it. Their usage isn't recorded until
after they finish.

## Limits

- 97% of the total is cache reads. The session already held about 308,000 tokens from earlier, unrelated work,
  and all 9 calls re-read it. That alone is roughly 2.8 million of the total.
- That context is also above the 200,000-token planning ceiling L.E.O. suggests.
- Don't use this total to judge L.E.O. A fair comparison needs a fresh session and an empty folder.

## Operator check

Not cross-checked against `/usage`, which only the operator can run. Its session figures also cover the earlier
work in this session.

| `/usage` field | Value |
| --- | --- |
| Input | _to be filled in_ |
| Cache read | _to be filled in_ |
| Cache write | _to be filled in_ |
| Output | _to be filled in_ |
| Cost | _to be filled in_ |
