# Token usage: Earthlight

| Field | Value |
| --- | --- |
| Model | `claude-opus-5-6` |
| Run type | Plain Claude Code, without the L.E.O. skill |
| Subagents | None used |
| Model responses | 13 |
| Wall time | 10 min 16 s |

| Category | Tokens |
| --- | ---: |
| Uncached input | 30 |
| Cache-read input | 3,412,843 |
| Cache-write input | 69,680 |
| Output | 39,660 |
| **Total** | **3,522,213** |

## Source and measurement window

- Source: observed `usage` records in the local Claude Code transcript for session `7f28c09d-7dd4-443a-9496-7620dba07240`, counting each response once.
- Window: from the build request (2026-12-29T16:02:31.317Z) to the last response logged when this file was written (2026-12-29T16:12:47.637Z).
- Included: finding textures, build, verification, retries and fixes.
- The response that wrote this report is included.
- The final chat summary, sent after this file was written, is **not** included.

## Limitations

- This was the third project built in the same session. Tokens from the earlier two are excluded, but their conversation was still in context and was re-read on every response, so the cache-read figure is much higher than a fresh session would show.
- Plugin, skill and connector instructions loaded in the session also count towards input and cache figures.
- Cost: unavailable. The transcript records tokens, not billed cost.
- Not cross-checked against `/usage`, which only the operator can run. Its Session figures will also cover the earlier projects.

## Operator's /usage figures (to fill in)

| Uncached input | Cache read | Cache write | Output | Cost |
| ---: | ---: | ---: | ---: | ---: |
| | | | | |
