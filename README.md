![L.E.O.](docs/assets/banner.svg)

# L.E.O.

**Lean Engineering Output** is a skill for coding agents. It aims to get the best verified result out of the fewest tokens, and it works in Codex, Claude Code, and Gemini CLI.

L.E.O. began as a full application that orchestrated many AI agents and models. It is now a small set of Markdown instructions that your existing agent loads. There is no server, no account, and nothing else to install.

[Quick start](#quick-start) · [Modes](#modes) · [From orchestrator to skill](#from-orchestrator-to-skill) · [How it works](#how-the-skill-works) · [Benchmarks](#what-the-benchmarks-show) · [Product requirements](docs/leo-skill-prd.md)

> [!NOTE]
> Lower token use is the goal. L.E.O. used fewer reported tokens in 6 of the 15 recorded comparisons below. The runs do not establish consistent savings.

## Quick start

Open Claude Code in the project where you want to use L.E.O., then paste this:

```text
Set up the L.E.O. skill in this project from https://github.com/albertleooonardi/L.E.O
Clone the repo to a temporary folder, copy its skills/leo folder to .claude/skills/leo here,
and don't overwrite an existing copy without asking me. Then tell me how to start using it.
```

Claude does the setup and may ask you to approve the commands. When it finishes, start a new session and type `/leo`.

Using Codex or Gemini CLI? Paste the same prompt with `.agents/skills/leo` as the destination.

### Manual setup

Clone this repository, then copy the skill into your project:

```bash
git clone https://github.com/albertleooonardi/L.E.O.git
cd L.E.O

# Claude Code
mkdir -p /path/to/your-project/.claude/skills
cp -R skills/leo /path/to/your-project/.claude/skills/

# Codex or Gemini CLI
mkdir -p /path/to/your-project/.agents/skills
cp -R skills/leo /path/to/your-project/.agents/skills/
```

Start a new agent session in that project and ask for a mode in plain language:

```text
Use L.E.O. to fix this failing test in Quick mode.
```

You can also call it directly with `/leo` in Claude Code or `$leo` in Codex. See the [installation guide](skills/README.md) for more examples.

### Automatic Long Run in Claude Code

To try automatic routing, launch Claude Code from your target project with the path to your L.E.O. checkout:

```sh
cd /path/to/your-project
claude --plugin-dir /path/to/L.E.O
```

The plugin includes the skill, so this setup can be used on its own. At session start it gives Claude a short routing instruction. Tasks with several verifiable milestones, a risky migration or integration, or an expected handoff can trigger **Long Run** without a slash command. For a small, self-contained edit Claude is instructed to work directly. Use `/leo:leo` when you want to invoke the plugin skill explicitly. [Plugin setup and verification](skills/README.md#automatic-long-run-routing-in-claude-code)

In two Claude Code smoke tests, a three-milestone migration handoff automatically invoked `leo:leo` in Long Run mode, and a spelling correction completed without invoking a skill. Claude still decides whether a request qualifies.

## Modes

| Mode | Use it to | Example request |
| --- | --- | --- |
| **Quick** | Make a small, clear change and run one focused check | "Use L.E.O. Quick to fix this failing test." |
| **Long Run** | Work through a larger task, one acceptance criterion at a time | "Use L.E.O. Long Run to implement this PRD." |
| **Multitask** | Split independent work, then check that the pieces work together | "Use L.E.O. Multitask for the API and the settings page." |
| **Review** | Check a change against what was asked | "Use L.E.O. Review on this diff." |
| **Review Plan** | Find gaps in a spec before building it | "Use L.E.O. Review Plan on docs/feature.md." |
| **Compact** | Save progress to a short checkpoint file | "Use L.E.O. Compact and give me the checkpoint path." |
| **Resume** | Continue from a checkpoint in a fresh session | "Use L.E.O. Resume from .leo/checkpoints/feature.md." |
| **Status** | See what is verified, what is open, and what comes next | "Use L.E.O. Status." |

## From orchestrator to skill

Running the original app meant keeping a separate stack on my machine. In my own use, that setup consumed enough memory to get in the way. I moved L.E.O. into the coding agents I already use and kept the workflow small enough to load on demand. The change removes L.E.O.'s separate runtime from the workflow. Its effect on memory and tokens depends on the host and task.

**Before: an application that ran the agents.** From October to December 2026, L.E.O. was a self-hosted program that sat between you and your models. It included:

- **A chat app** that read each request, chose a Quick, Reviewed, or Deep pipeline, and ranked your connected models by fit and cost. If one model failed, the next took over.
- **L.E.O.C.O.D.E**, a terminal coding agent that planned a task and passed pieces down a tree of agents, with parent agents reviewing the work.
- **Supporting services** for web search, a sandboxed browser, connectors, budgets, and usage tracking.

**Now: a skill inside the agent you already use.** Codex, Claude Code, and Gemini CLI already read files, edit code, and run commands. L.E.O. leaves that to them and focuses on how the work is done: how much to read, what to check, when to delegate, and when to stop.

| | Before: orchestrator app | Now: skill |
| --- | --- | --- |
| **What it is** | Web app, backend, and terminal agent | Three Markdown files in [`skills/leo/`](skills/leo/) |
| **Main job** | Route work across models and agents | Guide one agent to a verified result with less waste |
| **Runs in** | Its own server and command line | Codex, Claude Code, or Gemini CLI |
| **Models** | Connected and ranked by L.E.O. | Whatever your agent uses |
| **Delegation** | A built-in tree of agents | Optional, when the agent allows it and it saves work |
| **Setup** | Installer and background services | Copy one folder |

The name changed with it. L.E.O. stood for "LLM Efficiency Orchestrator" as an application, and now stands for **Lean Engineering Output**: fewer tokens spent, and a verified result at the end.

The application is no longer part of the current version. Its code and documentation remain in the Git history, and you can [browse the last application version](https://github.com/albertleooonardi/L.E.O/tree/5975c84). Benchmarks published for the application measured a different program and say nothing about the skill.

## How it aims to save tokens

Agents often spend tokens on reading files they don't need, repeating checks that already passed, and carrying long output through the session. L.E.O. targets each of these:

- **Read less.** Inspect only the code relevant to the next open criterion.
- **Check what matters.** Run the smallest check that proves the result, and spend extra effort on the riskiest behavior.
- **Keep evidence short.** Record the command and its result. Open detailed output only to diagnose a failure or confirm coverage.
- **Avoid repeat work.** After a pause, recheck only what changed.
- **Delegate selectively.** Use another agent only when a small, well-defined handoff helps.
- **Stop when done.** Finish once the target is verified.

Output quality comes from matching the check to the work. A landing page gets a look at the rendered layout and its interactions. A stateful backend gets checks on stored data, retries, and concurrent operations.

The skill's own instructions also cost tokens, so a task that your agent already handles efficiently can end up costing more with L.E.O.

## How the skill works

```mermaid
flowchart TD
    A["User brief and acceptance criteria"] --> Z{"Does the host select L.E.O.?"}
    Z -->|Explicit or automatic invocation| B["Host loads the L.E.O. skill"]
    Z -->|No invocation| N["Host handles the request directly"]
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

Each row compares the same brief with and without L.E.O. A negative number means L.E.O. used fewer tokens.

| Agent | Task | L.E.O. mode | Token difference |
| --- | --- | --- | ---: |
| Codex | [Parser fix](#codex-benchmark) | Quick | **−14.36%** |
| Codex | [Feature suite](#full-feature-benchmark) | Quick | +8.06% |
| Codex | [Feature suite](#full-feature-benchmark) | Multitask | +28.25% |
| Codex | [Koi pond](evals/results/codex-koi-pond.md) | Long Run | +14.78% |
| Codex | [Reading-list app](#full-app-comparison) | Long Run | +61.88% |
| Codex | [Astro landing page](#animated-astro-landing-page) | Long Run | +3.34% |
| Codex | [Reservation API](#concurrent-inventory-reservation-api) | Long Run | +10.14% |
| Codex | [Reservation API, lean retest](#lean-leo-retest-with-rollback) | Long Run | +7.16% |
| Claude Code | [Koi pond](#claude-code-comparison--animated-ascii-koi-pond) | Long Run | +2.98% |
| Claude Code | [Last Train to Aonami](#claude-code-comparison--last-train-to-aonami) | Long Run | **−48.16%** |
| Claude Code | [Earthlight](#claude-code-comparison--earthlight) | Long Run | **−13.29%** |
| Claude Code | [Interrupted bookings migration](#claude-code-comparison--interrupted-bookings-migration) | Long Run + Resume | **−11.90%** |
| Claude Code | [Offline inventory reservations](#claude-code-comparison--offline-inventory-reservations) | Three phases | **−24.00%** |
| Claude Code | [Coffee Shop Manager](#claude-code-comparison--coffee-shop-manager) | Long Run + Resume | **−30.05%** |
| Claude Code | [Agent Studio](#claude-code-comparison--agent-studio) | Long Run | +8.23% |

Plain Codex used fewer tokens in seven of eight comparisons, and the larger tasks tied on their scored functional checks. L.E.O. used fewer reported tokens in five of seven Claude Code comparisons. The Coffee Shop figure narrows to −13.66% once separately logged closing calls are included. Session history, loaded skills, or reporting boundaries differed in those manual runs. Each row is a single pair, and the results do not establish repeatable savings or better creative output.

To test this yourself, run the [manual Claude Code comparison](evals/claude-code-manual.md) with the same model and brief in a fresh plain session and a fresh L.E.O. session.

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

## Claude Code comparison — Interrupted bookings migration

Both implementations passed the same post-migration CLI checks after booking 104 was added between phases. They preserved all four IDs, normalized the legacy `void` status to `cancelled`, produced the expected totals, and left the database unchanged when migration was rerun. Both project suites also passed their rollback tests.

| Output criterion | Plain Claude Code | L.E.O. |
| --- | ---: | ---: |
| Migrates the amended legacy fixture | 1 | 1 |
| Lists all four booking IDs on the new schema, including room C3 | 1 | 1 |
| Normalizes booking 104 from `void` to `cancelled` | 1 | 1 |
| Reports the expected counts and amounts by status | 1 | 1 |
| Leaves the database unchanged after rerunning migration | 1 | 1 |
| Passes forced write-failure rollback and retry tests | 1 | 1 |
| Documents initialization, migration, listing, and summary | 1 | 1 |
| **Total** | **7/7** | **7/7** |

The first five criteria were checked through both CLIs on fresh databases. Rollback and retry were checked through each project's test suite. Documentation was inspected. This score covers the observed deliverable and gives no additional points for extra tests or checkpoint files.

![Side-by-side output from both bookings CLIs showing matching booking lists and totals, with plain Claude Code on the left and L.E.O. on the right](evals/results/claude-bookings-comparison/side-by-side.png)

| Configuration | Phase 1 tokens | Phase 2 tokens | Combined tokens | Combined wall time |
| --- | ---: | ---: | ---: | ---: |
| Plain Claude Code, original session resumed | 521,897 | 412,022 | 933,919 | 2m 42s |
| Claude Code with L.E.O., new session from checkpoint | 413,234 | 409,512 | 822,746 | 2m 54s |

L.E.O. reported **11.90% fewer combined tokens** and took **12 seconds longer**. The Phase 2 figures were **0.61% apart** in L.E.O.'s favor, which is smaller than the uncertainty from different reporting boundaries. The table includes both Phase 1 closing responses once they became available. The Phase 2 logs omit closing responses, and the L.E.O. log also omits its usage-report turn. Plain Claude loaded Superpowers during Phase 1. This was one manual pair.

The L.E.O. checkpoint identified the changed fixture and reopened its previous verification. The resumed run reran the earlier checks, so the combined reduction reflects mainly Phase 1. It does not establish that checkpoint-based resume saves tokens.

[Plain usage log](no-leo-skill/bookings-cli/TOKEN_USAGE.md) · [L.E.O. usage log](use-leo-skill/bookings-migration/TOKEN_USAGE.md) · [L.E.O. checkpoint](use-leo-skill/bookings-migration/.leo/checkpoints/bookings-migration.md)

## Claude Code comparison — Offline inventory reservations

Both apps passed their server suites and two Chrome scenarios on fresh databases. The shared scenario gave two offline clients separate requests for two units with only three in stock.

| Output criterion | Plain Claude Code | L.E.O. |
| --- | ---: | ---: |
| Pending request survives offline reload | 1 | 1 |
| Both requests sync after reconnect | 1 | 1 |
| Exactly one reservation succeeds and one unit remains | 1 | 1 |
| The other client sees a rejection for insufficient stock | 1 | 1 |
| Replaying the accepted request leaves stock unchanged | 1 | 1 |
| Restart preserves stock and the saved result | 1 | 1 |
| **Total** | **6/6** | **6/6** |

| Reported usage | Plain Claude Code | Claude Code with L.E.O. |
| --- | ---: | ---: |
| Phase 1 tokens | 858,137 | 688,066 |
| Phase 2 tokens | 1,418,585 | 1,116,102 |
| Phase 3 tokens | 623,262 | 399,855 |
| **Combined tokens** | **2,899,984** | **2,204,023** |
| Combined elapsed time | 10m 08s | 9m 59s |

L.E.O. reported **24.0% fewer tokens** at the same measured score, calculated as `(2,899,984 − 2,204,023) ÷ 2,899,984 × 100`. The logs exclude parts of the final reporting turn, and plain Claude loaded additional skills. Both arms kept their own sessions across all three phases. The L.E.O. arm explicitly used `/leo` in each phase, so this pair measures neither automatic activation nor a fresh-session checkpoint handoff.

[Plain browser evidence](no-leo-skill/inventory-reservation/evidence/2-accepted-and-rejected.png) · [L.E.O. browser evidence](use-leo-skill/inventory-reservations/screenshots/two-clients-synced.png) · [Plain usage log](no-leo-skill/inventory-reservation/TOKEN_USAGE.md) · [L.E.O. usage log](use-leo-skill/inventory-reservations/TOKEN_USAGE.md)

## Claude Code comparison — Coffee Shop Manager

[LinkedIn carousel PDF](output/pdf/leo-linkedin-carousel.pdf) shows this benchmark alongside the L.E.O. workflow and app-to-skill transition.

![Animated coffee shop walkthrough with plain Claude on the left and L.E.O. on the right](evals/results/claude-coffee-comparison/coffee-shop-side-by-side.gif)

The looping walkthrough uses browser captures from both apps and shows order entry, payment, readiness, stock, and reporting.

Both production builds passed. I reran both projects' API and Chrome suites against disposable databases. The suites have different granularity, so the output score uses the same [eight PRD criteria](PRD.md#shared-acceptance-scorecard) for each app.

| Shared criterion | Plain Claude Code | L.E.O. |
| --- | --- | --- |
| Guest QR order and private tracking | Pass | Pass |
| Member registration, pickup, and private history | Pass | Pass |
| Cashier and barista permission boundaries | Pass | Pass |
| Payment, repeat-payment protection, and closing | Pass | Pass |
| Paid queue, drink completion, and customer progress | Pass | Pass |
| Manager sales and correct staff credit | Pass | Pass |
| Exact latte deduction once, including retries and restart | Pass | Pass |
| Shortage leaves the drink open and inventory unchanged | Pass | Pass |
| **Score** | **8/8** | **8/8** |

The suites also exercised walk-in ordering, stock deliveries and waste, low-stock reporting, and mobile layouts. Verification covers the PRD and the supplied automated suites.

| Reported usage | Plain Claude Code | L.E.O. |
| --- | ---: | ---: |
| Combined tokens | 2,937,513 | 2,054,932 |
| Wall time | 16m 31s | 12m 24s |

The raw logs show **30.05% fewer reported tokens** with L.E.O. Including its separately logged 481,427 Phase 2 closing tokens narrows the difference to **13.66% fewer**, before any uncounted Phase 3 calls. The reporting windows differ and the runs overlapped on one machine, so the pair does not establish a repeatable cost or speed difference.

[Plain test output](evals/results/claude-coffee-comparison/plain-tests.txt) · [L.E.O. test output](evals/results/claude-coffee-comparison/leo-tests.txt) · [Plain token log](no-leo-skill/coffee-shop-manager/TOKEN_USAGE.md) · [L.E.O. token log](use-leo-skill/coffee-shop-manager/TOKEN_USAGE.md)

## Claude Code comparison — Agent Studio

![Animated Agent Studio comparison with plain Claude Code on the left and L.E.O. on the right](evals/results/claude-agent-studio-comparison/agent-studio-side-by-side.gif)

Both apps run the same steps: an easy task, a medium task, a hard task, then turning the 3D room.

One agent built each version of this 3D studio, with no workers. The room, controls, and 2D fallback depended on the same unsettled example data, so splitting the work would have added coordination. The workers shown on screen are simulated examples inside the app.

```mermaid
flowchart LR
    A["Inspect brief and workspace"] --> B["One agent builds shared data, 3D room, and 2D graph"]
    B --> C["Browser checks and visual review"]
    C --> D["Fix camera loop, mobile overlap, and fallback layout"]
    D --> E["67/67 browser checks passed"]
```

| Recorded run | Workers | Total tokens | Wall time | Saved browser suite |
| --- | ---: | ---: | ---: | ---: |
| Plain Claude Code | 0 | 1,790,546 | 9m 12s | 27/27 |
| Claude Code with L.E.O. | 0 | 1,937,940 | 12m 37s | 67/67 |

L.E.O. reported **8.23% more tokens** and took **3m 25s longer** in this pair. Both browser suites covered the four examples, desktop and mobile layouts, camera controls, reduced motion, and WebGL fallback. Their check counts differ in granularity and do not establish a difference in output quality.

### Why L.E.O. used more tokens here

| Category | Plain Claude Code | Claude Code with L.E.O. | Difference | Share of gap |
| --- | ---: | ---: | ---: | ---: |
| Cache reads | 1,602,605 | 1,735,193 | +132,588 | 90% |
| Cache writes | 135,561 | 144,622 | +9,061 | 6% |
| Output | 52,350 | 58,089 | +5,739 | 4% |
| Uncached input | 30 | 36 | +6 | <1% |
| **Total** | **1,790,546** | **1,937,940** | **+147,394** | |
| Model calls | 14 | 15 | +1 | |

About 90% of the gap is context that was read again. Every model call re-reads the conversation so far, about 115,000 tokens per call here, and L.E.O. made one more call. Average tokens per call were within about 1% of each other. The plain log includes the call that wrote its usage report and the L.E.O. log does not, so the real gap may be larger.

[Plain decision log](no-leo-skill/agent-studio/ASO_DECISION.md) · [Plain token log](no-leo-skill/agent-studio/TOKEN_USAGE.md) · [Plain browser evidence](no-leo-skill/agent-studio/evidence/results.json)

The real builds each used one lead and zero workers. A second plain attempt has no usage record or saved browser results and is excluded.

L.E.O.'s browser suite recorded **67 checks** versus **27** in the plain run. For each example and viewport, L.E.O. separately asserted scoring, graph edges and verifier, desk lights and labels, and horizontal overflow. The plain suite grouped scoring, worker count, graph, and overflow into a single assertion per example and viewport. L.E.O. also recorded individual camera tests for drag, zoom, reset, keyboard controls, and scroll behavior. The more detailed verification is a plausible contributor to its higher reported token use. The aggregate logs cannot show how much the checks cost or establish that the extra assertions explain the full difference.

[Build analysis](evals/results/agent-studio-aso.md) · [Decision log](use-leo-skill/agent-studio/ASO_DECISION.md) · [Token log](use-leo-skill/agent-studio/TOKEN_USAGE.md) · [Browser evidence](use-leo-skill/agent-studio/evidence/results.json) · [Carousel PDF](output/pdf/leo-linkedin-carousel.pdf)

## Next update — Agent Swarm Optimization (ASO)

ASO is in testing and planned for the next L.E.O. update. It decides how many agents a task needs. One lead scores the task, hands off a separate piece of work only when that is worth the coordination, and then integrates and verifies the result. If nothing is worth handing off, the lead works alone.

No Claude Code build on this page used a worker. The Agent Studio run tried the scoring step, which chose to work solo, so it does not test a swarm. Whether adding workers saves tokens or improves the output is still unmeasured.
