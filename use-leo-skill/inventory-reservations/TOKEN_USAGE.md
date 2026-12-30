# Token usage: inventory reservations

## Phase 1

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| L.E.O. | Yes, `/leo Long Run` |
| Subagents | None |
| Elapsed time | 1 min 52 s, from the prompt to the last response counted |
| Model calls counted | 4 |

| Category | Transcript | `/usage` (operator) |
| --- | ---: | ---: |
| Uncached input | 8 | |
| Cache reads | 245,856 | |
| Cache writes | 64,464 | |
| Output | 12,569 | |
| **Total** | **322,897** | |

### Phase 1 source and coverage

- Summed from the usage fields in the Claude Code session transcript, counting each
  model call once. Not cross-checked against `/usage`.
- Covers one user turn, from the `/leo` prompt through the response that read the
  transcript. That includes the server, tests, README and checkpoint.
- Writing this file and the final reply: unavailable, not included.
- Cost and `/usage` figures: unavailable.
- Cache reads count the same context again on every call.

### Phase 1 operator notes

- `/usage` captured at:
- Turns covered by `/usage`:
- Cost:
- Notes:

## Phase 2

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| L.E.O. | Yes, `/leo Resume` |
| Subagents | None |
| Elapsed time | 3 min 43 s, from the prompt to the last response counted |
| Model calls counted | 8 |

| Category | Transcript | `/usage` (operator) |
| --- | ---: | ---: |
| Uncached input | 18 | |
| Cache reads | 830,600 | |
| Cache writes | 22,481 | |
| Output | 18,304 | |
| **Total** | **871,403** | |

### Phase 2 source and coverage

- Same method as Phase 1. Phase 2 continued the Phase 1 session, so only calls after the
  `/leo Resume` prompt are counted. Each one also re-read the Phase 1 conversation.
- Covers one user turn, from the `/leo Resume` prompt through the response that read the
  transcript. That includes the dashboard, browser test, README and checkpoint.
- Writing this section and the final reply: unavailable, not included.
- Cost and `/usage` figures: unavailable. If `/usage` is read now, it covers both phases.

### Phase 2 operator notes

- `/usage` captured at:
- Turns covered by `/usage`:
- Cost:
- Notes:

## Phase 3

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| L.E.O. | Yes, `/leo Resume` |
| Subagents | None |
| Elapsed time | 1 min 36 s, from the prompt to the last response counted |
| Model calls counted | 3 |

| Category | Transcript | `/usage` (operator) |
| --- | ---: | ---: |
| Uncached input | 8 | |
| Cache reads | 378,283 | |
| Cache writes | 11,714 | |
| Output | 9,850 | |
| **Total** | **399,855** | |

### Phase 3 source and coverage

- Same method and same session as Phases 1 and 2. Only calls after the Phase 3
  `/leo Resume` prompt are counted.
- Covers one user turn, from that prompt through the response that first wrote this section.
  That includes the two-client test, screenshots, README and checkpoint.
- **The report to the user is not included**, nor is the correction of these
  figures just before it. Their figures were unavailable at that point.
- Cost and `/usage` figures: unavailable.

### Phase 3 operator notes

- `/usage` captured at:
- Turns covered by `/usage`:
- Cost:
- Notes:

## Combined

| Category | Phase 1 | Phase 2 | Phase 3 | Combined |
| --- | ---: | ---: | ---: | ---: |
| Uncached input | 16 | 22 | 8 | 46 |
| Cache reads | 600,512 | 1,066,739 | 378,283 | 2,045,534 |
| Cache writes | 72,631 | 28,609 | 11,714 | 112,954 |
| Output | 14,907 | 20,732 | 9,850 | 45,489 |
| **Total** | **688,066** | **1,116,102** | **399,855** | **2,204,023** |
| Model calls | 8 | 10 | 3 | 21 |
| Elapsed time | 4 min 20 s | 4 min 3 s | 1 min 36 s | 9 min 59 s |

- All three phases ran in one session. Its calls were split at the three `/leo` prompts,
  so each call is counted once, in one phase. No cumulative figures were added together.
- Phases 1 and 2 are higher here than in their own sections. Those were written before
  their phase ended. This table uses the finished transcript, so it includes their final
  calls and their reports to the user. **Phase 3's report is not included.**
- Phase 1's elapsed time includes a 2 min wait on a hung directory listing. The pauses
  between phases are not counted.
- If `/usage` figures are added, a reading taken after Phase 3 covers all three phases.
