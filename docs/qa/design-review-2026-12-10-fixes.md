# Design review 2026-12-10: what was fixed, with evidence

This report covers [design-review-2026-12-10.md](design-review-2026-12-10.md). It lists each finding, its status and the
evidence. Screenshots are in [design-review-2026-12-10-evidence/](design-review-2026-12-10-evidence/): `web/` comes from the
Playwright run and `terminal/` from the README pipeline, which drives the real `leocode` against scripted models.

## Test runs (2026-12-10, after the last change)

| Check | Command | Result |
|---|---|---|
| Backend + leo-cli (one pytest run) | `uv run pytest -q` | 772 passed, 46 skipped (Docker-only) |
| leo-cli alone | `cd leo-cli && uv run pytest -q` | 239 passed, 3 syrupy snapshots passed |
| Browser: findings + axe | `PW_CHANNEL=chrome npx playwright test` | 14 passed (axe: 0 violations in dark, light and phone) |
| Types | `npx astro check` | 0 errors, 0 warnings |
| Build | `npm run build` | 6 pages built |
| Tokens up to date | `python design/build_tokens.py --check` | exit 0 |

CI (`.github/workflows/ci.yml`) now runs `astro check` and the Playwright + axe suite in the frontend job. The screenshots
are uploaded as an artifact. The pytest job already covers `leo-cli/tests` and its snapshots.

## Web (Part 1)

| # | Finding | Status | Evidence |
|---|---|---|---|
| W1 | Light text contrast | Fixed. Light `--subtle` #6f6f6f and `--error` #b23b3b. Every status colour is 4.5:1 or better on its background | `tests/test_design_tokens.py` (contrast for every token on every background); Playwright W1/W2; axe light |
| W2 | Borders too faint | Fixed. New `--border-strong` (3:1) on the composer, inputs, selects and search fields | Playwright W1/W2 reads the composer border `rgb(143,143,143)` |
| W3 | Too much tiny text | Fixed. One scale (11/12/13/15/17/20/clamp). The smallest size is 11 px, there are no rem/px one-offs, and only the 16 px phone textarea stays raw | `test_design_tokens.py` rejects raw px (except 16) and rem font sizes |
| W4 | Streaming in a live region | Fixed. `#messages` is no longer live, the pending answer has `aria-busy`, and one `role=status` line announces "answer ready" | axe; `index.astro` `#answer-status` |
| W5 | Closed sidebar's shadow on phones | Fixed. The shadow shows only while the sidebar is open | Playwright phone test (`box-shadow: none` when closed); `web/phone-dark.png`, `web/phone-sidebar-open.png` |
| W6 | "1 calls" | Fixed. One `Intl.PluralRules` `plural()` across the web | Playwright W6; `web/chat-*.png` shows "1 call" |
| W7 | Navigation in two places | Fixed. The sidebar footer is gone; Usage, Settings, the theme and Sign out are in one account menu | Playwright W7/W8/W11; `web/account-menu.png` |
| W8 | Sign out one tap away | Fixed. Sign out is the last item, in red, inside the menu | same test (`#header-logout` hidden in the top bar) |
| W9 | Touch targets | Fixed. Controls are at least 40 px under `pointer: coarse` | Playwright phone test |
| W10 | Shortcuts | Fixed. ⌘/Ctrl+K opens a search and command palette (an ARIA combobox), ⌘⇧O starts a new chat, and the chips are hidden on touch | Playwright W10; `web/command-palette.png` |
| W11 | No System theme | Fixed. System, Light and Dark; System follows the OS live and sets the right `theme-color` | Playwright axe tests check `data-theme` follows `prefers-color-scheme` |
| W12 | Run status jargon | Fixed. "1 call · ~1.9K tokens · $0 · 2 calls may be billed ⓘ"; the details are in the tooltip | Playwright W14/W12; `web/chat-viewport.png` |
| W13 | Settings | Fixed. Limit presets (Frugal, Balanced, Generous, Custom) are shown in words; raw fields sit under Custom; an "Unsaved" badge and a guard on leaving; the router's empty state gives Retry and Use a key | Playwright W10/W13 and W13 router tests; `web/limits-presets.png`, `web/router-help.png` |
| W14 | No syntax highlighting | Fixed. Shiki (lazy, per language), built from text-only spans (no innerHTML). Colours are lifted to 4.5:1 on both backgrounds, and code is set in Plex Mono | Playwright W14 (spans have no child elements); `web/code-highlight-dark.png`, `web/chat-light.png` |
| W15 | Status by colour only | Fixed. The ✔ ● ○ ✗ ■ glyphs come from the shared tokens | `global.css` status `::before` rules; `web/chat-*.png` "✔ Finished" |
| W16 | Series colours reused for status | Fixed. Chart series use `--s0`…`--s5` (no green, amber or red); status uses `--ok`, `--warn` and `--error` | `design/tokens.json` `series.meaning`; `global.css` `[data-series]` |
| W17 | 401 noise on the landing page | Fixed. New public `GET /api/auth/status` always answers 200 `{signed_in, username}` | `tests/test_auth.py::test_the_sign_in_status_is_200_either_way`; Playwright W17 (no console errors) |
| W18 | "L.E.O" vs "L.E.O." | Fixed. "L.E.O." everywhere; the placeholder reads "Message L.E.O." | `web/chat-*.png` |
| W19 | Usage has no time dimension | Already there from the Part 5 work: Today / 7 d / 30 d ranges with a daily chart | `frontend/tests/allowances.spec.ts` (passes in this run) |
| Code health | Hard-coded colours | Fixed. Tokens replace the duplicated variables and hex values (the old hex values are checked to be gone) | `test_design_tokens.py` |
| Code health | `chat.ts` split, `global.css` `@layer` | **Not done** (see below) | |

