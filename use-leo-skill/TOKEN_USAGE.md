# Token usage: ASCII koi pond with L.E.O.

Run: `/leo Long Run`, 2026-12-29, model `claude-opus-5-6`, no subagents.

| Category | Tokens |
| --- | ---: |
| Uncached input | 40 |
| Cache read | 1,965,769 |
| Cache write | 104,793 |
| Output | 43,523 |
| **Total** | **2,114,125** |

- Model calls: 16
- Wall time: about 11 min 23 s, from the prompt to the last recorded response
- Largest context in one call: 180,578 tokens

Cache reads are 93% of the total. Each call re-reads the whole conversation from
the cache, so the same tokens are counted many times.

## What is counted

Everything from the `/leo` prompt to the final pond report: reading the brief,
writing the page, browser tests, screenshots and fixes. Installing the skill
earlier in the session (292,505 tokens over 4 calls) and writing this file are
not included.

## Source and limits

- Summed from the usage recorded in the Claude Code session transcript, counting
  each model call once. Not cross-checked against `/usage`.
- Cost is not included; the transcript figures used here are token counts only.
- Not a clean benchmark run. It continued an existing session, so every call also
  carried the earlier conversation and this setup's tool and skill lists. The
  context was already about 75,000 tokens before the pond started. A fresh
  session, as described in `evals/claude-code-manual.md`, would give different
  numbers.
