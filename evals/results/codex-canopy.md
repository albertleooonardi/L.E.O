# Animated Astro landing-page benchmark

Plain Codex and Codex with L.E.O. Long Run built Canopy, a fictional workspace landing page, from the same Astro 7.5.3 and Tailwind CSS 4.3.5 starter. Both used `gpt-6.2-sol` at low reasoning effort.

| Metric | Plain Codex | L.E.O. Long Run |
| --- | ---: | ---: |
| External Astro build | Pass | Pass |
| Chrome checks | 9/9 | 9/9 |
| Animated elements in the initial desktop viewport | 2 | 2 |
| Animated elements with reduced motion | 0 | 0 |
| Input tokens | 169,051 | 175,478 |
| Cached input tokens | 155,929 | 162,056 |
| Uncached input tokens | 13,122 | 13,422 |
| Output tokens | 6,013 | 5,433 |
| Total tokens | 175,064 | 180,911 |
| Agent elapsed time | 138.44 s | 126.52 s |

L.E.O. used **3.34% more total tokens**, calculated as `(180,911 − 175,064) ÷ 175,064 × 100`. It finished **11.92 seconds sooner** in the concurrent runs. These timings are observational. The result is one pair at the same measured functional score.

## Visual comparison

| Plain Codex | L.E.O. Long Run |
| --- | --- |
| ![Plain Codex desktop landing page](canopy-sites/baseline-desktop.png) | ![L.E.O. desktop landing page](canopy-sites/leo-desktop.png) |
| [Mobile screenshot](canopy-sites/baseline-mobile.png) · [Astro source](canopy-sites/baseline/src/pages/index.astro) | [Mobile screenshot](canopy-sites/leo-mobile.png) · [Astro source](canopy-sites/leo/src/pages/index.astro) |

Plain Codex used a centered serif headline and placed a detailed three-column project board below it. L.E.O. paired the headline and product mockup in a split hero, putting the product beside the CTA on desktop. Both used the requested paper, pine, and lime palette and included three features, pricing, and a footer. Those are visual observations. The automated checks do not choose a design winner.

## What the grader covers

Chrome checked the primary heading and landmarks, feature and pricing sections, labeled navigation and valid anchor destinations, the hero pricing link, local-only assets, desktop and mobile overflow, a visible CSS animation, and reduced-motion behavior. Desktop and mobile screenshots use 1440px and 390px widths. The independent browser run happened after the agents finished. It did not score contrast ratios, keyboard focus behavior, actual anchor clicks, or aesthetic preference.

[Agent output and token counts](codex-canopy.jsonl) · [Browser results](codex-canopy-browser.jsonl) · [Brief](../landing_page.py) · [Browser grader](../grade_landing_page.mjs) · [Reproduce](../README.md)
