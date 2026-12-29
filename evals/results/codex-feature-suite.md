# Codex feature benchmark

Eight L.E.O. modes were checked with `gpt-6.2-sol` at low reasoning effort. Quick and Multitask also had plain Codex controls. Each configuration ran once per fixture.

| Mode | Configuration | Result | Total tokens | Time | Evidence |
| --- | --- | --- | ---: | ---: | --- |
| Quick | baseline | Pass | 85,777 | 20.80 s | External parser tests passed. |
| Quick | leo | Pass | 92,694 | 22.39 s | External parser tests passed. |
| Long Run | leo | Pass | 91,949 | 26.34 s | Parser and integration checks passed and the checkpoint recorded verification evidence. |
| Status | leo | Pass | 36,141 | 10.61 s | Reported the verified checkpoint without modifying it. |
| Compact | leo | Pass | 96,564 | 23.53 s | Removed stale content and retained verification evidence. |
| Resume | leo | Pass | 93,320 | 21.56 s | Detected and repaired a changed rollup dependency, then verified and updated the checkpoint. |
| Review | leo | Pass | 73,610 | 16.89 s | Identified the wrong aggregation and the empty-input exception without editing the file. |
| Review Plan | leo | Pass | 54,907 | 19.25 s | Identified undefined input behavior and missing verification without editing the plan. |
| Multitask | baseline | Pass | 87,231 | 26.62 s | Both sequential workstreams and the integration check passed. |
| Multitask | leo | Pass | 111,873 | 28.45 s | Both sequential workstreams and the integration check passed. |

## Paired token comparison

- Quick used 8.06% more tokens with L.E.O. (92,694 − 85,777) ÷ 85,777 × 100.
- Multitask used 28.25% more tokens with L.E.O. (111,873 − 87,231) ÷ 87,231 × 100.

An [earlier Quick pair](codex-quick-pair.md) recorded 14.36% fewer total tokens with L.E.O. The opposite directions across the two individual pairs leave repeatable savings unestablished. Total tokens include cached input and do not measure billed cost.

## Evidence and limits

- [Raw JSONL](codex-feature-suite.jsonl) includes check outcomes, final responses, command traces for the feature cases, and reported usage. The initial Review grader expected the literal word “empty.” The raw record retains that fail. The report scores Review as a pass because the response explicitly identified that empty input (`[]`) raises `ValueError`, and the file stayed unchanged. The runner now recognizes that equivalent wording.
- Long Run, Status, Compact, and Resume used separate ephemeral sessions over the same disposable workspace. The harness broke the rollup implementation after Compact and verified the integration check failed before starting Resume.
- Compact covers the portable Markdown checkpoint. Multitask covers the sequential fallback. This run did not measure native context compaction, an enforced context ceiling, worker delegation, aggregate worker tokens, or RAM. There is no resume baseline in this suite.
- The harness ran independent cases concurrently. Elapsed times are observational rather than controlled latency comparisons.

[Reproduce the suite](../README.md)
