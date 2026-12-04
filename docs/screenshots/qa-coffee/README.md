# Coffee landing page: one prompt, four answers

Prompt: "Create a minimalist, clean and informative landing page about coffee as a single HTML file."
Captured 4 December 2026 at 1440×900 in light mode (QA rounds 7 and 8).

| File | What it shows |
|---|---|
| `leo-reviewed.jpg` | L.E.O. Reviewed mode, free team: ERNIE 5.5 Flash wrote it, Nemotron 3 Ultra reviewed it (42 s, $0) |
| `leo-auto.jpg` | L.E.O. Auto mode, gpt-5.6-sol alone (123 s) |
| `leo-auto-brew-timer.jpg` | L.E.O. Auto: the pour-over recipe with a 3-minute brew timer |
| `claude.jpg` | Claude.ai Free, Sonnet 5.5 (~44 s) |
| `claude-roast-slider.jpg` | Claude: the roast slider at Light |
| `claude-roast-dark.jpg` | Claude: the same slider moved to Dark |
| `chatgpt.jpg` | ChatGPT Free, signed in (~80 s), with its drawn cup |

Regenerate: serve `.leo-bench/qa/r8/pages` on port 9921, then
`node .leo-bench/readme/shots.mjs .leo-bench/readme/coffee-steps.mjs .leo-bench/readme/out-coffee` and convert to JPG.
