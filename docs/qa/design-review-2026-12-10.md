# Design QA and review: L.E.O (web) and L.E.O.C.O.D.E (terminal)

Date: 2026-12-10 · Branch: `personal-install-extras` · Reviewer role: senior frontend developer and UI/UX

## How this review was done

- **L.E.O web.** I read `frontend/src` (Astro 7, vanilla TypeScript, one global stylesheet) and ran the built app on an isolated
  local instance (`leo-design-qa` in `.claude/launch.json`, data in `.leo-bench/design-qa`, a throwaway account). I checked it at
  1440×900 and 375×812, in dark and light themes. I measured contrast, font sizes and tap targets in the browser. That instance
  has no models, so for chats with content I used the real-app screenshots in `docs/screenshots/` (taken 2026-11-07).
- **L.E.O.C.O.D.E.** I read `leo-cli/leo_cli` (Rich and prompt_toolkit) and the terminal screenshots. Then I rendered the
  **current** agent-tree graph with the real `treeview.graph` code, because it was redesigned after those screenshots were taken.
- Severity: **P1** fix before the next public release · **P2** fix soon · **P3** polish.

## Summary

Both products already look calm, well thought out and consistent with each other. L.E.O. is a quiet, neutral chat with good
empty states and honest cost reporting. L.E.O.C.O.D.E. has five themes, including high contrast, 16-colour and no-colour,
which is better accessibility than most terminal agents offer. Neither needs a redesign.

The weak spots are underneath the surface:

0. **The biggest product gap: users cannot see how many tokens or requests they have left, per model, in either app.**
   The backend learns this (rate limits, 429s, the Codex quota, request counts), but the web app shows none of it, and
   leocode shows it only for two providers, inside `/models`. Usage is also split: leocode counts only its own device. See
   **Part 5**.
1. **Accessibility gaps in the web app:** the light theme's secondary text and danger colour fail WCAG AA, input borders are
   nearly invisible, and there is a lot of 9–10 px text.
2. **No design system:** 23 different font sizes, colours hard-coded outside the tokens (three different reds for "danger"), and
   CSS that was added in layers that override each other.
3. **Two palettes that drift apart:** web and terminal use different hex values for the same meanings (ok, warn, error, accent).
4. **Missing basics that users expect:** syntax highlighting in web code blocks, a "System" theme, and a command palette.

| Area | Web (L.E.O) | Terminal (L.E.O.C.O.D.E) |
|---|---|---|
| Visual quality | 8/10 | 8/10 |
| Information hierarchy | 7/10 | 7/10 |
| Accessibility | 5/10 | 8/10 |
| Consistency / design system | 5/10 | 7/10 |
| Mobile / narrow widths | 6/10 | 7/10 |
| Code maintainability (UI) | 5/10 | 6/10 |
| Tokens left and per-model usage monitoring | 3/10 (used only, nothing left) | 5/10 (2 providers, hidden in `/models`, device-only) |

---

## Part 1: L.E.O web app

### What works well (keep it)

- **Landing page** (`welcome.astro`): the hero says what the product does in one line, and the live routing demo shows it with
  real data. This is the strongest screen in the product.
- **Empty states**: "What's on your mind?" plus "Connect your first model" is the right first step. The sidebar's "No chats yet"
  is friendly.
- **Honest numbers**: the usage page, context meter and per-chat panel show tokens, cost and failed calls without hiding
  anything. The level meter (comfortable / moderate / high / limit) is a nice idea.
- **Safe rendering**: `markdown.ts` builds DOM nodes with `textContent` only, so model output can never become HTML. Keep this
  property whatever you change.
- **Thoughtful details**: a skip link, `prefers-reduced-motion` support, the ambient glow is limited to fine pointers and runs
  in `requestAnimationFrame`, native `<dialog>`, ARIA tabs in Settings, and the 16 px textarea on phones (no iOS zoom).

### Findings

#### P1: Accessibility

**W1. The light theme fails text contrast (WCAG 1.4.3).** Measured:

