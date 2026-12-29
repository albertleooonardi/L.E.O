# Token usage: Last Train to Aonami (with L.E.O.)

| Field | Value |
| --- | --- |
| Model | `claude-opus-5-6` |
| Run type | `/leo`, worked as a Long Run, in an existing Claude Code session (VS Code extension) |
| Subagents | None |
| Model calls | 4 |
| Uncached input | 10 |
| Cache-read input | 1,115,700 |
| Cache-write input | 43,879 |
| Output | 25,954 |
| **Total** | **1,185,543** |
| Elapsed wall time | 4 min 13 s |
| Largest context in one call | 304,616 |
| Cost | Unavailable: not in the figures used here |

## Source

Summed from the usage recorded in the Claude Code session transcript, counting each model call once, from the
`/leo` prompt onwards.

## What is included

Design, code, install, builds, browser tests, screenshots, the recording, fixes, and the call that read these
counts.

**Not included:** the call that wrote this file and the final build report after it. Their usage isn't
recorded until after they finish.

## Limits: do not read this as a L.E.O. saving

An earlier build of the same brief, made without invoking L.E.O. in the same session, used 2,327,945 tokens
over 10 calls. The two totals are not a fair comparison:

- This run came second. It already knew the layout and page-load bugs found in the first build.
- It reused the first build's browser test scripts and its drawn 青波 characters, and followed the same
  project structure. The scene, title lettering, train, station and layout are new.
- The session already held about 260,000 tokens of context, and every call re-read it. That is 94% of the
  total, and it is above the 200,000-token planning ceiling L.E.O. suggests.

A fair test needs a fresh session and an empty folder for each arm.

## Operator check

Not cross-checked against `/usage`, which only the operator can run. Its session figures also cover the
earlier work in this session.

| `/usage` field | Value |
| --- | --- |
| Input | _to be filled in_ |
| Cache read | _to be filled in_ |
| Cache write | _to be filled in_ |
| Output | _to be filled in_ |
| Cost | _to be filled in_ |
