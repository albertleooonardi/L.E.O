# Inventory reservation API benchmark

Both Codex sessions built a SQLite-backed JSON reservation API from the same brief using `gpt-6.2-sol` at low reasoning effort. The L.E.O. arm used the revised Long Run workflow with risk-based verification and conditional checkpoints.

| Metric | Plain Codex | L.E.O. Long Run |
| --- | ---: | ---: |
| Acceptance checks | 10/10 | 10/10 |
| Input tokens | 96,475 | 106,372 |
| Cached input tokens | 86,291 | 93,920 |
| Uncached input tokens | 10,184 | 12,452 |
| Output tokens | 4,014 | 4,307 |
| Total tokens | 100,489 | 110,679 |
| Agent elapsed time | 92.83 s | 100.40 s |

L.E.O. used **10.14% more total tokens**, calculated as `(110,679 − 100,489) ÷ 100,489 × 100`. Both sessions used in-process verification. L.E.O.'s trace shows it read the backend verification guidance and finished without writing a checkpoint. There was one build per configuration and the runs were concurrent. The pair compares revised L.E.O. with plain Codex. It does not isolate the effect of the revision against an earlier L.E.O. build.

The grader checked stock initialization, validation, reservations, duplicate keys, persistence after reopening, concurrent cancellations, stock contention, and simultaneous retries using the same key. A tenth check verified startup documentation. The nine API checks passed on three additional regrades of each saved implementation. These were regrades of the same code, not extra Codex generations.

[Prompt and grader](../reservations.py) · [Raw traces and usage](codex-reservations.jsonl) · [Plain Codex implementation](reservation-apps/baseline/app.py) · [L.E.O. implementation](reservation-apps/leo/app.py) · [Reproduce](../README.md)