| Token | On | Ratio | Needs |
|---|---|---|---|
| `--subtle` `#929292` | white | **3.11:1** | 4.5:1 |
| `--subtle` `#929292` | sidebar `#fafafa` | **2.98:1** | 4.5:1 |
| `.danger` `#c56868` | white | **3.78:1** | 4.5:1 |
| `--muted` `#737373` | white | 4.74:1 | ok |
| `--subtle` `#858585` (dark) | `#151515` | 4.95:1 | ok |

`--subtle` is used for timestamps, hints, the composer footer, history group labels and placeholders, so this affects most
of the secondary text in light mode. Fix: light `--subtle` → `#6f6f6f` (about 5:1) and light danger → `#b23b3b` (about 5.6:1).

**W2. Field and card borders are nearly invisible (WCAG 1.4.11, non-text contrast 3:1).** `--border` is 1.38:1 in dark and 1.21:1
in light. That is fine for decorative dividers. But the composer, Settings inputs, selects and the Limits fields use the border
as their only outline. Add a `--border-strong` token (at least 3:1) for interactive controls, and keep `--border` for dividers.

**W3. Too much tiny text.** The stylesheet has 23 different font sizes. There are 45 declarations at 10 px or less (9 px in
`.level-scale`, `.panel-summary span`, `.demo-label`), and Settings hints, provider details and the run panel are 10–11 px. At
the 13 px body size this is hard to read, especially on Windows with ClearType. See the type scale in Part 3.

**W4. Streaming text inside a live region.** `#messages` has `aria-live="polite"` (`index.astro:78`), and answers stream into it.
Screen readers may read partial fragments again and again. Set `aria-busy="true"` on the streaming message, and announce one
short "Answer ready" through a separate `role="status"` node when the run finishes. (Check this with VoiceOver; I verified it
from the code only.)

#### P1: Bugs you can see

**W5. Mobile: the closed sidebar's shadow shows on the left edge.** At 800 px and below, `.sidebar` gets
`box-shadow: 0 0 40px #00000030` while it sits off-screen with `translateX(-100%)` (`global.css:200–205`). The 40 px blur
leaks into the viewport as a grey strip down the left side of every mobile screen. Fix: give the shadow only to
`.sidebar-open .sidebar`, or translate by `calc(-100% - 48px)`.

**W6. "1 calls".** Call counts are never put in the singular: `usage-ui.ts:85` (tokens by role), `:94` and `:96` (call outcomes),
`usage.ts:79` (conversation cards). The usage page screenshot shows "1.9K tokens, 1 calls". Add one helper based on
`Intl.PluralRules` and use it everywhere. Today each place has its own `=== 1 ? '' : 's'`.

#### P2: Information architecture and interaction

**W7. Navigation is duplicated.** New chat, Usage, Settings and Sign out are each in **both** the top bar and the sidebar.
"12 models connected" is in both the composer footer and the sidebar footer. Recommendation: the top bar keeps the sidebar
toggle, the brand and conversation title, New chat, and **one avatar menu** (Usage, Settings, theme, Sign out). The sidebar
keeps chats and search. This also removes **W8**.

**W8. Sign out is one tap away on mobile.** `#header-logout` is a 28×28 px icon right next to Settings in the top bar. Users
can sign out by accident, and there is no confirmation. Put it in the avatar menu.

**W9. Touch targets.** The composer's mode select, Search, Connectors, "Connect your first model" and the brand link are
30–31 px tall. That passes WCAG 2.2 AA (24 px), but on phones it is too small. Use `@media (pointer: coarse)` to make them
at least 40 px.

**W10. Shortcuts that break conventions and do not fit the device.** ⌘K opens **New chat**, but in most apps ⌘K means
"search / command palette". ⌘/ for search is unusual. The `⌘K` and `⌘/` chips also show on touch phones (seen at 375 px).
Recommendation: ⌘K opens a command palette (chats, actions, settings sections, models), ⌘⇧O makes a new chat, and the
chips are hidden under `(hover: none)`.

**W11. No "System" theme.** The theme is forced to dark unless the user picks light (`index.astro:18`), and
`<meta name="theme-color">` is fixed at `#151515` on every page. Add **System** (the default), Light and Dark, follow
`prefers-color-scheme`, and use two `theme-color` metas with `media` attributes.

