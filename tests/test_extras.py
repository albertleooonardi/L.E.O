"""The personal install downloads optional services once, and retries a failed download."""
import asyncio

import pytest

from backend.extras import ExtraError, Extras


def search_files(root):
    python = root / "deploy/searxng/runtime/venv/bin/python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.touch()
    (python.parent / ".leo-installed").touch()


async def test_concurrent_first_search_uses_one_install(tmp_path):
    calls = []

    async def runner(*args, env=None):
        calls.append(args)
        await asyncio.sleep(0)
        return 0, "installed"

    search_files(tmp_path)
    manager = Extras(tmp_path, tmp_path / "data", search_port=8888, runner=runner)
    urls = await asyncio.gather(manager.ensure("search"), manager.ensure("search"))
    assert urls == ["http://127.0.0.1:8888"] * 2
    assert len([args for args in calls if str(args[0]).endswith("install.sh")]) == 1
    assert manager.status()["search"]["state"] == "ready"


async def test_failed_search_download_can_retry(tmp_path):
    calls = 0

    async def runner(*args, env=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            search_files(tmp_path)
        return 0, "offline" if calls == 1 else "installed"

    manager = Extras(tmp_path, tmp_path / "data", search_port=8888, runner=runner)
    with pytest.raises(ExtraError, match="could not be downloaded"):
        await manager.ensure("search")
    assert manager.status()["search"]["state"] == "failed"
    assert await manager.ensure("search") == "http://127.0.0.1:8888"
    assert calls == 3  # Two installer attempts, then the service start.


async def test_unoffered_extra_is_never_downloaded(tmp_path):
    manager = Extras(tmp_path, tmp_path / "data")
    assert manager.status() == {}
    with pytest.raises(ExtraError, match="turned off"):
        await manager.ensure("browser")


async def test_browser_is_listed_without_download_and_starts_on_use(store, monkeypatch):
    from backend import extras
    from backend.connectors import Connectors, ensure_builtin_browser, visible

    class Browser:
        ports = {"browser": 8931}
        calls = 0

        def offers(self, name):
            return name == "browser"

        async def ensure(self, name):
            self.calls += 1
            return "http://127.0.0.1:8931/secret/mcp"

    manager = Browser()
    monkeypatch.setattr(extras, "manager", manager)
    connector = ensure_builtin_browser(store, store.user_id)
    assert connector and visible(connector, store.config) and manager.calls == 0
    assert await Connectors(store).check(connector) == "http://127.0.0.1:8931/secret/mcp"
    assert manager.calls == 1


async def test_search_download_failure_reaches_the_tool(store, tmp_path, monkeypatch):
    from backend import extras, tools
    manager = Extras(tmp_path, tmp_path / "data", search_port=8888,
                     runner=lambda *args, **kwargs: asyncio.sleep(0, result=(0, "offline")))
    monkeypatch.setattr(extras, "manager", manager)
    with pytest.raises(tools.ToolError, match="could not be downloaded"):
        await tools.web_search("hello", manager.planned_search_url)
