# Token usage: Agent Studio with L.E.O.

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| Run mode | `/leo Long run`, one fresh session |
| Workers started | 0 |
| Other skills loaded | `frontend-design`. A session hook also added the `using-superpowers` instructions. |

| Category | Lead | Workers | Total |
| --- | ---: | ---: | ---: |
| Uncached input | 36 | None ran | 36 |
| Cache reads | 1,735,193 | None ran | 1,735,193 |
| Cache writes | 144,622 | None ran | 144,622 |
| Output | 58,089 | None ran | 58,089 |
| **Total tokens** | **1,937,940** | **None ran** | **1,937,940** |
| Model calls | 15 | 0 | 15 |
| Elapsed time | | | 12 min 37 s |

No worker usage is missing, because no workers were started.

## What this covers

- **From:** 14:50:13 UTC, when the prompt was sent.
- **To:** 15:02:50 UTC, when the final browser check finished with 67 of 67 passing. This includes reading the brief, building, fixing defects, and every check run.
- **Not included:** the closing calls that wrote this file, looked over the result, and replied. Their usage was not final when this was written.

## Source and limits

- The figures come from the usage fields in the Claude Code session transcript. Each model call is counted once by its message ID, because the transcript repeats usage across lines.
- They were not compared with `/usage`, and they are not a bill.
- Cache reads count the same context again on every call, so they make up most of the total.
