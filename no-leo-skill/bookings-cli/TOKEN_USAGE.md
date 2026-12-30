# Token usage: bookings CLI

| Field | Phase 1 | Phase 2 |
| --- | --- | --- |
| Model | `claude-opus-5-6` | `claude-opus-5-6` |
| L.E.O. used | No | No |
| Subagents | None used | None used |
| Skills | Superpowers `using-superpowers` (loaded automatically) and `test-driven-development` | No new ones; the Phase 1 skills were still in context |
| Model responses | 6 | 4 |
| Wall time | 1 min 41 s | 1 min 1 s |

| Tokens | Uncached input | Cache reads | Cache writes | Output | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Phase 1 snapshot, as first reported | 10 | 342,778 | 72,116 | 11,693 | **426,597** |
| Phase 1 closing message, not in the snapshot | 2 | 92,402 | 2,045 | 851 | **95,300** |
| Phase 1, complete | 12 | 435,180 | 74,161 | 12,544 | **521,897** |
| Phase 2 | 10 | 392,262 | 11,710 | 8,040 | **412,022** |
| Combined | 22 | 827,442 | 85,871 | 20,584 | **933,919** |

Combined wall time: 2 min 42 s, leaving out the pause between the phases.

## Source and turns covered

- Source: `usage` records in the local Claude Code transcript for session `107e07eb-0025-4de1-9228-f639d291493a`, counting each response once.
- These records are per response, not cumulative, so the phases are split by timestamp and nothing had to be subtracted.
- Phase 1: the first user turn, 2026-12-30T13:25:32.930Z to 2026-12-30T13:27:14.100Z. The snapshot stopped at 2026-12-30T13:27:06.221Z and gave 1 min 33 s, before the closing message.
- Phase 2: the second user turn, 2026-12-30T13:29:02.893Z to 2026-12-30T13:30:04.182Z. It includes the response that wrote this file, but not the closing message sent afterwards.
- Both phases ran in one session. Phase 2 re-read the Phase 1 conversation on every response, which raises its cache reads.

## Unavailable or unverified

- Phase 2 closing message, tokens and time: unavailable when this was written. The Phase 2 and combined figures are slightly low because of it.
- Billed cost: unavailable. The transcript records tokens, not cost.
- `/usage` figures: unavailable to the model. Not cross-checked.
- Plugin, skill and connector instructions loaded in the session count towards the input and cache figures.

## Operator's /usage figures (to fill in)

If `/usage` shows session totals, they are cumulative: subtract the Phase 1 row to get Phase 2.

| Phase | Uncached input | Cache reads | Cache writes | Output | Total | Cost | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phase 1 | | | | | | | |
| Phase 2 | | | | | | | |
| Combined | | | | | | | |
