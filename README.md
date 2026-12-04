<div align="center">

# L.E.O.

**LLM Efficiency Orchestrator**

### Your models. One place to think, build, and code.

Connect your accounts, API providers, and local models.
Let L.E.O. route the work, search the web, browse safely, and track every call.

![Status: experimental](https://img.shields.io/badge/status-experimental-D99A38)
[![Check](https://github.com/albertleooonardi/L.E.O/actions/workflows/check.yml/badge.svg)](https://github.com/albertleooonardi/L.E.O/actions/workflows/check.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![Astro 7](https://img.shields.io/badge/Astro-7-BC52EE)
![Local first](https://img.shields.io/badge/local-first-525252)
![macOS · Linux · Windows (WSL2) · Docker](https://img.shields.io/badge/runs%20on-macOS%20·%20Linux%20·%20Windows%20·%20Docker-525252)
![One-command install](https://img.shields.io/badge/install-one%20command-4B8B60)
[![MIT License](https://img.shields.io/badge/license-MIT-4B8B60)](LICENSE)

[What's inside](#whats-inside) · [Benchmarks](#benchmarks) · [Install](#get-started): [macOS](#install-on-macos) · [Linux](#install-on-linux) · [Windows](#install-on-windows) · [Connect models](#connect-models) · [CLI](#leocode) · [How it works](#how-it-works) · [Docs](#documentation)

![L.E.O. Chat with a generated landing page in the live preview](docs/screenshots/hero.jpg)

<sub>Chat, route across models, and preview what you build. Captured from a real QA run.</sub>

</div>

<div align="center">

**macOS / Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.sh | bash
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
```

<sub>Detects your system, adds only what is missing, and installs everything locally. [Step-by-step guide ↓](#get-started)</sub>

</div>

L.E.O. brings your available models into one workspace. Use **Chat** for questions, research, and page previews;
use **L.E.O.C.O.D.E** for coding in your terminal. Both share routing, fallback, budgets, and a per-call usage ledger.
[9Router](https://github.com/decolua/9router) manages supported provider connections; L.E.O. handles task orchestration.

> [!NOTE]
> **Experimental software.** The core paths have live verification, with known routing defects tracked below.
> Model quality, free-tier availability, and cost savings depend on your providers and workload. Database migrations
> are not available yet.

## What's inside

<table>
<tr>
<td width="50%" valign="top">

**Chat that routes for you.** HEAD reads each request, picks a pipeline (Quick, Reviewed, or Deep), and ranks your
models by fit and cost. Failed calls fall back to the next model.

</td>
<td width="50%" valign="top">

**A coding agent in your terminal.** `leocode` works like a small software house: a strong lead plans and reviews,
cheaper developers edit files and run tests, and each keeps one model for its whole task. It asks before each change.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/chat-reviewed.jpg" alt="A coding request answered in Reviewed mode"></td>
<td valign="top"><img src="docs/screenshots/cli-live-tree.png" alt="The live leocode tree: the root plans while two workers run"></td>
</tr>
<tr>
<td valign="top">

**Web search, built in.** A pinned SearXNG runs next to the app. Chat searches only when a request needs current
information, then cites the pages it read. Nothing to configure.

</td>
<td valign="top">

**A browser the agent can use, safely.** A headless Chromium opens public pages for Chat and `leocode`, behind a proxy
that refuses your computer and private networks. Looking is allowed; clicking and typing ask first.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/settings-search.jpg" alt="Settings → Web search using the built-in search"></td>
<td valign="top"><img src="docs/screenshots/settings-browser.jpg" alt="The built-in Browser connector with its tools set to Allow or Ask"></td>
</tr>
<tr>
<td valign="top">

**Connectors in one click.** Add remote MCP servers from a suggested list: documentation sources need no account;
apps such as Notion and Linear sign in with your own account.

</td>
<td valign="top">

**Every call accounted for.** Tokens, outcomes, and estimated cost per model, role, and chat, from Chat and the CLI.

</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/settings-connectors.jpg" alt="Settings → Connectors with the Suggested list"></td>
<td valign="top"><img src="docs/screenshots/usage-page.jpg" alt="The usage page with tokens by model, role, and outcome"></td>
</tr>
</table>

More in the [screenshot gallery](docs/gallery.md).

## Benchmarks

Everything below was measured on real models with hidden tests or a browser check, not on mocks. Samples are small
(one run per cell unless stated), so read differences as indications, not guarantees.

### L.E.O.C.O.D.E against Codex CLI, same model

Four coding tasks, each in its own empty folder with its own Python environment, graded by tests the agent never
sees. `leocode` and Codex CLI both ran **gpt-5.6-sol** through the same ChatGPT sign-in, so the model is held
constant and only the agent differs. 3 December 2026.

![Bar chart: tokens, time, and outcome per task for leocode tree, leocode flat, Codex CLI, and Hermes Agent](docs/screenshots/bench-coding.png)

| Task | leocode · tree | leocode · flat | Codex CLI |
| --- | --- | --- | --- |
| **fix** a library so its tests pass | ✅ 65 s · 100K | ✅ 65 s · 105K | ✅ **44 s** · 181K |
| **build** a todo app from an empty folder | ✅ 107 s · 95K | ✅ **89 s** · **76K** | ✅ 108 s · 180K |
| **long:** add auth to an API and document it | ✅ **175 s** · **133K** | ✅ 220 s · 189K | ❌ 201 s · 281K |
| **deck:** a 7-slide website, checked in Chrome | ❌ 236 s · 97K | ✅ **195 s** · **74K** | ✅ 289 s · 435K |
| **Passed** | 3 of 4 | **4 of 4** | 3 of 4 |

<sub>Time · total tokens (input + output). Codex reports most of its input as cached, which providers bill at a lower
rate; leocode's cached share was 36–61%.</sub>

- **Fewer tokens on every task.** The better `leocode` arm used **45–83% fewer tokens** than Codex CLI on the same
  model, and passed the auth task that Codex failed.
- **Codex was faster on the small fix** (44 s against 65 s). On the larger tasks `leocode` was as fast or faster.
- **Tree against flat:** the tree used fewer tokens on `fix` and `long` (−29% on `long`, and 45 s faster) and more on
  `build`. Its first `deck` failed the browser check (no slide painted its text); on a re-run both arms passed
  (tree 291 s, flat 338 s).
- **Not compared:** Hermes Agent's free model was rate-limited on every attempt (0 tool calls in 20 minutes), and the
  OpenCode runs were dropped because OpenCode wrote outside its run folder.

### Chat against the AI web apps

The same prompts went to the public web apps and to L.E.O. Chat. [`benchmarks/qa.py`](benchmarks/qa.py) graded every
reply the same way: hidden tests for code, the known answer for the puzzle, and for the page a 14-point checklist,
broken links, and content measured in the browser.

| Task | Gemini web | ChatGPT web | Claude.ai | L.E.O. Chat |
| --- | :---: | :---: | :---: | :---: |
| IPv4 validator (hidden tests) | ✅ | ✅ | — | ✅ |
| Duration parser (hidden tests) | ✅ | ✅ | — | ✅ |
| Roman numerals (hidden tests) | ✅ | ✅ | — | ✅ |
| Stairs puzzle (answer 927) | ✅ | ✅ | — | ✅ |
| Coffee landing page, checklist | 79% | 79% | **86%** | 71–93% (6 runs) |
| … broken or empty links | 4 | 1 | — | **0** |
| … photos | none | 5 hot-linked | none | **3 real, credited** |

<sub>Gemini 3.5 Flash and ChatGPT Free (October–November 2026, rounds 4–6), and Claude.ai Free with Sonnet 5.5
(4 December 2026, the page only). L.E.O. used a team of free models for the coding tasks, and gpt-5.6-sol or a free
team for the page.</sub>

![The coffee landing pages from Gemini, ChatGPT and L.E.O. in rounds 4–6, side by side](docs/screenshots/qa-coffee-pages.jpg)

On the page, the human verdict was: L.E.O.'s reads most like a landing page (how to brew, real photos, a brew
timer); Claude's is the most detailed and interactive (a roast slider); ChatGPT's is close to L.E.O.'s but draws its
own art. A free-model team in **Reviewed** mode wrote its page in **42 s for $0** (3 calls: the first writer failed,
ERNIE 5.5 Flash wrote it, Nemotron 3 Ultra reviewed it), against 123 s for gpt-5.6-sol alone. That page had no
interactivity and scored 71%, below the bar.

The four answers to the same prompt, 4 December 2026
([all screenshots](docs/screenshots/qa-coffee/README.md)):

<table>
<tr>
<td width="50%" valign="top"><img src="docs/screenshots/qa-coffee/leo-auto.jpg" alt="L.E.O. Auto with gpt-5.6-sol: Coffee, Clearly, with a real photo of a cup"></td>
<td width="50%" valign="top"><img src="docs/screenshots/qa-coffee/leo-reviewed.jpg" alt="L.E.O. Reviewed with a free-model team: Coffee, Considered, with real photos"></td>
</tr>
<tr>
<td valign="top"><b>L.E.O. Auto</b> · gpt-5.6-sol · 123 s · 79%</td>
<td valign="top"><b>L.E.O. Reviewed</b> · free team · 42 s · $0 · 71%</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/qa-coffee/claude.jpg" alt="Claude.ai: A seed, roasted and brewed, a text-only page"></td>
<td valign="top"><img src="docs/screenshots/qa-coffee/chatgpt.jpg" alt="ChatGPT: Good things take grounds, with a drawn coffee cup"></td>
</tr>
<tr>
<td valign="top"><b>Claude.ai</b> · Sonnet 5.5 · ~44 s · 86%</td>
<td valign="top"><b>ChatGPT</b> · Free · ~80 s · 79%</td>
</tr>
<tr>
<td valign="top"><img src="docs/screenshots/qa-coffee/leo-auto-brew-timer.jpg" alt="L.E.O.'s one-cup pour-over recipe with a three-minute brew timer"></td>
<td valign="top"><img src="docs/screenshots/qa-coffee/claude-roast-dark.jpg" alt="Claude's roast slider set to Dark, with acidity, body and bitterness meters"></td>
</tr>
<tr>
<td valign="top">L.E.O.'s brew timer</td>
<td valign="top">Claude's roast slider, set to Dark</td>
</tr>
</table>

### A team of free models against one model

L.E.O. Auto, routing across four free models (Gemini 2.5 Flash, Laguna S, Nemotron 3.5 Lightning, Nemotron 3 Ultra),
answered **8 of 9** tasks with **0 blocked**. Gemini 3.5 Flash alone answered 2 before its free quota blocked the other
7. On everyday coding the team used 22–48% fewer tokens than Gemini 3.5 Flash alone; on builds it used 2–4× the
tokens of Nemotron 3 Ultra alone. 30 October 2026.

**What this shows, and what not:** routing and fallback keep work going when a free model runs out, and the `leocode`
harness spends far fewer tokens than Codex CLI on the same model. It does not make a model know what it does not:
most models, L.E.O.'s included, missed the same IPv4 edge case. Method, raw results, and how to reproduce:
[benchmarks](docs/benchmarks.md).

## Get started

One command installs everything L.E.O. needs on your own computer: no Docker, no cloud account, no database server.
Pick your system:

| | ![macOS](https://img.shields.io/badge/macOS-Apple%20silicon%20%C2%B7%20Intel-6E6E73) | ![Linux](https://img.shields.io/badge/Linux-x64%20%C2%B7%20arm64-B8860B) | ![Windows](https://img.shields.io/badge/Windows-10%2022H2%2B%20%C2%B7%2011-0067B8) |
| --- | --- | --- | --- |
| **Open** | Terminal | a terminal | PowerShell (not as administrator) |
| **Run** | one `curl` line | one `curl` line | one `irm` line |
| **L.E.O. runs** | on macOS | on Linux | inside WSL2 (Ubuntu), used from Windows |
| **Admin password** | never | only to add git, curl or the browser's libraries, and it asks first | once, to install WSL2 |
| **Step by step** | [Install on macOS](#install-on-macos) | [Install on Linux](#install-on-linux) | [Install on Windows](#install-on-windows) |

Hosting one L.E.O. for several people? Use [Docker Compose](#docker-compose--host-on-your-server) instead.

> [!TIP]
> The installer is safe to run again. It skips what is already there, updates L.E.O. to the latest version, and is
> also how you **update** later.

### What you need

| Requirement | Details |
| --- | --- |
| **System** | macOS on Apple silicon or Intel · Linux on x64 or arm64 with glibc (Ubuntu, Debian, Fedora, Arch, openSUSE, …) · Windows 11, or Windows 10 22H2 or newer, with WSL2 |
| **Disk space** | About 3 GB: the app, its Python and Node.js parts, web search, and the agent browser |
| **Internet** | For the first install and for hosted models. Local models can run fully offline afterwards |
| **Already installed** | Nothing. git, [uv](https://docs.astral.sh/uv/) and [Node.js 24](https://nodejs.org/) are added when missing; your own copies are used when they are new enough |
| **A model** | Any account, API key, or local server you connect after installing: see [Connect models](#connect-models). OpenRouter has free models |

### Install on macOS

Open **Terminal** (Applications → Utilities → Terminal) and run:

```bash
curl -fsSL https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.sh | bash
```

What it does, in order:

1. **Detects your Mac**, Apple silicon or Intel (also when Terminal runs under Rosetta).
2. **Checks for git.** If it is missing, macOS opens Apple's *Command Line Tools* installer: finish it, then run the
   command again.
3. **Downloads L.E.O.** into `~/L.E.O`.
4. **Adds uv and Node.js 24 only if needed.** If you have none, or your Node.js is older than 22.23.4, they are
   downloaded into `~/L.E.O/.tools` and checked against their published SHA-256 sums. Only L.E.O. uses them: your own
   Node.js and uv stay exactly as they are.
5. **Runs `./setup.sh`:** the Python environment, the web app, the local model router, web search, the agent
   browser, and the `leocode` command.
6. **Offers to put `leocode` on your PATH**, then **offers to start L.E.O.**

No administrator password is needed. Start L.E.O. afterwards with:

```bash
cd ~/L.E.O && ./start.sh
```

It opens **[127.0.0.1:8000](http://127.0.0.1:8000)** in your browser. Keep that Terminal window open; **Ctrl+C**
stops L.E.O. For the coding agent, open a second window, go to your project, and run `leocode`.

### Install on Linux

In a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.sh | bash
```

It does the same as on macOS, plus two Linux steps that ask before using `sudo`:

| Step | When | What it runs |
| --- | --- | --- |
| **git and curl** | Only if missing | Your package manager: `apt`, `dnf`, `pacman`, `zypper`, or `apk` |
| **The agent browser's system libraries** | Only if headless Chromium is missing some | `playwright install-deps chromium` on Debian and Ubuntu. On other distributions it names what is missing; the rest of L.E.O. works without the browser |

Then start it with `cd ~/L.E.O && ./start.sh`; it opens [127.0.0.1:8000](http://127.0.0.1:8000) with `xdg-open`.

> [!NOTE]
> **Alpine and other musl systems:** Node.js publishes no official build for them. Install Node.js 24 with your
> package manager first (`apk add nodejs npm`); the installer then uses it.
>
> **On a machine without a screen**, L.E.O. listens on `127.0.0.1` only. Reach it from your own computer through
> SSH: `ssh -L 8000:127.0.0.1:8000 you@that-machine`, then open `http://localhost:8000`. To share one copy with
> other people, use [Docker Compose](#docker-compose--host-on-your-server).

### Install on Windows

L.E.O. runs on Windows through **WSL2**, the Linux that Windows can run for you. The app lives inside Ubuntu, and
you use it from your normal Windows browser and from cmd or PowerShell. Open **PowerShell** (a normal window, *not*
as administrator) and run:

```powershell
irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
```

**The first time, on a PC without WSL**, it installs WSL2 with Ubuntu. Windows asks for administrator permission, and
then:

1. Restart the PC if Windows asks you to.
2. Open **Ubuntu** from the Start menu once, and choose a Linux username and password.
3. Run the same PowerShell command again.

**The second time** (or the first, if you already have WSL2), it:

1. **Offers to convert a WSL1 Linux to WSL2** if needed (your files are kept): Node.js 24 cannot run on WSL1.
2. **Asks to set up `leocode` and `leo-start` for cmd and PowerShell.** Answer **Y**. It installs uv for Windows,
   and Git for Windows if missing (the agent runs its commands in Git Bash).
3. **Installs L.E.O. inside Ubuntu** in `~/L.E.O`, exactly as on Linux. It asks for your Ubuntu password once, for
   the browser's system libraries.

Then open a **new** cmd or PowerShell window (Windows only shows new commands in windows opened after the install):

```bat
leo-start
```

This starts L.E.O. inside WSL and opens **[localhost:8000](http://localhost:8000)**. Keep it open; **Ctrl+C** stops
it. In a second window, start the coding agent in your project:

```bat
cd C:\path\to\your-project
leocode
```

> [!IMPORTANT]
> **"'leocode' is not recognized" in cmd?** Programs installed inside Ubuntu are invisible to cmd and PowerShell, so
> the Linux `leocode` only works in the Ubuntu terminal. The **Y** in step 2 installs a second, Windows `leocode`
> next to it; both use the same L.E.O. If you answered no, run the install command again and answer yes, then open a
> new window. Details: [Windows guide](docs/windows.md#why-leocode-is-not-found-in-cmd).

The [Windows guide](docs/windows.md) has every step by hand, VS Code with WSL, memory limits, and troubleshooting.

### After installing: first steps

1. **Create your account** on the page that opens. The first account on your copy is the owner. Your password belongs
   to this installation only; Google/GitHub login is optional and needs your own OAuth app.
2. **Connect a model** in **Settings → Models**: sign in with an account such as GitHub Copilot or ChatGPT, paste an
   API key (OpenRouter has free models), or point to a local server. Nothing answers until you add one. See
   [Connect models](#connect-models).
3. **Try web search:** **Settings → Web search → Test search**. It works with no setup.
4. **Look at Settings → Connectors:** the built-in **Browser**, and a **Suggested** list of MCP servers you can add in
   one click.
5. **Start `leocode`** in a project folder. The first time, it opens a device approval page: approve it on the L.E.O.
   website.

### Everyday use

| Task | macOS and Linux | Windows |
| --- | --- | --- |
| **Start L.E.O.** | `cd ~/L.E.O && ./start.sh` | `leo-start` in cmd or PowerShell (or `./start.sh` in Ubuntu) |
| **Stop it** | **Ctrl+C** in that window | **Ctrl+C** in that window |
| **Open it** | [127.0.0.1:8000](http://127.0.0.1:8000) (opens by itself) | [localhost:8000](http://localhost:8000) (opens by itself) |
| **Coding agent** | `leocode` in your project folder | `leocode` in your project folder, in cmd, PowerShell, or Ubuntu |
| **Update** | Run the install command again | Run the install command again |
| **Another port** | `LEO_PORT=8001 ./start.sh`, then `leocode --server http://localhost:8001` | The same, in Ubuntu |
| **Without search or the browser** | `LEO_SEARCH=0 ./start.sh` · `LEO_BROWSER=0 ./start.sh` | The same, in Ubuntu |
| **Your data** | `~/L.E.O/.leo/` | `\\wsl$\Ubuntu\home\<you>\L.E.O\.leo` in Explorer |

### What gets installed, and where

Everything stays in your user account. Nothing is installed system-wide except, when you agree, git and curl or the
browser's libraries on Linux, and WSL2 and Git for Windows on Windows.

| Part | Where | Notes |
| --- | --- | --- |
| **L.E.O.** | `~/L.E.O` | A Git clone of this repository |
| **uv and Node.js 24** | `~/L.E.O/.tools` | Only when your computer has no suitable copy; used by L.E.O. alone |
| **App, Python environment, model router** | `~/L.E.O/.venv`, `frontend/dist`, `deploy/local-router` | The router (9Router) runs one loopback-only process per user |
| **Web search** | `deploy/searxng/runtime` | A pinned [SearXNG](https://github.com/searxng/searxng) (AGPL-3.0, downloaded, not part of this repository) on `127.0.0.1:8888`. Off: `LEO_SEARCH=0`; port: `LEO_SEARCH_PORT` |
| **Agent browser** | `deploy/browser` | Headless Chromium (Playwright MCP, about 100 MB) behind a proxy that opens public addresses only, on ports 8931 and 8932. Never your own Chrome. Off: `LEO_BROWSER=0`; ports: `LEO_BROWSER_PORT`, `LEO_BROWSER_PROXY_PORT` |
| **`leocode`** | `~/.local/bin` | uv's tool folder |
| **Windows only: `leocode` and `leo-start.cmd`** | `%USERPROFILE%\.local\bin` | When you answer yes; that folder is added to your PATH |

If a download for search or the browser fails, setup prints a warning and L.E.O. still starts without it.

### Your data

| Local data | Location |
| --- | --- |
| Accounts, password hashes, chats, settings, model connections, and app usage | `.leo/leo.db` (SQLite) |
| Encryption key for saved L.E.O. credentials | `.leo/secret.key` |
| Each user's provider accounts, router database, and router logs | `.leo/routers/<user-id>/` |
| The agent browser's working files (private, wiped at each start) | `.leo/browser/` |
| CLI sessions, synced models, and CLI usage | `~/.config/leo-cli/` (`LEO_CLI_HOME` overrides it) |
| CLI device token and encryption key | OS keychain, with an owner-only local file fallback |

Back up the whole `.leo/` folder with L.E.O. stopped, and keep it private; Git ignores it. `./start.sh
/path/to/private-data` keeps the data somewhere else. Data stays on the machine running L.E.O.; prompts still go to
the model providers and tools you choose. Use a local model endpoint to keep inference local too.

### Installer options

`install.sh` (macOS, Linux, inside WSL):

| Option | Effect |
| --- | --- |
| `--dir PATH` | Install somewhere other than `~/L.E.O` (or set `LEO_DIR`) |
| `--yes` | Answer yes to every question: sudo installs, PATH, and starting L.E.O. |
| `--start` · `--no-start` | Start L.E.O. at the end without asking · do not start or ask |
| `--detect` | Print the detected system and exit, for example `macos arm64 macOS 27.2 (Apple silicon)` |
| `LEO_BRANCH` | Install another branch, to try a change before it reaches `main` |

Pass options after `bash -s --`, for example `curl -fsSL …/install.sh | bash -s -- --yes --no-start`. In a clone,
run `./install.sh --help`.

`install.ps1` (Windows) reads environment variables; set them in the same PowerShell window first:

| Variable | Effect |
| --- | --- |
| `$env:LEO_DISTRO = 'Debian'` | Use this WSL distribution instead of your default one |
| `$env:LEO_WINDOWS_CLI = '1'` or `'0'` | Set up, or skip, `leocode` and `leo-start` for cmd without asking |
| `$env:LEO_BRANCH = 'name'` | Install another branch |

### Uninstall

**macOS and Linux** (and inside Ubuntu on Windows). This deletes your chats and settings in `~/L.E.O/.leo` too, so
copy that folder first if you want to keep them:

```bash
uv tool uninstall leo-cli     # removes leocode (no uv of your own? use ~/L.E.O/.tools/bin/uv instead)
rm -rf ~/L.E.O                # removes L.E.O., its downloaded tools, and its data
rm -rf ~/.config/leo-cli      # optional: leocode's sessions and settings
```

**Windows**, in PowerShell, then the lines above in Ubuntu:

```powershell
uv tool uninstall leo-cli; Remove-Item "$HOME\.local\bin\leo-start.cmd"
```

WSL, Ubuntu, uv, and Git for Windows stay installed; remove them from **Settings → Apps** if you no longer want them.

### Troubleshooting

| You see | Do this |
| --- | --- |
| `Missing uv` or "Node.js is too old" from an older copy | Run `./install.sh` in `~/L.E.O`. Current versions of `./start.sh` and `./setup.sh` do this by themselves |
| `leocode: command not found` | Open a new terminal. Still missing? Use `~/L.E.O/leocode`, or run `uv tool update-shell` |
| `'leocode' is not recognized` (Windows) | Open a new window; if needed, run the install again and answer **Y** to cmd and PowerShell. [Why](docs/windows.md#why-leocode-is-not-found-in-cmd) |
| `Port 8000 is already in use` | L.E.O. may already be running. Or start on another port: `LEO_PORT=8001 ./start.sh` |
| `Agent browser: off (…)` | The text in brackets says why. On Linux, it is usually the system libraries: run the install again and accept them |
| `L.E.O. needs WSL2` | In PowerShell: `wsl --set-version Ubuntu 2` (the name `wsl -l -v` shows), then install again |
| `wsl --install` mentions virtualization | Turn on Intel VT-x or AMD-V (SVM) in the PC's BIOS/UEFI settings |
| The installer says to use PowerShell | You ran it in Git Bash or MSYS on Windows; use the PowerShell command instead |
| macOS opened a *Command Line Tools* window | Finish that install (it provides git), then run the command again |

More: [Windows troubleshooting](docs/windows.md#troubleshooting) · [configuration and operations](docs/configuration.md).

<details>
<summary><b>Install by hand instead</b></summary>

Install [Node.js 24 LTS](https://nodejs.org/) and [uv](https://docs.astral.sh/uv/getting-started/installation/)
yourself, then:

```bash
git clone https://github.com/albertleooonardi/L.E.O.git
cd L.E.O
./start.sh
```

The first `./start.sh` runs `./setup.sh`, which installs the rest. After a `git pull`, run `./setup.sh` again. On
Linux and WSL2, install the agent browser's system libraries once after setup:
`cd ~/L.E.O && sudo env "PATH=$PATH" deploy/browser/node_modules/.bin/playwright install-deps chromium`.

</details>

### Docker Compose — host on your server

The Docker version is for self-hosting, multiple accounts, and optional server sandboxes.
You need Docker with Compose. From a checkout:

```bash
cp .env.example .env
# Edit .env and replace LEO_DB_PASSWORD with a strong password.
docker compose up --build -d
```

Open **[localhost:8000](http://localhost:8000)** on that machine, create your L.E.O. account, then connect a provider in
**Settings → Models**. You choose your L.E.O. password during account creation; there is no shared login password.
The database password in `.env` is separate.

```bash
docker compose ps                    # inspect service status
docker compose logs --tail=100 api worker sandboxd
docker compose down                  # stop the stack
```

Compose provides the API, background worker, PostgreSQL, SearXNG, and sandbox service. Web search works with no
setup: Chat uses the bundled SearXNG until you enter another address. Suggested connectors work here too.
Each user's 9Router is created on demand.

**Agent browser on a server (optional).** It runs in its own container with no direct internet access; its only way
out is a proxy that opens public addresses only, and it shares no network with the API or worker, which reach it
through a relay. Turn it on in `.env`:

```dotenv
COMPOSE_FILE=compose.yaml:compose.browser.yaml
# The output of: openssl rand -hex 32 (32 to 128 letters, digits, "-" or "_")
LEO_BROWSER_SECRET=
```

Paste the secret after `=` on its own line; a comment after it would become part of the value. Then run
`docker compose up --build -d` again. Every user's agent browses from the server's IP address, and the
browser image is about 1.3 GB; memory and CPU limits are set with `LEO_BROWSER_MEMORY` and `LEO_BROWSER_CPUS`. See [server hosting](docs/self-hosting.md) for limits and known gaps.

Persistent data uses Docker volumes; see [configuration and backups](docs/configuration.md).
The default ports bind to loopback. For a public domain, configure the exact host/origin, `LEO_API_TOKEN`,
`LEO_PUBLIC_URL`, and an HTTPS reverse proxy using the [server hosting guide](docs/self-hosting.md).
Accounts and databases stay on your server; the local and Docker setups use separate stores by default.

## Connect models

**Settings → Models → Connect provider** is the starting point for all connections.

| Connection | What you do | Where requests go |
| --- | --- | --- |
| **Sign in** | Choose a supported account and complete browser or device-code sign-in. | Your user's 9Router → provider |
| **API key** | Choose a provider, enter its key, then choose models from the catalog. | Your user's 9Router → provider |
| **Local or custom server** | Enter the endpoint and model ID; add a key if required. | Directly to that endpoint |

After connecting, use **Choose models** to enable the models L.E.O. may use. OpenRouter starts with **Free only**
selected. Use **Edit** to adjust a model's tier, skills, or price. Paid models also require
**Settings → Routing → Allow paid API usage**.

Supported account options include ChatGPT (Codex), GitHub Copilot, Kiro, Kimi, Kilo Code, Qoder, Grok CLI, and
Z.ai GLM Coding. API-key options include OpenRouter, Gemini, OpenAI, Anthropic, DeepSeek, Groq, Mistral, xAI, and Cohere.
Account availability and provider restrictions apply; see the [connection reference](docs/configuration.md#configuration-reference).

### Where is 9Router running?

**Personal install:** L.E.O. starts one loopback-only Node process per user on a saved available port. Its database is
under `.leo/routers/<user-id>/db/`, its address is recorded in `endpoint.json`, and diagnostics go to `router.log`.
The app restores these processes on restart. There is no separate router password to enter in the normal connection flow.

In the managed Compose setup, **each user has a separate Docker container**, named `leo-router-<user-id>`.
It listens on port **20128 inside Docker**, on the `leo-routers` network. Its port is not published to your computer,
so `http://localhost:20128/dashboard` is not the managed router's dashboard URL.

```bash
docker ps --filter name=leo-router --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
# Replace USER_ID with the ID from the container name shown above:
docker logs --tail=100 leo-router-USER_ID
```

In Models settings, **Refresh** checks connectivity. Then send a short message and inspect **Usage** to verify that a
model request completed. A healthy router can still encounter an upstream rate limit or an expired provider sign-in.
If the router is unavailable, check the local `router.log`, or Docker and `sandboxd` logs for a hosted install.

Existing direct providers can use **Move to 9Router** while preserving model settings and usage history. Local and
custom endpoints remain available. See [provider setup and credentials](docs/configuration.md).

## Search, browser, and connectors

**Web search.** Chat searches your SearXNG only when a request needs current information (or when you turn on 🌐
**Search** for one message), reads the top pages, and cites them as [n]. The search itself costs no model tokens; the
pages it reads do. To use your own SearXNG, enter its address under **Settings → Web search**.

**The agent browser.** The built-in **Browser** connector gives models a real headless Chromium. Each chat run, and
each `leocode` process, gets its own private browser session: a chat's closes when its run ends (it survives waiting
for your approval), and a `leocode` one after 15 minutes without use.

| Tools | Starts at |
| --- | --- |
| Look: open a page, go back, snapshot, screenshot, tabs, wait, console and network logs | **Allow** |
| Act: click, type, fill forms, select, drag, press keys, run JavaScript in the page | **Ask** |
| Running code on your computer, uploading your files, drag-and-drop of files | **Blocked** (not offered at all) |

Its traffic goes through L.E.O.'s egress proxy, which opens public addresses only: it refuses `localhost`, this
computer's own addresses, private networks, and link-local addresses. The browser's endpoint needs a secret:
`./start.sh` makes a new one at every start, and Docker uses the fixed `LEO_BROWSER_SECRET` from `.env`. Known gaps (a
LAN device reached through the router's public address, routed subnets on another /64, a cloud server's own public IP)
are listed in [configuration](docs/configuration.md#personal-installation).

**Connectors.** Any remote MCP server can be added by URL. **Suggested** lists five that need no account (Context7,
DeepWiki, Microsoft Learn, Cloudflare Docs, Hugging Face) and nine that sign in with your account (Notion, Linear,
Sentry, Atlassian, Vercel, Supabase, Stripe, Canva, Figma), marked **not tested yet** until verified with a real account.

## L.E.O.C.O.D.E

The same engine, working in your project folder. Sign in to your L.E.O. server, sync models, and describe a task.

```bash
# The installer sets this command up; ./setup.sh does too.
cd my-project
leocode
```

On Windows, the installer can set up `leocode` for cmd and PowerShell as well as for Ubuntu; see
[Install on Windows](#install-on-windows).

Or install the npm launcher with `npm install -g leo-orchestrator`.

```bash
leocode -p "Fix the failing tests"    # one task
leocode --worktree                   # a separate Git worktree
leocode resume                       # continue the last session
```

![The compact L.E.O.C.O.D.E welcome screen](docs/screenshots/cli-welcome.png)

| Command | Purpose |
| --- | --- |
| `/models` · `/models add` | Inspect or connect models; filter with `/models <search>`. |
| `/tree` | Inspect delegation, roles, and task status. |
| `/usage` · `/cost` | See model usage and session cost. |
| `/context` | Inspect context usage. |
| `/theme` | Choose a theme, including terminal colors and monochrome. |
| `/help` | Find commands and keyboard controls. |

The CLI asks before edits and commands by default. It works with your local permissions; it is not a sandbox.
For 9Router models, requests pass through L.E.O. using the CLI device token, while upstream keys stay on the server.
Local/custom models and older direct connections use their configured endpoints. Transcripts stay on your computer;
usage totals sync to the server. Chat connectors, including the built-in Browser, are available to `leocode` too.

**[Read the CLI guide →](leo-cli/README.md)** for sign-in, approvals, `@file` attachments, skills, MCP, and shortcuts.

## How it works

L.E.O. runs your models like a small software house. Nobody does everything: a lead plans and reviews, developers
write the code and run the tests, and the cheapest person who can do a job well gets it. Each person keeps their own
desk for the whole task, so they don't lose what they were working on.

| In a software house | In L.E.O. | Model it gets |
| --- | --- | --- |
| Front desk: reads the request, decides who handles it | **HEAD** — rules, no model call | none (no tokens spent) |
| Lead engineer: plans, splits the work, reviews, answers | **Root** agent | your strongest model that can call tools |
| Team lead, for a part too big for one developer | **Manager** agent (3-level trees only) | a middle-strength model |
| Developer: edits files, runs commands and tests | **Worker** agent | the cheapest model strong enough for that part |
| Code reviewer | **Reviewer** (Chat's Reviewed pipeline) | a strong model that did not write the answer |

### One model per agent

Each agent is routed **once**, on its first step, and keeps that model for every later step, like a developer who stays
on their own task. It moves to another model only in three cases:

1. **A new agent starts.** A new child gets its own routing at its level's strength.
2. **Its work is rejected twice.** For the last attempt, the next stronger model takes over the same conversation.
3. **Its model fails** (rate limit, outage). The next model answers that step. The agent keeps the new model only if it
   is as strong, not paid where the old one was free, and not replacing a model you chose in Settings. Otherwise the
   fallback covers that one step, and the agent goes back to its model.

Every switch shows as a warning in the run, and the models each agent used are saved with the run, so a resumed run
keeps them.

**Why it matters:** an agent's conversation only grows, so a model that stays put can reuse the part it has already
read. Providers call this prompt caching and charge much less for cached input. L.E.O. marks Anthropic calls for
caching; OpenAI-style APIs cache on their own. Cached tokens are counted per run, so you can see the saving.

```mermaid
flowchart TB
    Task["Your task"] --> Head["HEAD<br/>skill + difficulty, no tokens"]
    Head --> Root["Root · strong model, kept for the whole task<br/>plan · delegate · review"]
    Root -->|"part of the work"| Worker1["Worker · cheaper model, kept<br/>edit · run tests"]
    Root -->|"small part"| Worker2["Worker · cheapest model, kept"]
    Worker1 -. "report + what the engine saw it do" .-> Root
    Worker2 -. "report + evidence" .-> Root
    Root -->|"rejected twice"| Up["Same conversation,<br/>next stronger model, one try"]
    Root --> Answer["Answer + Not finished list"]
```

### Route → execute → check (Chat)

```mermaid
flowchart LR
    Task["Your request"] --> Head["HEAD<br/>rules: skill + difficulty"]
    Head --> Mode{"Pipeline"}
    Mode --> Quick["Quick<br/>generate + static checks"]
    Mode --> Reviewed["Reviewed<br/>generate + review + repair"]
    Mode --> Deep["Deep<br/>plan + dependent tasks + synthesis"]
    Quick & Reviewed & Deep --> Calls["Guarded model calls<br/>budgets · fallback · checkpoints"]
    Calls --> Router["9Router<br/>managed providers"]
    Calls --> Direct["Local / custom endpoints"]
```

HEAD classifies requests without spending model tokens. The engine ranks eligible models using saved capabilities,
tier, skill, cost, and preferences, then tries alternatives when a request fails. You can inspect the route and usage.

**Deep mode** accepts one to three tasks with dependencies only on earlier tasks, forming a bounded directed acyclic
graph (DAG). Task classification and ranking are deterministic for a given configuration. Model-generated plans,
answers, and reviews are not. Model tiers are editable metadata heuristics, not benchmarked intelligence scores.

### TSATM — the rules of the tree (L.E.O.C.O.D.E)

- **Your models set the depth.** With strong, standard, and light models you get root → manager → worker. With one
  strength, the root works alone, which is the same as a single agent.
- **Roles are enforced by tools, not by asking nicely.** The root and managers only get read tools plus `delegate` and
  `review_work`, so they cannot edit files or run commands. Only workers change things.
- **Review on evidence.** With each report, the parent also sees what the engine recorded: files written, and commands
  with their exit codes and output.
- **Bounded.** At most 12 agents below the root and 3 workers at once; one shared budget of calls, tokens, cost, and
  time; checkpoints, so an interrupted run resumes without repeating calls.

The server/web agent uses a flat lead-and-subagent structure with the same one-model-per-agent rule.

### Tools around the models

```mermaid
flowchart LR
    Models["Your models"] --> Search["Web search<br/>SearXNG"]
    Models --> Browser["Agent browser<br/>headless Chromium"]
    Models --> MCP["Connectors<br/>remote MCP servers"]
    Browser --> Proxy["Egress proxy<br/>public addresses only"]
    Proxy --> Web["The public web"]
```

**[Explore the architecture and algorithms →](docs/architecture.md)**

## Benchmark details: leocode against Codex and Hermes

The full record behind the [Benchmarks](#benchmarks) summary above, with Hermes Agent and what the run fixed.

Four coding tasks, each given as the same plain prompt to every agent (no prompt mentions agents, trees, or L.E.O.).
Each agent works alone in its own fresh folder. Afterwards, hidden tests the agent never saw decide pass or fail.

![Results: leocode tree and flat against Codex CLI and Hermes Agent on four tasks](docs/screenshots/agents-compare.png)

| Task | leocode · tree | leocode · flat | Codex CLI | Hermes Agent |
| --- | --- | --- | --- | --- |
| `fix` | **passed** · 65 s · 100k (53k cached) | **passed** · 65 s · 105k (61k cached) | **passed** · 44 s · 181k (168k cached) | failed · 1205 s · tokens not reported |
| `build` | **passed** · 107 s · 95k (51k cached) | **passed** · 89 s · 76k (36k cached) | **passed** · 108 s · 180k (154k cached) | no result yet |
| `long` | **passed** · 175 s · 133k (77k cached) | **passed** · 220 s · 189k (106k cached) | failed · 201 s · 281k (257k cached) | no result yet |
| `deck` | failed · 236 s · 97k (49k cached) | **passed** · 195 s · 74k (36k cached) | **passed** · 289 s · 435k (400k cached) | no result yet |

Hermes's `build`, `long`, and `deck` runs were still going when this was published.

![The "All About Cookies" deck task: first slide from each agent](docs/screenshots/agents-deck.jpg)

**Who used what.** leocode and [Codex CLI](https://github.com/openai/codex) both used **gpt-5.6-sol** through the same
ChatGPT sign-in, so that comparison is model-for-model. [Hermes Agent](https://github.com/NousResearch/hermes-agent) used
`stepfun/step-3.7-flash:free`, the only free model with tool support on its Nous Portal account, so its row shows what
the free tier gives, not a same-model comparison. Token counts are input + output as each tool reports them; cached input
is part of input.

**What this shows, honestly:**

- **leocode flat passed all four tasks; Codex passed three.** On `long` (add login to an API, document it, keep the
  tests passing), both leocode modes passed and Codex failed its hidden tests.
- **leocode used about half of Codex's tokens or less** on every task both finished, on the same model.
- **leocode tree failed `deck`:** its page works (7 slides, buttons, arrow keys) but every slide is blank, because the
  slide area collapsed to 2 pixels. The first checker missed this; the screenshots caught it, and the checker now
  fails any slide without visible large text.
- Codex was faster on the smallest task (`fix`: 44 s against 65 s).
- On this account only one model was available, so the tree had a single level: the root did the work itself, and
  tree vs flat here measures the same model with different instructions. The tree's real claim, cheap models doing the
  volume under a strong reviewer, needs an account with several strengths; that run is on the list below.
- One run per task. Single runs vary; treat a few seconds or a few thousand tokens of difference as noise.

**[See every run: input, process, output →](docs/qa/agents-comparison-2026-12-03.md)** The prompt, each step the
agent took (its model, commands, and exit codes), its final message, the code it changed, and the hidden-test result.

**What the benchmark found in leocode, and what changed:**

| Found | Fixed |
| --- | --- |
| A model call had a 120-second limit for the whole call, so writing one large file was cut off mid-stream. | The limit now counts silence, not length (`8757384`). |
| `build`'s hidden test failed correct apps that create their tables at startup. | The hidden test runs app startup. |
| `long`'s prompt asked for "sub-agents", which favored leocode. | The prompt names no agent features. |
| The deck checker passed a deck whose slides were all blank. | It now checks that large text is painted on every slide. |
| OpenCode edited files in the folder it was launched from instead of its run folder. | Each agent gets its run folder as `PWD`; OpenCode was dropped from this round. |

## Verification

Latest recorded audit: **11 November 2026**; search, browser, and connectors checked **27–29 November 2026**; the
one-command install checked on macOS, Linux, and Windows **29 November 2026**; coding agents and chat compared
**3–4 December 2026** (see [Benchmarks](#benchmarks)).

| Area | Observed result |
| --- | --- |
| Automated suite | **660 passed** (3 December 2026), 64 optional tests skipped (live Docker sandbox, live browser, and live Docker browser checks). |
| One-command install, macOS | Apple silicon, from an empty home folder with no uv or Node.js on PATH: downloaded both into `.tools`, installed everything, and the app answered. Plain `./start.sh` in a fresh clone does the same. |
| One-command install, Linux | Ubuntu 24.04 (arm64, Docker), starting without git or curl: installed them and the browser's libraries with sudo; Chromium had no missing libraries; `leocode` was on PATH in a new shell; the app, search, and browser started. |
| One-command install, Windows | Windows Server 2025 on GitHub Actions: `install.ps1` parses under PowerShell 5.1 and 7; on WSL1 both installers stop with the WSL2 command before downloading; `leocode --version` and `leo-start` run from cmd. WSL2 itself is not available there. |
| Agent browser safety | Opt-in live test: **26 passed** on macOS. It opens public pages and refuses this computer, its other addresses, private networks, local files, and redirects to them. |
| Agent browser in Docker | Opt-in live test: **10 passed** on Docker Desktop (macOS); Linux Docker Engine is not verified yet. Public pages load; the Docker host, other containers, `127.0.0.1`, cloud metadata, and private ranges are refused; the browser's container cannot connect to the API or the worker (the gateway check only proves anything on Linux, where something listens there); blocked tools are absent; a wrong secret gets 404; the secret stays out of the logs. |
| Fresh clone | Setup installed search and the browser; Test search returned results; the Browser opened example.com and was refused `127.0.0.1:8000`. |
| Live 9Router calls | Native tool calls passed for Codex, Grok, and three OpenRouter models. |
| Live TSATM | Root → manager → worker completed across three tiers; all 8 structural checks passed. |
| Generated code | 6 worker tests and 2 independent acceptance tests passed. |
| Failure cascade | Gemma was rate-limited; Nemotron took over and returned `QA_OK`. |
| Budget resume | Completed on call 15 after one extension, with no repeated worker calls. |
| `leocode` against Codex CLI | Same model (gpt-5.6-sol), four tasks with hidden tests: `leocode` passed 7 of 8 runs, Codex 3 of 4, with 45–83% fewer tokens for the better `leocode` arm. |
| Long model calls | A 7-slide page needs one call of about 190–230 s and 10–13K output tokens. A fixed 120 s call limit cut it off; an idle timeout and a higher output limit fixed it. |
| Prompt caching | Cached input is now recorded in the usage ledger: 36–61% of `leocode`'s tokens on gpt-5.6-sol. |

What is still open is listed under [Not done yet](#not-done-yet).

[Full QA report](docs/qa/algorithm-verification-2026-11-11.md) ·
[Personal-install verification](docs/qa/personal-install-2026-11-11.md) ·
[Search, browser, and connectors check](docs/qa/personal-install-extras-2026-11-27.md) ·
[Machine-readable evidence](docs/qa/algorithm-verification-2026-11-11.json) ·
[Historical benchmarks](docs/benchmarks.md)

## Project status

L.E.O. is under active development. Chat, the CLI, managed model connections, research, the agent browser, usage
tracking, and checkpoint recovery have test coverage. Live verification is a sample of those flows, not a guarantee for
every provider or task.

### Not done yet

What is still open, found by the audits and the benchmark above:

**Prove the software house works**

- [ ] Benchmark a **multi-level tree** (strong + standard + light models) against one strong model on the same tasks,
      with several runs per task. The runs above had one model, so the tree never delegated.
- [ ] Make the tree beat the flat agent consistently: fix the failed first `deck` run and the extra tokens on `build`.
- [ ] Show cost per passed task with paid models, where prompt caching and cheap workers change the bill.
- [ ] Measure coordination overhead: how many extra tokens the root's planning and reviewing cost on small tasks.

**Routing and the one-model-per-agent rule**

- [ ] Enforce reviewer independence: a pinned reviewer can still review its own answer.
- [ ] Rank fallbacks correctly: an insufficient light specialist can outrank a stronger fallback model.
- [ ] With a single connection, one failed call puts that model on cooldown and the next run fails at once.
- [ ] Usage parsing edge cases: a late `message_delta` can overwrite input tokens; LiteLLM-style usage can count
      cached tokens twice; `mark_for_cache` changes the caller's message list.
- [ ] Reconcile saved model profiles with discovery metadata and verified tool support.

**Running it**

- [ ] Add database migrations before shared deployments.
- [ ] Verify WSL2 on a real Windows PC (install, restart, first Ubuntu launch) and the nine sign-in connectors.
- [ ] Verify the Docker agent browser on Linux Docker Engine.

## Development

```bash
make install                         # ./install.sh --no-start: detect the system, add missing tools, then set up
make setup                           # ./setup.sh only: dependencies, router, search, browser, app build, and CLI
make check                           # backend/CLI tests + frontend type check
make build                           # frontend production build
```

```bash
# Optional live checks (they download or contact public sites):
LEO_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_live.py -v
# The agent browser in Docker (builds the images; needs a running Docker):
LEO_DOCKER_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_docker.py -v
# Reproduce the routing policy audit; currently exits 1 for the two known defects.
uv run python -m benchmarks.algorithm_qa --output /tmp/leo-policy-qa
```

Regular tests use mocks and do not call live model providers. Optional network checks consume provider quota;
see the [QA reproduction guide](docs/qa/algorithm-verification-2026-11-11.md#reproduction-and-artifacts).
API documentation is available at `/api/docs` while the server is running.

## Documentation

| Guide | Contents |
| --- | --- |
| [Windows guide](docs/windows.md) | The one-command install, WSL2 from a fresh PC, `leocode` and `leo-start` in cmd, and troubleshooting. |
| [CLI handbook](leo-cli/README.md) | Installation, sign-in, commands, approvals, skills, and MCP. |
| [Configuration and operations](docs/configuration.md) | Accounts, providers, search, the agent browser, connectors, limits, MCP, security, and backups. |
| [Server hosting](docs/self-hosting.md) | Docker setup, the optional agent browser, HTTPS, persistent volumes, backups, and updates. |
| [Architecture and algorithms](docs/architecture.md) | HEAD, ranking, dependency plans, TSATM, durability, stack, and source map. |
| [Agents comparison](docs/qa/agents-comparison-2026-12-03.md) | leocode against Codex and Hermes: every run, input → process → output. |
| [Algorithm QA](docs/qa/algorithm-verification-2026-11-11.md) | Live evidence, known defects, scope, and reproduction. |
| [Benchmarks](docs/benchmarks.md) | Earlier comparisons, methodology, and benchmark commands. |
| [Screenshot gallery](docs/gallery.md) | Chat, settings, connectors, usage, and terminal examples with context. |
| [Product requirements](spec-driven.md) | Product scope and requirements. |

**Using L.E.O. with another agent?** The stdio MCP server provides `leo_ask`, `leo_route`, `leo_usage`, and `leo_models`.
See [MCP setup](docs/configuration.md#configuration-reference).

---

**License:** [MIT](LICENSE). You may use, modify, and redistribute L.E.O., including commercially, under that license.
Dependencies and connected providers retain their own licenses and terms; see [third-party notices](THIRD_PARTY.md).
