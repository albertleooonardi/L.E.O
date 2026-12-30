# Token usage: Agent Studio, plain Claude Code (no L.E.O. skill)

| Category | Lead | Workers |
| --- | ---: | ---: |
| Uncached input | 30 | None started |
| Cache reads | 1,602,605 | None started |
| Cache writes | 135,561 | None started |
| Output | 52,350 | None started |
| **Total** | **1,790,546** | **None started** |

- Model: `claude-opus-5-6`, 14 model responses
- Real worker count: 0
- Elapsed time: 9 min 12 s

## What this covers

- From the build request to the response that wrote this file. That includes
  planning, building, testing, fixes, and documents.
- Not included: the final summary message, and anything after it. A session
  cannot count its own last response from inside.
- No worker usage is missing, because no worker ran.
- Cache reads are the same conversation read again on each response, so they
  make up most of the total.
- The session loaded many plugins, skills, and connector tools. Their
  instructions are part of the input and cache figures.

## Source

Summed from the `usage` records in this session's local Claude Code transcript
(`8179860d-9dfa-41ee-b4ba-c8a58f6a0de6`), counting each response once. Not
cross-checked against `/usage`.