**W12. Run status is written in internal jargon.** "$0.00000 estimated · 2 uncertain calls reserved" (run panel) shows five
decimal places and words like "reserved" that users do not know. Suggested: "$0 · 2 calls may be billed ⓘ". Put the full
explanation in a tooltip and keep the exact figures on the usage page.

**W13. Settings.**
- The empty Models panel shows "● Model router unavailable" with no reason and no next step. Say what is wrong and offer a
  button ("Start router" / "Use an API key instead").
- Limits has 15 bare number fields (`200000`, `64000`) with no thousands separators, no units next to the values, and no
  presets. Suggest presets (**Frugal / Balanced / Generous**), with the raw fields under "Custom". Show values as `200K tokens`.
- Some sections save at once (Models, Connectors) and others need "Save changes" (Routing, Search, Limits). Show the
  "unsaved changes" state clearly, and warn when the dialog is closed with unsaved edits. (Check whether the guard exists.)

**W14. Code blocks have no syntax highlighting.** Web code blocks are one colour (see `chat-reviewed.jpg`), while the terminal
highlights code. For a product that writes code, this is the most visible gap compared with ChatGPT and Claude. See the
libraries below.

#### P3: Polish

- **W15.** Statuses are shown by colour only in some places (`.status-dot`, `.call-status`, `.panel-calls li::before`). Add
  a shape or text for colour-blind users (the stage track already does this right with "done" and "skipped" plus strikethrough).
- **W16.** Series colours are reused for status meanings: green means "Comfortable", "Completed", "Input" **and** "Reviewer"
  on the same usage page. Keep green, amber and red for status only, and use a separate categorical palette for series.
- **W17.** The landing page logs a 401 in the console from the `/api/auth/me` sign-in check. Use a status endpoint that
  returns 200 with `{signed_in:false}`, so real errors stand out.
- **W18.** Placeholder "Message L.E.O…" and title "L.E.O" vs brand "L.E.O." in other copy: pick one spelling of the name
  (with or without the final dot) and use it everywhere, including the TUI.
- **W19.** The usage page has no time dimension (no "last 7 / 30 days", no chart over time). That is the first thing people
  look for in a usage screen.

#### Code health (frontend)

- **`global.css` is 1,013 lines that were added in layers.** Later blocks redefine earlier ones: `.composer` (lines 133 and
  558), `.message.user` (148 and 494), `.message-content h3.md-heading` (500 and 514), `.messages` max-width, and
  `.stream-caret`. Which rule wins depends on the order in the file. Split the file by component and use `@layer reset,
  tokens, base, components, utilities`.
- **Colours are hard-coded outside the tokens:** `#c56868`, `#d06a6a` and `#d18c8c` (three dangers); `#6fb37d`, `#78b998`,
  `#8dbca0` and `#8ec7a8` (four greens); `#d0a35a` and `#ca986b` (ambers). Every one of them should be a `var(--…)`.
