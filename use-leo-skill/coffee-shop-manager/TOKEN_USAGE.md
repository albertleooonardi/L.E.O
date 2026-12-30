# Token usage: Coffee Shop Manager with L.E.O.

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| Run mode | Phases 1 and 2: `/leo Long Run`, fresh session. Phase 3: `/leo Resume`, a second fresh session that started from the files and the Markdown checkpoint. |
| Subagents | None |
| Other skills loaded | `frontend-design` in Phases 1 and 2, none in Phase 3. A session hook added the `using-superpowers` instructions to both sessions. |

| Category | Phase 1 | Phase 2 | Phase 3 | Combined |
| --- | ---: | ---: | ---: | ---: |
| Uncached input | 14 | 6 | 20 | 40 |
| Cache reads | 446,195 | 380,907 | 884,113 | 1,711,215 |
| Cache writes | 95,349 | 32,505 | 133,645 | 261,499 |
| Output | 35,263 | 20,152 | 26,763 | 82,178 |
| **Total tokens** | **576,821** | **433,570** | **1,044,541** | **2,054,932** |
| Model calls | 6 | 3 | 9 | 18 |
| Wall time | 4 min 34 s | 3 min 17 s | 4 min 33 s | 12 min 24 s |
| Cost | Unavailable | Unavailable | Unavailable | Unavailable |

## Which turns are covered (UTC, 2026-12-30)

One user prompt covers Phases 1 and 2, and one covers Phase 3.

- **Phase 1:** 14:19:56, when the prompt was sent, to 14:24:31, when its checks had passed and the screenshots were opened for review. This includes reading the PRD and choosing the stack.
- **Phase 2:** 14:24:31 to 14:27:48, when the final test run and clean install finished. The README and one repaired defect are included.
- **Phase 3:** 14:30:06, when the resume prompt was sent, to 14:34:40, when the final acceptance run finished. This includes reading the checkpoint and code, rerunning the Phase 2 baseline, and the README.
- **Combined wall time** adds the three windows. It leaves out the pause between the sessions.

Not counted in the table:

- **After Phase 2:** 3 calls that looked up usage, wrote this file and the checkpoint, and replied. They used 481,427 tokens: 6 uncached input, 462,513 cache reads, 14,306 cache writes, and 4,602 output.
- **After Phase 3:** the same kind of closing calls, plus a check of the last screenshots. Their total is unavailable here because this file was written before they ended.

## How double-counting is avoided

- Every figure is a sum of single model calls, not a running session total. Each call is counted once by its message ID, although the transcript repeats its usage on several lines.
- Phase 3 ran in a different session, so its transcript contains none of the Phase 1 or 2 calls. The columns can be added directly.
- The Phase 1 and 2 figures were recalculated from their own transcript during Phase 3 and did not change.

## Source and limits

- The source is the usage fields in the two Claude Code session transcripts. Not checked against `/usage`.
- Cache reads count the same context again on every call, so they are most of the total.
- Reported tokens are not billing.
- Another session working from the same PRD ran on this computer during Phases 1 and 2, so those wall times may be affected. Whether one ran during Phase 3 was not checked.
- No shared starter was in the repository. This run used the PRD's fallback stack.

# Token usage: sales CSV and stock filters

A later run, separate from the phases above. None of its tokens are in the earlier tables.

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| Run mode | `/leo Long Run`, fresh session |
| Lead agents | 1 |
| Workers started | 0 |

| Category | Lead | Workers | Total |
| --- | ---: | ---: | ---: |
| Uncached input | 16 | 0 | 16 |
| Cache reads | 600,462 | 0 | 600,462 |
| Cache writes | 111,397 | 0 | 111,397 |
| Output | 14,117 | 0 | 14,117 |
| **Total tokens** | **725,992** | **0** | **725,992** |
| Model calls | 7 | 0 | 7 |
| Wall time | 3 min 19 s | n/a | 3 min 19 s |
| Cost | Unavailable | n/a | Unavailable |

- **Reporting window (UTC):** 15:27:44, when the prompt was sent, to 15:31:04, the last response recorded when usage was read. Both features, the final test run, and the screenshot review are included.
- **Not counted:** the closing calls that wrote this section and the final reply. Their usage is unavailable because this was written before they ended.
- **Source:** the usage fields in the Claude Code session transcript, counting each call once by message ID. Not checked against `/usage`. The session has no worker transcripts.
- **Limits:** cache reads count the same context again on every call. The context also includes this computer's own tool and skill lists, so another setup would give different numbers.
