# Animated ASCII koi pond benchmark

Plain Codex and lean L.E.O. Long Run received the [same koi pond brief](../fixtures/koi-pond.md) in empty repositories. Both used `gpt-6.2-sol` at low reasoning effort and produced a standalone `index.html`.

[![Side-by-side koi ponds, Plain Codex on the left and Lean L.E.O. on the right](koi-ponds/koi-side-by-side.png)](koi-ponds/koi-side-by-side.webm)

[Play or download the 16-second WebM](koi-ponds/koi-side-by-side.webm). The silent edit shows both rendered canvases and drops keyboard food into both ponds at six seconds. The video is a short edit of the separate 60-second observation.

| Metric | Plain Codex | Lean L.E.O. |
| --- | ---: | ---: |
| Input tokens | 1,170,171 | 1,343,430 |
| Cached input | 1,139,004 | 1,301,793 |
| Uncached input | 31,167 | 41,637 |
| Output tokens | 13,411 | 15,048 |
| Total tokens | 1,183,582 | 1,358,478 |
| Agent elapsed time | 364.66 s | 402.22 s |
| Chrome canvas redraws per second in this recording setup | 60.03 | 60.02 |

L.E.O. used **14.78% more total tokens**, calculated as `(1,358,478 − 1,183,582) ÷ 1,183,582 × 100`. Total tokens include cached input and sum usage across the full run. They describe neither a single context window nor a billed cost. The two agents ran concurrently, so elapsed times are observational. There was one build per configuration.

## What the browser comparison found

| Check | Plain Codex | Lean L.E.O. |
| --- | --- | --- |
| Six desktop fish, each with a 12-point spine | Observed | Observed |
| Motion over 60 seconds | 31 distinct canvas samples, all six fish moved | 31 distinct canvas samples, all six fish moved |
| Sampled fish heads stayed inside the viewport | 186/186 positions | 186/186 positions |
| Keyboard and pointer feeding | Food added and the timed drop disappeared before expiry | Food added and the timed drop disappeared |
| Fast pointer sweep | Fright state increased | Fright state increased |
| Space and count controls | Pause, resume, increment, and decrement responded | Pause, resume, increment, and decrement responded |
| 390px narrow startup and live resize | Four fish at startup and 2× backing canvas after resize | Four fish at startup and 2× backing canvas after resize |
| Reduced motion | Started still and played on Space | Started still and played on Space |
| Console errors and external requests | 0 and 0 | 0 and 0 |

Plain Codex drew a more continuous rounded stone border and denser water texture. L.E.O. drew a sparser water field and longer, higher-contrast tail strokes. At this viewport some poses in both outputs read as separated character clusters, so the captures don't establish a clear winner for fish silhouettes. The one-minute run sampled positions and bending every two seconds. It did not rule out brief flicker, test every outline against the shoreline continuously, or measure performance on a physical phone or a 120 Hz display.

| Output | Plain Codex | Lean L.E.O. |
| --- | --- | --- |
| Standalone app | [index.html](koi-ponds/baseline/index.html) | [index.html](koi-ponds/leo/index.html) |
| Desktop, start and late | [Start](koi-ponds/baseline-desktop-start.png) · [Late](koi-ponds/baseline-desktop-late.png) | [Start](koi-ponds/leo-desktop-start.png) · [Late](koi-ponds/leo-desktop-late.png) |
| Narrow view | [Screenshot](koi-ponds/baseline-narrow.png) | [Screenshot](koi-ponds/leo-narrow.png) |

Open either HTML file directly in a browser. Edit its commented settings block near the top of the script for fish count, speed, character size, and palette. Use Space to pause, F to drop food, and + or − to change the koi count.

[Agent output and token records](codex-koi-pond.jsonl) · [Independent browser observations](codex-koi-pond-browser.jsonl) · [Reproduction steps](../README.md)
