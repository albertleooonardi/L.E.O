# L.E.O.

**LLM Efficiency Orchestrator** is an Agent Skill for Codex, Gemini CLI, and Claude Code. It guides coding agents toward a verified result with effort matched to the task.

Quick mode handles small changes directly with a focused check. Long run tracks acceptance criteria, delegates independent work when useful, and saves Markdown checkpoints so a fresh session can resume with the evidence it needs.

L.E.O. chooses checks by task. A landing page calls for rendered layout and interaction checks. A stateful backend calls for evidence about stored data, retries, and concurrent operations. Work that fits in one uninterrupted session keeps verification evidence in the session.

[Install and use L.E.O.](skills/README.md) · [Skill package](skills/leo/) · [Product requirements](docs/leo-skill-prd.md)

L.E.O. runs inside the host agent and requires no separate service or dependencies of its own.

## Codex benchmark

Both Codex configurations passed the same external checks for a parser fix using `gpt-6.2-sol` at low reasoning effort.

| Configuration | Result | Total tokens | Time |
| --- | --- | ---: | ---: |
| Plain Codex | Pass | 86,038 | 18.31 s |
| L.E.O. Quick | Pass | 73,684 | 16.68 s |

L.E.O. used **14.36% fewer total tokens** in this pair, calculated as `(86,038 − 73,684) ÷ 86,038 × 100`. L.E.O. used 7,565 uncached input tokens compared with 6,252 for plain Codex, so the headline measures total tokens rather than billed cost. This is one Quick-mode pair.

[Run the benchmark](evals/README.md) · [Method and calculations](evals/results/codex-quick-pair.md) · [Recorded output](evals/results/codex-quick-pair.jsonl)

![Rendered screenshot of the recorded Codex benchmark output](evals/results/codex-quick-pair.png)

### Full feature benchmark

All eight scored modes passed on Codex. Resume detected a changed dependency, repaired it, and updated the checkpoint in a fresh session. In the paired controls for this suite, L.E.O. used **8.06% more tokens in Quick** and **28.25% more in sequential Multitask**. The Quick result went in the opposite direction from the earlier pair above. Native compaction and worker delegation were outside this run.

[Feature results and calculations](evals/results/codex-feature-suite.md) · [Raw run output](evals/results/codex-feature-suite.jsonl)

### Full-app comparison

Both versions built a Python and SQLite reading-list app from an empty repository and passed **11 of 11** external checks.

| Configuration | Checks | Total tokens | Time |
| --- | ---: | ---: | ---: |
| Plain Codex | 11/11 | 126,681 | 118.68 s |
| L.E.O. Long Run | 11/11 | 205,077 | 128.84 s |

At the same functional score, L.E.O. used **61.88% more total tokens** in this pair. Plain Codex was more token-efficient on this fixture. The result measures one build per configuration.

[Full report and calculations](evals/results/codex-reading-list.md) · [Plain Codex screenshot](evals/results/reading-list-baseline.png) · [L.E.O. screenshot](evals/results/reading-list-leo.png) · [Raw output](evals/results/codex-reading-list.jsonl)

![Reading-list apps side by side, with Plain Codex on the left and L.E.O. Long Run on the right](evals/results/reading-list-side-by-side.png)

### Animated Astro landing page

Both agents built the same landing-page brief with Astro and Tailwind CSS, using `gpt-6.2-sol` at low reasoning effort. Both builds passed, and Chrome verified navigation targets, desktop and mobile overflow, animation, reduced motion, and the other scored requirements.

| Configuration | Chrome checks | Total tokens | Agent time |
| --- | ---: | ---: | ---: |
| Plain Codex | 9/9 | 175,064 | 138.44 s |
| L.E.O. Long Run | 9/9 | 180,911 | 126.52 s |

At the same measured functional score, L.E.O. used **3.34% more tokens**, calculated as `(180,911 − 175,064) ÷ 175,064 × 100`. It finished 11.92 seconds sooner in this concurrent pair. A single pair cannot establish repeatable savings or a reliable speed difference, and the automated score covers behavior. Visual preference can be assessed from the screenshots.

| Plain Codex | L.E.O. Long Run |
| --- | --- |
| [![Plain Codex desktop layout](evals/results/canopy-sites/baseline-desktop.png)](evals/results/canopy-sites/baseline-desktop.png) | [![L.E.O. desktop layout](evals/results/canopy-sites/leo-desktop.png)](evals/results/canopy-sites/leo-desktop.png) |
| [Mobile](evals/results/canopy-sites/baseline-mobile.png) | [Mobile](evals/results/canopy-sites/leo-mobile.png) |

[Full analysis](evals/results/codex-canopy.md) · [Agent output](evals/results/codex-canopy.jsonl) · [Browser results](evals/results/codex-canopy-browser.jsonl) · [Reproduce](evals/README.md)

### Concurrent inventory reservation API

Both versions built a SQLite-backed reservation API and passed **10 of 10** acceptance checks, including concurrent requests that could oversell stock or restore it twice. This run used the revised L.E.O. verification workflow.

| Configuration | Checks | Total tokens | Agent time |
| --- | ---: | ---: | ---: |
| Plain Codex | 10/10 | 100,489 | 92.83 s |
| L.E.O. Long Run | 10/10 | 110,679 | 100.40 s |

L.E.O. used **10.14% more total tokens** at the same measured correctness in this pair. It completed its verification in one session without writing a checkpoint.

[Method, calculations, and generated source](evals/results/codex-reservations.md) · [Raw output](evals/results/codex-reservations.jsonl)

#### Lean L.E.O. retest with rollback

All three builds passed **11 of 11** checks, including the new SQLite write-failure and rollback test. Lean L.E.O. used **108,454 tokens**, down **2.19%** from prior L.E.O.'s **110,884**. Plain Codex used **101,206**, so it still used fewer tokens at the same measured quality in this run.

[Retest results and generated apps](evals/results/codex-reservations-retest.md) · [Raw traces](evals/results/codex-reservations-retest.jsonl)

### Animated ASCII koi pond

Both builds delivered a standalone HTML canvas animation from the same koi pond brief. In a one-minute Chrome observation, both showed six moving 12-point-spine fish, rendered about 60 redraws per second, and responded to feeding, a fast pointer sweep, pause, count changes, resize, and reduced motion. The browser recorded no console errors or external requests.

| Configuration | Total tokens | Agent time |
| --- | ---: | ---: |
| Plain Codex | 1,183,582 | 364.66 s |
| Lean L.E.O. | 1,358,478 | 402.22 s |

Lean L.E.O. used **14.78% more total tokens** with the same observed interaction results in this pair. The animation styles differ. Plain Codex drew a denser water texture and a rounded stone edge. L.E.O. drew sparser water and longer tail strokes.

[![Watch the edited side-by-side koi comparison](evals/results/koi-ponds/koi-side-by-side.png)](evals/results/koi-ponds/koi-side-by-side.webm)

[Play or download the WebM](evals/results/koi-ponds/koi-side-by-side.webm) · [Comparison report, screenshots, and both HTML files](evals/results/codex-koi-pond.md) · [Raw token records](evals/results/codex-koi-pond.jsonl) · [Browser observations](evals/results/codex-koi-pond-browser.jsonl)
