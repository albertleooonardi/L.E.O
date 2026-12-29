# Inventory API retest with rollback

Three fresh Codex sessions built the same SQLite reservation API with `gpt-6.2-sol` at low reasoning effort. Both skill arms received the same Long Run invocation. The lean entrypoint had 368 words, down from 594, and kept optional verification and checkpoint guidance in references.

| Configuration | Acceptance checks | Total tokens | Uncached input | Agent time |
| --- | ---: | ---: | ---: | ---: |
| Plain Codex | 11/11 | 101,206 | 10,416 | 95.66 s |
| Prior L.E.O. | 11/11 | 110,884 | 12,764 | 102.15 s |
| Lean L.E.O. | 11/11 | 108,454 | 12,317 | 106.81 s |

Lean L.E.O. used **2.19% fewer total tokens** than prior L.E.O., calculated as `(110,884 − 108,454) ÷ 110,884 × 100`. It used **7.16% more** than plain Codex, calculated as `(108,454 − 101,206) ÷ 101,206 × 100`. Total tokens are input plus output, including cached input. The arms ran concurrently, and there was one generation per configuration.

The stricter grader installed a SQLite trigger that forced a reservation insert to fail. All three implementations left stock unchanged and successfully retried the same request after the trigger was removed. The earlier ten acceptance checks also passed, including concurrent stock contention and duplicate requests. Measured quality tied across the three arms. This run does not establish that the lean workflow yields a better app or consistent token savings.

[Raw output and traces](codex-reservations-retest.jsonl) · [Prompt and rollback grader](../reservations.py) · [Prior skill entrypoint](../fixtures/prior-leo/SKILL.md) · [Reproduce](../README.md)

[Plain Codex implementation](reservation-retest-apps/baseline/app.py) · [Prior L.E.O. implementation](reservation-retest-apps/prior-leo/app.py) · [Lean L.E.O. implementation](reservation-retest-apps/lean-leo/app.py)
