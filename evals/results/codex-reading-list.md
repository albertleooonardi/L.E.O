# Full-app benchmark — Reading list

Plain Codex and Codex with L.E.O. Long Run each built a reading-list web app from an empty repository. Both used `gpt-6.2-sol` at low reasoning effort and the same prompt, with a skill invocation prepended only for L.E.O.

| Metric | Plain Codex | L.E.O. Long Run |
| --- | ---: | ---: |
| External checks passed | 11/11 | 11/11 |
| Input tokens | 121,375 | 199,643 |
| Cached input tokens | 109,574 | 185,917 |
| Uncached input tokens | 11,801 | 13,726 |
| Output tokens | 5,306 | 5,434 |
| Total tokens | 126,681 | 205,077 |
| Elapsed time | 118.68 s | 128.84 s |

**Result.** Functional scores tied. L.E.O. spent 78,396 more total tokens, or **61.88% more**, calculated as `(205,077 − 126,681) ÷ 126,681 × 100`. Uncached input increased by 1,925 tokens. Total tokens include cached input, and elapsed time is observational because the builds ran concurrently. This is one pair.

## Output comparison

The screenshots show the actual HTML returned by each app, populated through its API with the same three books and one marked as read. Chrome rendered both at 900 × 760. The screenshots support visual comparison. The 11-point score measures tested behavior. It does not grade visual design, responsive breakpoints, or complete accessibility.

| Plain Codex | L.E.O. Long Run |
| --- | --- |
| ![Plain Codex reading list](reading-list-baseline.png) | ![L.E.O. reading list](reading-list-leo.png) |
| [Source](reading-list-apps/baseline/app.py) · [Run instructions](reading-list-apps/baseline/README.md) | [Source](reading-list-apps/leo/app.py) · [Run instructions](reading-list-apps/leo/README.md) |

The external grader exercised the apps through WSGI after generation. Checks covered startup documentation, listing, creating, updating, and deleting books, input errors, SQLite reopen, escaping, labeled controls, and the add form's redirect. Both Codex runs reported that sandboxed loopback binding prevented a live HTTP check. The external WSGI grader and rendered-browser screenshots did not require a listening server.

[Raw output and command traces](codex-reading-list.jsonl) · [Prompt and benchmark runner](../full_app.py) · [Acceptance grader](../grade_reading_list.py) · [Reproduce](../README.md)
