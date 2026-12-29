# Codex Quick mode benchmark

One paired run on the duration parser fixture. Both versions passed the same external checks. L.E.O. used 14.36% fewer total tokens and took 8.90% less time in this pair.

| Metric | Plain Codex | L.E.O. Quick |
| --- | ---: | ---: |
| External checks | Pass | Pass |
| Input tokens | 85,654 | 73,305 |
| Cached input tokens | 79,402 | 65,740 |
| Uncached input tokens | 6,252 | 7,565 |
| Output tokens | 384 | 379 |
| Total tokens | 86,038 | 73,684 |
| Elapsed time | 18.31 s | 16.68 s |

## Calculation

- Plain Codex total = 85,654 input + 384 output = 86,038 tokens.
- L.E.O. total = 73,305 input + 379 output = 73,684 tokens.
- Token reduction = (86,038 − 73,684) ÷ 86,038 × 100 = 14.36%.
- Time reduction = (18.31 − 16.68) ÷ 18.31 × 100 = 8.90%.
- Uncached input = input − cached input. Cached input is already included in total input.

## Run and grading

The [runner](../benchmark.py) opened two fresh Codex sessions with `gpt-6.2-sol` at low reasoning effort, each in a disposable Git repository with the same parser and task. The L.E.O. run included the portable skill and an explicit Quick mode invocation. Grading ran after each session and covered mixed-case units, surrounding whitespace, existing lowercase behavior, and invalid inputs.

```sh
python3 evals/benchmark.py --model gpt-6.2-sol --pairs 1
```

The [JSONL](codex-quick-pair.jsonl) preserves the completed pair's console output. The screenshot is a rendering of that output and the calculated totals. A single pair does not establish repeatable savings. L.E.O. used more uncached input, so the total-token reduction alone does not establish a lower bill. This fixture does not measure delegation, checkpoint/resume, or RAM.
