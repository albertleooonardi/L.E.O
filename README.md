![L.E.O.](docs/assets/banner.svg)

# L.E.O.

**LLM Execution Orchestrator** is a portable skill for planning, verifying, and resuming coding work across Codex, Claude Code, and Gemini CLI. The benchmarks measure whether that workflow improves output quality or reduces the cost of getting to a verified result.

Quick mode handles small changes directly with a focused check. Long run tracks acceptance criteria, delegates independent work when useful, and saves Markdown checkpoints so a fresh session can resume with the evidence it needs.

L.E.O. chooses checks by task. A landing page calls for rendered layout and interaction checks. A stateful backend calls for evidence about stored data, retries, and concurrent operations. Work that fits in one uninterrupted session keeps verification evidence in the session.

[Install and use L.E.O.](skills/README.md) · [Skill package](skills/leo/) · [Product requirements](docs/leo-skill-prd.md)

L.E.O. runs inside the host agent and requires no separate service or dependencies of its own.

## How the skill works

```mermaid
flowchart TD
    A["User brief and acceptance criteria"] --> B["Host loads the L.E.O. skill"]
    B --> C{"Scope of the work?"}
    C -->|Small and clear| Q["Quick: make the scoped change"]
    C -->|Several checks or milestones| L["Long Run: pick the next open criterion"]
    L --> D{"Would an authorized worker help?"}
    D -->|Yes| W["Delegate one bounded piece of work"]
    D -->|No| X["Execute directly"]
    Q --> V["Run the smallest check that proves the result"]
    W --> V
    X --> V
    V --> T{"Target verified?"}
    T -->|Yes| F["Report evidence and stop"]
    T -->|No, next action available| L
    T -->|No, pause or carry over| P["Save Markdown checkpoint"]
    P --> R["Resume: compare saved evidence with current files"]
    R --> L
```

**The host runs the tools.** L.E.O. supplies the instructions for choosing a check, deciding when to delegate, and knowing when to stop. The same skill can ask for a browser check on a landing page, a rollback test on an inventory API, or a targeted test on a small fix.

**The workflow branches based on evidence.** A small change can finish after one check. A larger change keeps working on unresolved acceptance criteria, with delegation only when the host allows it and a bounded handoff helps. Review and Review Plan use the same criteria to identify gaps in a diff or specification. Multitask also checks that the independent pieces work together.

**Continuity lives in a Markdown checkpoint.** At a handoff, save the target, passed checks, their dependencies, and the next action. Resume uses that file and the current workspace. It rechecks evidence affected by changes and reuses the rest. Compact refreshes the checkpoint, with native compaction dependent on the host. Status reads the saved evidence and reports what remains.

## What the benchmarks show

Plain Codex used fewer total tokens in most of the recorded paired runs. One early Quick pair went the other way. The larger paired tasks tied on their scored functional checks, while visual preference was left separate. The results so far support testing L.E.O.'s workflow and handoff behavior. They do not establish reliable token savings or better creative output.

To see whether that holds with Claude, run the [manual Claude Code comparison](evals/claude-code-manual.md) with the same model and brief in a fresh plain session and a fresh L.E.O. session.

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

The [earlier Codex koi pond benchmark](evals/results/codex-koi-pond.md) includes its own video, browser observations, and token records.

## Claude Code comparison — Animated ASCII koi pond

[Play or download the full 16-second WebM](https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/evals/results/claude-koi-comparison/koi-side-by-side.webm). The loop below previews the motion inline on GitHub. Plain Claude Code is on the left and Claude Code with L.E.O. is on the right. Both ponds use the same viewport, with a food drop six seconds into the clip.

[![Animated side-by-side preview of both Claude Code koi ponds](evals/results/claude-koi-comparison/koi-preview.gif)](https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/evals/results/claude-koi-comparison/koi-side-by-side.webm)

| Configuration | Reported total tokens | Reported time |
| --- | ---: | ---: |
| Plain Claude Code | 2,052,931 | 15m 32s |
| Claude Code with L.E.O. | 2,114,125 | ~11m 23s |

The L.E.O. log reports **2.98% more tokens** and approximately **4m 9s less time**. The plain run includes an interrupted attempt, and the L.E.O. run continued an existing session. These differences describe the recorded runs.

[Plain app](no-leo-skill/index.html) · [L.E.O. app](use-leo-skill/index.html) · [Plain token log](no-leo-skill/TOKEN_USAGE.md) · [L.E.O. token log](use-leo-skill/TOKEN_USAGE.md) · [Browser observations](evals/results/claude-koi-comparison/browser.jsonl)

## Claude Code comparison — Last Train to Aonami

Both Astro and Tailwind projects built successfully. Chrome verified Dusk, Night, and Dawn, the 390px layout, and reduced-motion startup with working Play and Pause.

| Configuration | Reported total tokens | Reported time |
| --- | ---: | ---: |
| Plain Claude Code | 2,286,820 | 9m 46s |
| Claude Code with L.E.O. | 1,185,543 | 4m 13s |

The L.E.O. log reports **48.16% fewer tokens** and **5m 33s less elapsed time**. This was a manual comparison with different session history and reporting boundaries. The L.E.O. run followed an earlier build of the same brief and reused some work, so the figures do not establish a token saving attributable to the skill.

[![Animated side-by-side preview of Last Train to Aonami](evals/results/claude-aonami-comparison/aonami-preview.gif)](https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/evals/results/claude-aonami-comparison/aonami-side-by-side.webm)

[Play or download the video](https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/evals/results/claude-aonami-comparison/aonami-side-by-side.webm) · [All scene and mobile screenshots, calculations, and browser checks](evals/results/claude-aonami-comparison/README.md)

## Claude Code comparison — Earthlight

Both Three.js and Astro builds passed. Chrome rendered both globes, verified the sunlight controls and 390px layout, and confirmed reduced-motion startup with working Rotation and Clouds switches.

| Configuration | Reported total tokens | Reported time |
| --- | ---: | ---: |
| Plain Claude Code | 3,522,213 | 10m 16s |
| Claude Code with L.E.O. | 3,054,038 | 8m 09s |

The L.E.O. run reported **13.29% fewer tokens** and **2m 07s less wall time**. Both sessions carried earlier work and the logs cover different reporting turns, so the difference cannot be attributed to the skill on this run alone.

[![Animated Earthlight comparison, plain Claude Code on the left and Claude Code with L.E.O. on the right](evals/results/claude-earthlight-comparison/earthlight-preview.gif)](evals/results/claude-earthlight-comparison/earthlight-side-by-side.webm)

[Play or download the video](evals/results/claude-earthlight-comparison/earthlight-side-by-side.webm) · [Full comparison, screenshots, and usage logs](evals/results/claude-earthlight-comparison/README.md)