Also found and fixed during this pass:
- The palette input drew a second box inside the search field. A higher-specificity rule won; the test now checks that the input has `border-top-width: 0`.
- The run's cost line looked hidden under the composer in full-page shots. That was sticky positioning, not a bug. A new test scrolls to the end and checks that the line sits above the composer (`web/chat-viewport.png`).

## Terminal (Part 2)

| # | Finding | Status | Evidence |
|---|---|---|---|
| T1 | Wrapped lines lose their indent | Fixed. `Renderer.hang()` uses a two-column `Table.grid` for tool lines, results, sub-agent, steer and todo lines | `leo-cli/tests/test_design_review.py`; `terminal/cli-approval.png`, `terminal/cli-live-tree.png` (task text wraps under the task, not at column 0) |
| T2 | Delegated task printed twice | Fixed. The tool line is `delegate → backend`; the task appears once, on the sub-agent line | same test; `terminal/cli-approval.png` |
| T3 | Approval choices look alike | Fixed. "always" is in `warn`, scope words are dimmed, and the hint `1–4 choose · ↑↓ move · enter select · esc no` appears once | same test + snapshot; `terminal/cli-approval.png` |
| T4 | Task cut first in the tree | Fixed. Tasks get two lines; model and numbers share the third (`model · 400 · 1 call`); labels are `root` or the skill in lower case | snapshot of the graph (Unicode and ASCII); `terminal/cli-real-tree.png` |
| T5 | "1 calls" in the tree | Fixed. Shared `plural()` | `test_design_review.py` |
| T6 | Old README screenshots | Fixed. The pipeline was run again (tmux + real `leocode` + scripted models), and the five `docs/screenshots/cli-*.png` files were replaced | `terminal/*.png`; the pipeline steps now click `#open-settings` |
| T7 | Plain welcome | Fixed. A "↻ Continue: <title> · /resume N" line shows when there is an earlier session; the layout fits 40 columns | `test_design_review.py` + welcome snapshot. (`terminal/cli-welcome.png` has no such line because the demo home is new.) |
| T8 | One style span per cell | Fixed. Same-style runs are merged before they are appended | `test_design_review.py` (span count) |
| T8 | Split `ui.py` into modules | Done. `ui.py` (1,752 → 899 lines) keeps the App and re-exports the moved names. New modules: `render.py` (491 lines), `approval.py` (177), `pickers.py` (171) and `toolbar.py` (95). Only code was moved | leo-cli 239 passed with the same 3 snapshots; ruff F clean; a sorted line diff against the old file differs only by the 4 new docstrings |

## Part 5: monitoring (M1–M7)

Built before this pass. Its tests were re-run on 2026-12-10: 21 passed, 2 snapshots passed.

| # | What | Evidence |
|---|---|---|
| M1, M4 | Rate-limit headers are read; `GET /api/allowances`; allowance meters in Settings and on the usage page | `tests/test_allowances.py::test_header_families`, `test_header_garbage_and_gemini_quota`, `test_freshest_trusted_and_counted_fallback`; `frontend/tests/allowances.spec.ts` (meter) |
| M2 | A `quota` run event when a model is skipped or blocked | `test_limit_fallback_emits_quota_and_budget_and_updates_account`; leo-cli `test_tree.py` quota tests |
| M3 | leocode relay calls are counted in the server ledger | `test_relay_records_response_headers_for_signed_in_device`, `test_modern_cli_usage_retry_is_idempotent` |
| M5, M6 | leocode status-bar chip; live run budget in both apps | leo-cli `test_allowance_console_and_status_bar` (snapshot); Playwright `run renders the live budget event` |
| M7 | Daily rollups and the Today / 7 d / 30 d chart | `test_daily_upgrade_backfills_existing_web_and_cli_rows`; Playwright usage history test |

## Part 3: one design system

`design/tokens.json` is the single source. `design/build_tokens.py` writes `frontend/src/styles/tokens.css` and
`leo-cli/leo_cli/palette.py`, and `theme.py` reads its status colours from there. Tests check that the generated files are up
to date and that the web and terminal status colours are the same values.

## Not done, and why

- **Splitting `chat.ts` (1,871 lines) into modules, and putting `global.css` into `@layer`s.** (`ui.py` is split; see T8.) These
  are "Later" items in Part 6 and change no behaviour. Done in the same change as the fixes above, they would bury the visible
  fixes in a very large move-only diff and make review harder. They are better as a separate change that moves code only,
  with this suite as the safety net.
- **Zag for the command palette and uPlot for charts.** The palette is a small hand-written ARIA combobox (axe passes, and
  keyboard use is tested), and the usage chart already existed, so neither dependency was needed.

Nothing is committed yet.