- **`chat.ts` is 1,594 lines** of DOM building, state, networking and event wiring in one file. Split it into modules (state,
  api/stream, composer, sidebar, settings/*, panels/*) before adding features. A full framework rewrite is not needed.

---

## Part 2: L.E.O.C.O.D.E terminal

### What works well (keep it)

- **An inline, scrollback-friendly design** (Rich output above a prompt_toolkit prompt and status bar) is the right model for
  a coding agent. Users keep their terminal's scrollback, search and copy.
- **Themes**: Dark, Light, High contrast, Terminal 16 colours and No colour, all built on semantic names (`leo.accent`,
  `leo.warn`, …). The `Readable` Pygments wrapper that keeps plain code text in the terminal's own colour is clever.
- **The new agent-tree graph** (`treeview.graph`) is a clear step up from the ASCII boxes in the README. Rounded boxes, the role
  and state in the top border, colour per state, and arrows coloured by the child's state. Rendered today:

  ```
                                      ╭─ ◆ ROOT ────────── ◌ planning ─╮
                                      │ Add login to this project, wi… │
                                      │ nemotron-3.5-super             │
                                      │ 3.1K · 5 calls · free          │
                                      ╰────────────────┬───────────────╯
                   ╭───────────────────────────────────┼───────────────────────────────────╮
                   ▾                                   ▾                                   ▾
  ╭─ ● WORKER ──────── ✔ accepted ─╮  ╭─ ● WORKER ───────── ● working ─╮  ╭─ ● WORKER ────────── ✗ failed ─╮
  │ Login: write auth.py with log… │  │ Tests for login: write test_a… │  │ Docs: update README            │
  │ north-mini-code                │  │ flint-v1.0                     │  │ demo-light                     │
  │ 1.1K · 3 calls · free          │  │ 400 · 1 calls · free           │  │ no calls yet                   │
  ╰────────────────────────────────╯  ╰────────────────────────────────╯  ╰────────────────────────────────╯
  4 agents · 1 accepted · 1 failed · 9 calls · 4.6K tokens · free
  ```

- **The approval card** has a clear frame, a warning title, a syntax-highlighted preview and numbered choices with Esc. This is
  the same pattern users know from other coding agents.
- **The status bar** puts the important keys (`esc stop`, `enter steer`) next to the activity, and the steer prompt changes
  colour.

### Findings

**T1 (P2). Wrapped lines lose their indent.** Tool lines, `delegate(...)` arguments and sub-agent task lines wrap back to
column 0 (`cli-live-tree.png`, `cli-approval.png`), so a wrapped line looks like a new event. `Renderer.line()` builds a flat
`Text.assemble`. Render each event as a two-column `Table.grid` (glyph column, then text column) or wrap it in
`Padding(text, (0, 0, 0, indent))`, so lines wrap with a hanging indent.

**T2 (P2). Every delegated task is printed twice.** The `delegate(backend: Login: write auth.py …)` tool line and then the
`◆ backend sub-agent #1cb3 Login: write auth.py …` line repeat the same long text. Shorten the tool line to
`delegate → backend #1cb3` and give the full task only once.

**T3 (P2). Approval choices all look the same.** "Yes", "Yes for this session", "Yes, **always** in this project" and "No" all
use the same bold accent. The permanent, project-wide grant is the risky one and should stand out: use `leo.warn` for "always",
dim the scope words, and show the key hint (`1–4`, `esc`) once under the list instead of `(esc)` on one row.

**T4 (P3). In the tree, the task is the first thing cut.** Boxes are 16–40 columns wide, so tasks are cut after about 30
characters ("Tests for login: write test_a…"), while the line with the model name is mostly empty. Let the task use two lines
when the box is narrow, and put the model and numbers on one line (`flint-v1.0 · 400 · 1 call`). `ROOT` and `WORKER` in capitals
are loud; `root` / `backend` / `coding` (the agent's skill) are more useful.

**T5 (P3). "1 calls" here too.** `box_lines` writes `{calls} calls`, so the tree shows "400 · 1 calls · free". Share one
`plural()`. `ui.py:124` already has one.

**T6 (P2). The README screenshots are out of date.** `cli-live-tree.png`, `cli-done.png` and `cli-real-tree.png` show the old
`+----+` ASCII boxes, which all look green whatever their state. Run the README pipeline again (`.leo-bench/readme/drive.sh`
plus `render_terminal.py`) so that GitHub shows the current design.

**T7 (P3). The welcome screen is plain.** It is clear (`project / models / mode / account`), but it could show the last session
("Continue: Add login… · /resume") and one rotating tip. Keep it at most 8 lines.

**T8 (P3). Code health.** `ui.py` is 1,634 lines (renderer, approval, pickers, status bar, completer and the App in one file).
Split it into `render.py`, `approval.py`, `pickers.py`, `toolbar.py` and `app_ui.py`. The per-character `put()` in
`treeview.graph` sends one style span for every cell. That is fine locally, but it is slow over SSH and in the Windows console.
Merge runs of the same style before appending to `Text`.

---

## Part 3: One design system for both

### Shared tokens (one source of truth)

The web and terminal palettes are close but not the same:

| Meaning | Web dark | TUI dark | Web light | TUI light |
|---|---|---|---|---|
| ok | `#8dbca0` | `#85bea1` | `#3f8f62` | `#15803d` |
| warn | `#d6b77a` | `#d8b47c` | `#b2862c` | `#a16207` |
| error | `#d18c8c` | `#e19191` | `#b85555` | `#b91c1c` |
| accent | `#e8e8e8` (neutral) | `#b5cce0` (blue) | `#252525` | `#0e7490` |

Put the tokens in one file, `design/tokens.json`, with colour, type, space and radius in light and dark. Generate
`frontend/src/styles/tokens.css` and `leo_cli/theme.py`'s palette from it with a 30-line script (or Style Dictionary). Then
"ok green" is the same on the website, in the terminal, in the README and on LinkedIn images.

### Type scale (web)

Replace the 23 sizes with 7 steps (on a 14 px body):

| Token | Size / line height | Use |
|---|---|---|
| `--text-2xs` | 11 / 16, caps or numbers only | table headers, meters |
| `--text-xs` | 12 / 18 | hints, metadata, timestamps |
| `--text-sm` | 13 / 20 | UI chrome, settings rows |
| `--text-md` | 15 / 26 | chat text, composer |
| `--text-lg` | 17 / 26 | answer h4, dialog titles |
| `--text-xl` | 20 / 28 | answer h3, tile values |
| `--text-2xl` | clamp(26px, 2.5vw, 32px) | page and welcome headings |

No text below 11 px. Also add a 4 px spacing scale (`--space-1` … `--space-8`) and 3 radii (6 / 10 / 16 px, plus pill). Today
there are radii of 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 16, 18 and 22 px.

### Status language

Use one set of glyphs and words in both products: `✔ done`, `● working`, `◌ planning`, `◇ in review`, `○ waiting`, `■ stopped`,
`✗ failed`. The TUI already uses these. Use the same glyphs in the web stage track, the run panel and the usage tables, so
status never depends on colour alone (W15).

---

## Part 4: Library recommendations

The aim is to fix the gaps without giving up what makes the current stack good: small, fast, framework-free, and safe by
construction.

### Web (Astro + TypeScript)

| Need | Recommended | Why | Avoid |
|---|---|---|---|
| Syntax highlighting (W14) | **Shiki** (`shiki/bundle/web`, loaded lazily, `codeToTokens`) | Same TextMate grammars and themes as VS Code; has light and dark themes; returns tokens, so you can still build DOM with `textContent` (no `innerHTML`). Highlight a block when its closing fence arrives. | Prism (unmaintained v1), highlight.js (HTML strings) |
| Streaming Markdown | **streaming-markdown** (`smd`) **or** keep `markdown.ts` | `smd` parses token by token and builds DOM nodes, the same safe model as `markdown.ts`. Adopt it only if `markdown.ts` starts to grow (math, nested lists, footnotes). | `marked` + `innerHTML`, even with DOMPurify, because it gives up the "never HTML" guarantee |
| Math (optional) | **KaTeX** (`renderToString` → sanitized, or `katex.render` into a node) | Fast and has no layout shift. Needed when users ask for formulas. | MathJax (heavy) |
| Icons | **Lucide** (`lucide-static` SVG strings at build time, or `@lucide/astro`) | The hand-written path map in `Icon.astro` already looks like Lucide. Switching gives 1,500 consistent icons with no runtime cost. | Icon fonts |
| Accessible colour scales (W1, W2) | **Radix Colors** (`@radix-ui/colors`, CSS only) | 12-step light and dark scales whose steps 11 and 12 are designed for text contrast. Map `gray`, `green`, `amber` and `red` onto the tokens. | Hand-tuned hex values |
| Menus, popovers, combobox, command palette (W7, W10) | **Zag.js** (`@zag-js/*`, vanilla adapter) **or** native **Popover API** + `@floating-ui/dom` | Zag gives framework-free, tested state machines (menu, combobox, tabs, tooltip) with correct ARIA and keyboard handling. Floating UI positions the connector menu and the avatar menu. | Pulling in React only to use Radix or shadcn |
| Command palette | Build it on Zag combobox, **or** the `ninja-keys` web component | ⌘K for chats, actions and settings. | |
| Charts over time (W19) | **uPlot** (~45 KB) or **Observable Plot** | uPlot is very fast for time series. Plot is the most expressive for small multiples. Keep the CSS bars for shares. | Chart.js (larger, canvas-only a11y) |
| State in `chat.ts` | **@preact/signals-core** (~1.6 KB) | Reactive state without a framework. Lets you split `chat.ts` into modules that subscribe to a shared store. | A full SPA rewrite |
| Page transitions | Astro **`<ClientRouter />`** (View Transitions) | Smooth chat → usage → chat without a white flash. Built in. | |
| Monospace font | **@fontsource/ibm-plex-mono** | Goes with IBM Plex Sans; code then looks the same on every OS. | |
| A11y and visual regression | **Playwright** + **@axe-core/playwright** + `toHaveScreenshot()` | Catches W1–W5 kinds of problems in CI on dark, light and mobile views. | |

### Terminal (Python)

| Need | Recommended | Why |
|---|---|---|
| Rendering and input | **Keep Rich + prompt_toolkit** | The right choice for an inline agent. Do not move the main loop to a full-screen framework. |
| Rich pickers (`/models`, `/sessions`, `/mcp`) | **Textual** in **inline mode** (`App.run(inline=True)`), only for these pickers | Gives proper lists, filters and scrolling without taking over the screen. Optional; the prompt_toolkit pickers are good enough today. |
| Hanging-indent events (T1) | Rich `Table.grid` / `Padding` | Already installed. |
| Diffs in approvals | **unidiff** (parsing) + Rich `Syntax` / `Table` | Shows `+`/`-` hunks with line numbers and colour, side by side when the terminal is wide. |
| Snapshot tests of the UI | **syrupy** + `Console(record=True).export_text()` / `export_svg()` | Locks the tree, approval card and welcome screen; the SVGs can also be the README screenshots (T6). |
| Width and emoji safety | **wcwidth** (already used through prompt_toolkit's `get_cwidth`) | Keep using cell widths everywhere text is cut. |

---

## Part 5: Monitoring tokens left and usage per model (L.E.O and L.E.O.C.O.D.E)

L.E.O. sends each request to "the cheapest model that can do it". That promise only works if the user can see, per model,
**what has been used and what is left before the model stops answering.** Today this is the weakest part of both products.
Free models hit daily limits without warning, the router quietly moves to another model, and the user only finds out from
a slower or worse answer, or from a warning in the middle of a run.

### What exists today (verified in the code)

| Signal | Collected in | Shown on web | Shown in leocode |
|---|---|---|---|
| Tokens, calls, cost per model (used) | `store` call ledger | Yes, on the usage page and the per-chat panel | Yes, in `/usage` and `/cost`, but **only this device's calls** (`panels.usage_view`: "No model calls on this device yet") |
| Context used per chat | call ledger | Yes, in the context meter | Yes, in `/context` |
| Codex (ChatGPT) quota, % left per window | `ninerouter.codex_quota()` | **No**: only sent in the CLI sync response (`api.py:976–985`) | Yes, but only in `/models`, as a snapshot "as of HH:MM" |
| OpenRouter free models, requests left | `store.requests_since` + learned `quota_limit` | **No** | Yes, in `/models` only, as a "device estimate" |
| Limit hit, blocked until reset | `store.note_quota` / `blocked_quotas` (after a 429) | **No**: the router skips the model silently | Partly: "Free models rate limited · retry …" in `/models` |
| Requests left today for a tree | `tree.requests_left()` | No | Only as a warning when the tree is already starting ("About N requests are left today…") |
| Provider rate-limit headers (`x-ratelimit-remaining-*`, `anthropic-ratelimit-*-remaining`) | **Not read** (only `x-ratelimit-reset` and `retry-after`, `providers.py:39, 215`) | No | No |
| Paid credit balance (e.g. OpenRouter key limit) | **Not collected** | No | No |
| Run budget left (calls, tokens, cost, time for this run) | orchestrator limits | Only after the run ("4 model calls · ~4,373 tokens") | Only in the footer after the run |
| Usage over time (today / 7 days / 30 days) | ledger has timestamps | No | No |

**Problems this causes**

- **M1 (P1).** The web app has no "left" numbers at all. A user with 12 free models cannot tell which ones are nearly out
  for the day, or why Auto chose a weaker model.
- **M2 (P1).** When a model is blocked after a 429, the router moves on without telling the user. The answer's metadata does
  not say "Laguna skipped: daily limit, back at 07:00".
- **M3 (P1).** leocode and the web count usage separately. leocode sends its totals to the server (`POST /api/cli/usage` →
  `cli_usage`), but the web shows them in a separate "L.E.O.C.O.D.E" table, not merged into the per-model figures, and
  leocode's `/usage` never reads anything back. So neither app shows the account's real total per model. The OpenRouter estimate is wrong as
  soon as the user has two devices, or also uses the web.
- **M4 (P2).** What is left is only learned **after** a limit is hit. Providers send the remaining requests and tokens with
  every response, but L.E.O. does not read those headers.
- **M5 (P2).** In leocode, the allowance is hidden in `/models`. The status bar, where users look while an agent tree is
  running, shows nothing about tokens or requests left.
- **M6 (P2).** Paid models have no balance or spend-against-limit view: no "$3.10 of $10 key limit used", and no "this run
  has used $0.04 of its $0.50 cap" while it runs.
- **M7 (P3).** No history: no daily usage chart per model, so users cannot see a trend or plan around a reset.

### Proposed design: one "allowance" per model, everywhere

The full design (data model, header parsing per provider, API, events, UI for both apps, tests and rollout) is in
[`docs/superpowers/specs/2026-12-10-allowance-monitoring-design.md`](../superpowers/specs/2026-12-10-allowance-monitoring-design.md).
What follows is a summary.

**1. One data model on the server** (one source of truth, used by both apps):

```text
Allowance {
  scope:       model | quota group (e.g. "openrouter:free", "9router:cx") | account
  unit:        requests | tokens | percent | dollars
  used, limit, left            # numbers; limit/left may be null
  window:      "per minute" | "today (UTC)" | "5 h" | "week" | "key lifetime"
  resets_at:   timestamp | null
  source:      provider (exact) | headers (exact, from the last call) | learned (after a 429) | counted (our ledger) | unknown
  as_of:       timestamp
  state:       ok | low (≤20%) | blocked (until resets_at) | unknown
}
```

`source` is important for honesty in the UI: "exact" numbers are shown plainly, "counted" numbers as `~`, and "unknown" says
so instead of showing a made-up bar.

**2. Backend work**

- Read the rate-limit headers on every response in `providers.py` and store the latest value per quota group:
  OpenAI-compatible `x-ratelimit-remaining-requests` / `-tokens` / `x-ratelimit-reset-*`, Anthropic
  `anthropic-ratelimit-requests-remaining` / `-tokens-remaining` / `-reset`, and also Groq and other providers that use the
  same headers.
- Ask the provider for the balance when it has an endpoint for it, for example OpenRouter's key endpoint (`GET /api/v1/key`:
  usage, limit, limit remaining, free tier). Cache it for a few minutes.
- Keep using `note_quota` / `blocked_quotas`, `requests_since` and the Codex quota, and present all of them as `Allowance`s.
- Add **`GET /api/allowances`** (per user) and include it in the CLI sync. Record leocode relay calls in the **server**
  ledger, linked to the device, so the usage page and `/usage` show the same account totals (M3).
- Emit a `quota` run event when a model is skipped or blocked (M2), and include the per-run budget left in the live run
  events (M6).
- Keep a daily rollup per model (tokens, calls, cost, failures) for charts (M7).

**3. L.E.O web UI**

- **Composer model chip:** next to the mode select, show the model Auto expects to use, with a small allowance ring. Hover
  or tap shows "gemini-2.5-flash · 182 of 250 requests left today · resets 07:00".
- **Settings → Models:** each model row and each quota group gets an allowance bar (`████░░ 62% left · resets 07:00`), using
  the same states and colours as the context meter (ok / low / blocked / unknown).
- **Usage page:** a new top section **"Allowances"**, one card per provider or quota group, sorted with the most urgent first.
  Then the existing "used" figures, with a **Today / 7 days / 30 days** switch and a per-model daily chart (uPlot).
- **Live run panel:** "Budget: 3 of 8 calls · 12K of 200K tokens · $0.01 of $0.50". When a model is skipped, the answer
  metadata says why ("Laguna skipped: daily limit, back 07:00").
- **Alerts:** a quiet banner at 80% and at 95% for a model the user relies on, and a clear notice when a group is blocked.
  Never a modal.

**4. L.E.O.C.O.D.E UI**

- **Status bar:** a short allowance chip for the root model while a task runs, for example `◆ nemotron 41/50 req`, in
  `tb.ok`, `tb.autorun` (low) or `tb.error` (blocked). It is dropped first when the bar is narrow.
- **`/models`:** show allowances for every provider (not only Codex and OpenRouter), with `~` for counted values and
  "unknown" when there is none. Use the server's allowances instead of the device estimate.
- **`/usage`:** show account totals from the server by default, with `/usage device` for this device only. Add
  `today` / `7d` / `30d`.
- **Before a tree starts:** show the requests left on the models it will use ("Tree needs ≈ 15 requests · 41 left on free
  models"). Today this appears only as a warning once the tree has already gone solo.
- **During a tree:** each box's bottom line can show its model's allowance when it is low
  (`1.1K · 3 calls · ⚠ 4 req left`).

**5. Libraries**

- **uPlot** for daily usage per model (web). The allowance bars stay as plain CSS, like the current meters.
- Nothing new is needed in leocode: Rich bars, the existing `allowance()` renderer in `views.py`, and prompt_toolkit status
  bar fragments are enough.
- Test with the mock provider (`tests/mock_provider.py`): make it send rate-limit headers and 429s, and add tests for
  header parsing, the allowance states, and that the web and leocode totals match.

## Part 6: Prioritized plan

**Monitoring first (Part 5): the problem users feel most**

- M1, M4: read the rate-limit headers, add `GET /api/allowances`, and show allowance bars on Settings → Models and the usage
  page.
- M2: emit skipped/blocked events and show the reason in the answer metadata and in leocode.
- M3: count leocode relay calls in the server ledger; make `/usage` show account totals.
- M5, M6: leocode status-bar chip; live run budget in both apps.
- M7: daily rollups and the Today / 7 d / 30 d charts.

**Quick wins (about one day)**

1. W5 sidebar shadow, W6 and T5 plurals, W8 move sign-out, W17 the 401 noise.
2. W1: fix light `--subtle` and danger colours. W2: add `--border-strong` for inputs.
3. W10: hide shortcut chips on touch devices. W9: larger targets on coarse pointers.
4. T6: regenerate the README terminal screenshots.

**Next (one to two weeks)**

5. Tokens file plus generated CSS and `theme.py` (Part 3). Replace hard-coded hex values. Use the type scale.
6. Shiki in web code blocks (W14). Plex Mono.
7. Avatar menu and less duplicated navigation (W7). System theme (W11). Plain-language run status (W12).
8. TUI: hanging indents (T1), no duplicate delegate text (T2), approval risk styling (T3).
9. Playwright + axe in CI for dark, light and mobile; syrupy snapshots for the TUI.

**Later**

10. ⌘K command palette (Zag combobox).
11. Settings: presets for Limits, an empty state for the router that says what to do (W13).
12. Usage over time (uPlot). Split `chat.ts` and `ui.py` into modules. Reorganise `global.css` into `@layer`s.

## Evidence

- Contrast, font sizes and tap targets were measured in the running app (`leo-design-qa`, 2026-12-10).
- Screens checked live: landing, register, empty chat (desktop and 375 px, dark and light), mobile sidebar, Settings → Models,
  Routing and Limits.
- Screens checked from `docs/screenshots/`: `chat-reviewed.jpg`, `research-answer.jpg`, `usage-page.jpg`, `cli-*.png`.
- Current TUI tree rendered from `leo_cli.treeview.graph` with sample nodes (dark theme, 110 columns).
