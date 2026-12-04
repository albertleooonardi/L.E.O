"""On-demand personal-install services. Docker keeps managing its own services."""
import asyncio
import os
import secrets
import sys
from pathlib import Path

import httpx

from .mcp_client import MCPClient, MCPError


class ExtraError(RuntimeError):
    pass


class Extras:
    def __init__(self, root: Path, data_dir: Path, search_port=None, browser_port=None, proxy_port=None, runner=None):
        self.root, self.data_dir = Path(root), Path(data_dir)
        self.ports = {"search": search_port, "browser": browser_port, "proxy": proxy_port}
        self.runner = runner
        self.locks = {name: asyncio.Lock() for name in ("search", "browser")}
        self.processes = {}
        self.urls = {}
        self.errors = {}
        self.installing = set()

    def offers(self, name):
        return name in ("search", "browser") and self.ports[name] is not None

    @property
    def planned_search_url(self):
        return f"http://127.0.0.1:{self.ports['search']}" if self.offers("search") else ""

    def status(self):
        return {name: {"state": "installing" if name in self.installing else "ready" if name in self.urls else
                       "failed" if name in self.errors else "missing",
                       "message": self.errors.get(name) or ("Ready" if name in self.urls else
                       "Downloading…" if name in self.installing else "Downloads the first time it is used")}
                for name in ("search", "browser") if self.offers(name)}

    async def _command(self, *args, env=None):
        if self.runner:
            return await self.runner(*args, env=env)
        process = await asyncio.create_subprocess_exec(*map(str, args), cwd=self.root, env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await process.communicate()
        return process.returncode, output.decode(errors="replace")[-1200:]

    async def _start(self, name, *args, env=None):
        if self.runner:
            return await self.runner(*args, env=env)
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        log = open(self.data_dir / f"{name}.log", "ab")
        try:
            process = await asyncio.create_subprocess_exec(*map(str, args), cwd=self.root, env=env,
                stdout=log, stderr=asyncio.subprocess.STDOUT)
        finally:
            log.close()
        self.processes[name] = process
        return process

    async def _ready(self, name, url):
        if self.runner:
            return
        for _ in range(30):
            if any(p.returncode is not None for p in self.processes.values()):
                break
            try:
                if name == "search":
                    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                        response = await client.get(url + "/config")
                        if response.is_success and "engines" in response.json():
                            return
                else:
                    async with MCPClient(url, None).session():
                        return
            except (httpx.HTTPError, MCPError, ValueError, OSError, RuntimeError):
                pass
            await asyncio.sleep(1)
        raise ExtraError(f"{name.capitalize()} installed, but did not start; see {self.data_dir / (name + '.log')}")

    async def ensure(self, name):
        if not self.offers(name):
            raise ExtraError(f"{name.capitalize()} is turned off")
        async with self.locks[name]:
            if name in self.urls and not self.runner:
                process = self.processes.get(name)
                if not process or process.returncode is not None:
                    self.urls.pop(name, None)
                    self._stop_processes(name)
            if name in self.urls:
                return self.urls[name]
            self.installing.add(name)
            self.errors.pop(name, None)
            try:
                env = os.environ.copy()
                for path in (self.root / ".tools/node/bin", self.root / ".tools/bin"):
                    if path.is_dir():
                        env["PATH"] = str(path) + os.pathsep + env.get("PATH", "")
                if name == "search":
                    code, output = await self._command(self.root / "deploy/searxng/install.sh", env=env)
                    python = self.root / "deploy/searxng/runtime/venv/bin/python"
                    marker = python.parent / ".leo-installed"
                    if code or not marker.is_file() or not python.is_file():
                        raise ExtraError("Web search could not be downloaded: " + (output.strip().splitlines()[-1] if output.strip() else "installer did not complete"))
                    env.update(SEARXNG_SETTINGS_PATH=str(self.root / "deploy/searxng/settings.yml"),
                               SEARXNG_SECRET=secrets.token_hex(24), SEARXNG_PORT=str(self.ports[name]),
                               SEARXNG_BIND_ADDRESS="127.0.0.1", PYTHONPATH=str(self.root / "deploy/searxng/runtime/src"))
                    url = self.planned_search_url
                    await self._start(name, python, "-m", "searx.webapp", env=env)
                else:
                    code, output = await self._command(self.root / "deploy/browser/install.sh", env=env)
                    if code or not (self.root / "deploy/browser/node_modules/@playwright/mcp/cli.js").is_file():
                        raise ExtraError("Agent browser could not be downloaded: " + (output.strip().splitlines()[-1] if output.strip() else "installer did not complete"))
                    code, output = await self._command("node", self.root / "deploy/browser/server.js", "--check",
                        env={**env, "PLAYWRIGHT_BROWSERS_PATH": str(self.root / "deploy/browser/runtime")})
                    if code:
                        raise ExtraError("Agent browser could not be downloaded: " + output.strip()[-300:])
                    secret = secrets.token_hex(32)
                    env.update(LEO_BROWSER_SECRET=secret, LEO_EGRESS_ALLOW="*", LEO_EGRESS_HOST="127.0.0.1",
                               LEO_EGRESS_PORT=str(self.ports["proxy"]))
                    await self._start("browser-proxy", sys.executable, "-m", "backend.egress", env=env)
                    await self._start(name, self.root / "deploy/browser/run.sh", str(self.ports[name]),
                                      str(self.ports["proxy"]), str(self.data_dir / "browser"), env=env)
                    url = f"http://127.0.0.1:{self.ports[name]}/{secret}/mcp"
                await self._ready(name, url)
                self.urls[name] = url
                return url
            except Exception as exc:
                self.errors[name] = str(exc)
                self._stop_processes(name)
                raise ExtraError(str(exc)) from exc
            finally:
                self.installing.discard(name)

    def _stop_processes(self, name):
        for key in (("browser", "browser-proxy") if name == "browser" else (name,)):
            process = self.processes.pop(key, None)
            if process and process.returncode is None:
                process.terminate()

    def stop(self):
        for name in ("browser", "search"):
            self._stop_processes(name)


manager: Extras | None = None


def configure(config):
    global manager
    root = os.getenv("LEO_EXTRAS_DIR")
    manager = Extras(Path(root), config.data_dir,
        int(os.getenv("LEO_SEARCH_PORT", "8888")) if os.getenv("LEO_SEARCH_ON_DEMAND") == "1" else None,
        int(os.getenv("LEO_BROWSER_PORT", "8931")) if os.getenv("LEO_BROWSER_ON_DEMAND") == "1" else None,
        int(os.getenv("LEO_BROWSER_PROXY_PORT", "8932")) if os.getenv("LEO_BROWSER_ON_DEMAND") == "1" else None) if root else None
    if manager and manager.offers("search") and not config.default_search_url:
        config.default_search_url = manager.planned_search_url
    return manager
