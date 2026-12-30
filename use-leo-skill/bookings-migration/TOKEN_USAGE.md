# Token usage: bookings migration

## Phase 1

| Item | Value |
| --- | --- |
| Date | 2026-12-30 |
| Model | `claude-opus-5-6` |
| L.E.O. | Yes, `/leo Long Run` |
| Subagents | None |
| Wall time | 1 min 32 s, from the prompt to the last response counted |
| Model calls counted | 4 |

| Category | Transcript | `/usage` (operator) |
| --- | ---: | ---: |
| Uncached input | 8 | |
| Cache reads | 247,957 | |
| Cache writes | 64,937 | |
| Output | 11,561 | |
| **Total** | **324,463** | |

### Phase 1 source and coverage

- Summed from the usage fields in the Claude Code session transcript, counting each
  model call once. Not cross-checked against `/usage`.
- Covers one user turn, from the `/leo` prompt through the last response recorded when
  this file was written.
- Final reply, and anything after this file was written: unavailable, not included.
- Cost: unavailable; the transcript figures used here are token counts only.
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
| Wall time | 1 min 12 s, from the prompt to the last response counted |
| Model calls counted | 5 |

| Category | Transcript | `/usage` (operator) |
| --- | ---: | ---: |
| Uncached input | 10 | |
| Cache reads | 331,199 | |
| Cache writes | 69,571 | |
| Output | 8,732 | |
| **Total** | **409,512** | |

### Phase 2 source and coverage

- Same method as Phase 1. Phase 2 ran in a new session with its own transcript, so its
  figures start at zero and the Phase 1 snapshot was not subtracted.
- If `/usage` figures added here turn out to be cumulative across both sessions,
  subtract the Phase 1 `/usage` figures first.
- Covers the `/leo Resume` prompt through the response that read the transcript.
- Writing this section and the final reply: unavailable, not included.
- Cost and `/usage` figures: unavailable.

### Phase 2 operator notes

- `/usage` captured at:
- Turns covered by `/usage`:
- Cost:
- Notes:

## Combined

Sum of the two tables above. Both leave out the end of their own phase.

| Category | Phase 1 | Phase 2 | Combined |
| --- | ---: | ---: | ---: |
| Uncached input | 8 | 10 | 18 |
| Cache reads | 247,957 | 331,199 | 579,156 |
| Cache writes | 64,937 | 69,571 | 134,508 |
| Output | 11,561 | 8,732 | 20,293 |
| **Total** | **324,463** | **409,512** | **733,975** |
| Wall time | 1 min 32 s | 1 min 12 s | 2 min 44 s |

The Phase 1 transcript now also shows its final call, which the Phase 1 snapshot
missed: 88,771 tokens and 10 s. With it, Phase 1 is 413,234 tokens in 1 min 42 s, and
the combined total is 822,746 tokens in 2 min 54 s. The pause between phases is not
counted.
