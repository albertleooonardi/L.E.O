# Use L.E.O. on Windows

[← README](../README.md) · [Configuration](configuration.md) · [Server hosting](self-hosting.md)

L.E.O. runs on Windows through **WSL2**, the Linux that Windows can run for you. The app, its web search and its
agent browser live inside Ubuntu on your PC; you open the website in your normal Windows browser. This page takes
you from nothing installed to a working L.E.O.

> [!NOTE]
> These steps follow the macOS/Linux setup, which is tested. They have not yet been run end to end on a Windows PC.
> If a step fails, the [troubleshooting](#troubleshooting) section covers the likely causes.

## What you need

- Windows 11, or Windows 10 version 22H2 or newer.
- About 3 GB of free disk space (the app, search, and the agent browser).
- An internet connection for the first setup, and for the AI models you connect.

## Quick install: one command

Open **PowerShell** (a normal window, not as administrator) and run:

```powershell
irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
```

It checks your Windows version and whether WSL2 has a Linux yet:

- **No Linux yet:** it installs WSL2 with Ubuntu (Windows asks for administrator permission). Restart if Windows
  asks, open **Ubuntu** from the Start menu once to choose a Linux username and password, then run the same command
  again.
- **Linux is on WSL1:** it offers to convert it to WSL2 (your files are kept). L.E.O. needs WSL2.
- **Linux is there:** it asks whether to set up `leocode` and `leo-start` for cmd and PowerShell (say yes; see
  [below](#why-leocode-is-not-found-in-cmd)), then runs L.E.O.'s installer inside Linux. That installer adds git, uv
  and Node.js 24 if they are missing, installs L.E.O. in `~/L.E.O`, offers to install the agent browser's system
  libraries (it asks for your Ubuntu password), and offers to start L.E.O. Then open **http://localhost:8000** in
  your Windows browser.

After that, in a **new** cmd or PowerShell window:

```bat
leo-start
```

and, in a second window, in your project folder:

```bat
cd C:\path\to\your-project
leocode
```

### Why `leocode` is not found in cmd

L.E.O. itself runs inside Linux (WSL2), and so does everything installed there, including the `leocode` that
L.E.O.'s Linux installer sets up. cmd and PowerShell only see Windows programs, so typing `leocode` there gives "is
not recognized" even though it works in Ubuntu. There are two `leocode`s you can use:

| Where you type `leocode` | Which one | Set up by |
| --- | --- | --- |
| cmd or PowerShell | `leocode` for Windows: works on folders like `C:\Users\you\project`, runs the agent's commands in Git Bash | the quick install, when you answer yes; or by hand: [Prefer `leocode` in PowerShell?](#prefer-leocode-in-powershell) |
| the Ubuntu terminal | `leocode` for Linux: works on folders like `~/project` | always |

Both sign in to the same L.E.O. at `http://localhost:8000`, so L.E.O. must be running (`leo-start`, or
`./start.sh` in Ubuntu). `leo-start` is a small Windows command that runs `cd ~/L.E.O && ./start.sh` inside WSL
for you, so you don't need to open Ubuntu to start L.E.O. If either command is still not found, open a **new**
window: Windows only reads the updated PATH in windows opened after the install.

To use a distribution other than your default one, run `$env:LEO_DISTRO = 'Debian'` first. To set up (`'1'`) or
skip (`'0'`) the Windows commands without being asked, set `$env:LEO_WINDOWS_CLI`. If the quick install
stops, the steps below do the same by hand, one at a time; then continue with [First use](#4-first-use).

## 1. Install WSL2 and Ubuntu

Open **PowerShell as administrator** (Start menu → type "PowerShell" → *Run as administrator*) and run:

```powershell
wsl --install
```

Restart the PC when it asks. Ubuntu then opens by itself and asks you to pick a Linux **username and password**.
Remember the password: Ubuntu asks for it when you install system packages (`sudo`).

From now on, "the Ubuntu terminal" means: Start menu → **Ubuntu**, or a new Ubuntu tab in Windows Terminal.

## 2. Install the tools L.E.O. needs

Run these in the Ubuntu terminal, one at a time.

Basic tools:

```bash
sudo apt update && sudo apt install -y git curl
```

**uv** (installs Python and L.E.O.'s Python parts):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Node.js 24** through nvm (builds the website and runs the model router and agent browser):

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
```

Close the Ubuntu terminal and open a new one, so the new commands are found, then:

```bash
nvm install 24
```

Check that everything answers:

```bash
git --version && uv --version && node --version
```

`node --version` should print `v24.…`.

## 3. Get L.E.O. and run it

Keep L.E.O. in your Ubuntu home folder (not under `/mnt/c/...`): Windows drives are much slower from WSL.

```bash
cd ~ && git clone https://github.com/albertleooonardi/L.E.O.git
```

```bash
cd ~/L.E.O && ./setup.sh
```

The first setup takes a few minutes. It installs the app, a pinned web search engine (SearXNG), a pinned headless
browser for the agent, and the `leocode` command.

The agent browser needs a few Linux system libraries. Install them once (this asks for your Ubuntu password):

```bash
cd ~/L.E.O && sudo env "PATH=$PATH" deploy/browser/node_modules/.bin/playwright install-deps chromium
```

Start L.E.O.:

```bash
cd ~/L.E.O && ./start.sh
```

Keep this terminal open: closing it stops L.E.O. When it prints the address, open **http://localhost:8000** in your
Windows browser (Edge, Chrome, Firefox). WSL2 passes `localhost` through to Windows.

## 4. First use

1. **Create your account** on the page that opens. The first account on your copy is yours.
2. **Add a model** in **Settings → Models**: sign in to an account such as GitHub Copilot, or paste an API key
   (OpenRouter has free models). Nothing answers until you add one.
3. Web search works on its own. **Settings → Web search → Test search** confirms it.
4. **Settings → Connectors** shows the built-in **Browser** and a **Suggested** list you can add with one click.

## 5. Use the coding agent (`leocode`)

Open a **second** Ubuntu tab (the first one is running L.E.O.), go to your project, and start it:

```bash
cd ~/my-project && leocode
```

The first time, it opens a device approval page: approve it on the L.E.O. website.
If `leocode` is not found, run `uv tool update-shell`, open a new tab, and try again, or use `~/L.E.O/leocode`.

Your projects work best inside Ubuntu too (`~/my-project`). To edit them with VS Code on Windows, install the
**WSL** extension and run `code .` from the Ubuntu terminal.

### Prefer `leocode` in PowerShell?

The quick install does this for you when you answer yes. By hand: you can run `leocode` natively on Windows while
the app keeps running in Ubuntu. Install [uv for Windows](https://docs.astral.sh/uv/getting-started/installation/)
and [Git for Windows](https://git-scm.com/download/win) (the agent runs its commands in Git Bash), then in PowerShell:

```powershell
uv tool install "git+https://github.com/albertleooonardi/L.E.O#subdirectory=leo-cli"
```

```powershell
leocode
```

It signs in to `http://localhost:8000`, which reaches L.E.O. in Ubuntu. Use Windows Terminal or PowerShell for it;
the Git Bash window is not a full console. See the [CLI guide](../leo-cli/README.md) for more.

## Everyday use

| Task | How |
|---|---|
| Start L.E.O. | cmd or PowerShell → `leo-start`, or Ubuntu terminal → `cd ~/L.E.O && ./start.sh` |
| Stop L.E.O. | **Ctrl+C** in that window |
| Use the coding agent | a second window, in your project folder → `leocode` |
| Update L.E.O. | Stop it, then run the quick install command again |
| Where your data is | `~/L.E.O/.leo/` in Ubuntu (in Windows Explorer: `\\wsl$\Ubuntu\home\<you>\L.E.O\.leo`) |
| Skip search or the browser | `LEO_SEARCH=0 ./start.sh` or `LEO_BROWSER=0 ./start.sh` |

## Run it as a server with Docker instead

To host one L.E.O. for several people from a Windows machine, install
[Docker Desktop](https://www.docker.com/products/docker-desktop/) with its **WSL2 backend**, and turn on its WSL
integration for Ubuntu (Docker Desktop → **Settings → Resources → WSL integration**, switch on **Ubuntu**, then
**Apply & restart**); without it, `docker` is not found in the Ubuntu terminal. Then, in the Ubuntu terminal, check
that `docker compose version` answers, run only the `git clone` line from step 3 and follow
[Server hosting](self-hosting.md). The server doesn't need uv, Node.js, `./setup.sh` or `./start.sh`: Docker runs it.

Docker runs only the server: it does **not** install the `leocode` command, so typing `leocode` gives "not
recognized" (PowerShell) or "command not found" (Ubuntu) until you install it. To use it in PowerShell, follow
[Prefer `leocode` in PowerShell?](#prefer-leocode-in-powershell) above: install uv and Git for Windows, run the
`uv tool install` line, then `uv tool update-shell` and open a new PowerShell window. To use it in Ubuntu, install
[uv](https://docs.astral.sh/uv/getting-started/installation/) there and run the same `uv tool install` line. Either
way it signs in to `http://localhost:8000`, the address Compose publishes; for a server elsewhere, use
`leocode login --server <its URL>`.

## Troubleshooting

- **`wsl --install` says virtualization is off.** Turn on virtualization (Intel VT-x or AMD-V/SVM) in the PC's
  BIOS/UEFI settings, then run it again.
- **"L.E.O. needs WSL2".** Your Linux runs on WSL1, where Node.js 24 cannot run. Convert it in PowerShell with
  `wsl --set-version Ubuntu 2` (use the name `wsl -l -v` shows; your files are kept), then install again. The
  one-command install offers to do this for you.
- **"'leocode' is not recognized" in cmd or PowerShell.** Open a new window first. If it still says so, run the
  quick install again and answer yes to setting up leocode for cmd and PowerShell, or use `leocode` in the Ubuntu
  terminal. See [Why `leocode` is not found in cmd](#why-leocode-is-not-found-in-cmd).
- **"Port 8000 is already in use".** Something else uses it. Start with `LEO_PORT=8001 ./start.sh`, open
  `http://localhost:8001`, and run `leocode --server http://localhost:8001`.
- **The Browser connector's tools fail, or `./start.sh` prints "Agent browser: off (...)".** If you skipped it, run
  the `install-deps` command from step 3: Chromium can't start without those libraries. For other reasons, read the
  text in brackets. Everything else in L.E.O. still works without the browser.
- **`http://localhost:8000` doesn't open in Windows.** Make sure `./start.sh` is still running. If it is, restart WSL
  from PowerShell with `wsl --shutdown`, open Ubuntu again, and start L.E.O. again.
- **Ubuntu uses too much memory.** Limit WSL2 with a `.wslconfig` file in your Windows user folder, for example
  `[wsl2]` then `memory=6GB` on the next line, then run `wsl --shutdown`.
- **Commands are very slow.** Check that L.E.O. and your projects are in `~` inside Ubuntu, not under `/mnt/c/`.
