"""Read account and key balances on demand or after a rate-limit response."""
import asyncio
import hashlib
import time
from urllib.parse import urlsplit

import httpx

from .allowances import number, observation
from .ninerouter import NineRouter, RouterError
from .providers import allowance_scope

BALANCE_TTL = 300
OPENROUTER_FREE_REQUESTS = 50
CODEX_WINDOWS = {"Session": "5h", "Weekly": "week", "Review session": "review_5h", "Review weekly": "review_week"}


async def balance(connection, key, transport=None):
    if urlsplit(connection["base_url"]).hostname != "openrouter.ai" or not key:
        return {}
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False, transport=transport) as http:
            response = await http.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
            response.raise_for_status()
            fields = response.json()["data"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {}
    return fields if isinstance(fields, dict) else {}


def openrouter_observations(fields, free, as_of):
    cap, remaining = number(fields.get("limit")), number(fields.get("limit_remaining"))
    windows = {"daily": "day", "weekly": "week", "monthly": "month"}
    setting = fields.get("limit_reset")
    window = windows.get(setting, "key") if isinstance(setting, str) else "key"
    used = number(fields.get({"day": "usage_daily", "week": "usage_weekly", "month": "usage_monthly"}.get(window, "usage")))
    rows = []
    if used is not None or cap is not None or remaining is not None:
        rows.append(observation("dollars", window, "provider", limit=cap, left=remaining, used=used, as_of=as_of))
    free_limit = number(fields.get("free_requests_daily_limit"))
    if free and (free_limit is not None or fields.get("is_free_tier") is True):
        rows.append(observation("requests", "day", "counted",
                                limit=OPENROUTER_FREE_REQUESTS if free_limit is None else free_limit,
                                resets_at=as_of - as_of % 86400 + 86400, as_of=as_of))
    return rows


class BalanceReader:
    def __init__(self, store):
        self.store = store
        self.cache = {}

    async def refresh_after_limit(self, uid, connection, transport=None):
        """Recheck the affected balance immediately, even with a warm cache."""
        return await self.refresh(uid, connection=connection, force=True, transport=transport)

    async def refresh(self, uid, *, connection=None, force=False, transport=None):
        if not uid:
            return []
        now = time.time()
        self.cache = {key: entry for key, entry in self.cache.items() if now - entry[0] < BALANCE_TTL}
        models = self.store.list_connections(uid, private=True)
        router = self.store.get_router(uid)
        codex = [model for model in models if router and model["base_url"].startswith(router["url"])
                 and model["model"].startswith("cx/")]
        if connection and connection["id"] not in {c["id"] for c in codex}:
            codex = []

        async def read_codex():
            cache_key = (uid, "codex")
            if cache_key in self.cache and not force:
                return self.cache[cache_key][1]
            self.cache[cache_key] = (now, [])
            try:
                async with asyncio.timeout(5):
                    windows = await NineRouter(router["url"], router["password"]).codex_quota()
            except (RouterError, TimeoutError):
                return []
            self.cache[cache_key] = (now, windows)
            rows = [
                observation("percent", CODEX_WINDOWS[row["window"]], "provider", limit=100, left=row["percent_left"],
                            resets_at=row["reset_at"], as_of=now)
                for row in windows if row["window"] in CODEX_WINDOWS
            ]
            for scope in {allowance_scope(c) for c in codex}:
                self.store.save_allowances(uid, scope, rows)
            return windows

        async def read_key(key, linked):
            cache_key = (uid, hashlib.sha256(key.encode()).digest())
            if cache_key in self.cache and not force:
                fields = self.cache[cache_key][1]
            else:
                self.cache[cache_key] = (now, {})
                fields = await balance(linked[0], key, transport)
                self.cache[cache_key] = (now, fields)
            observed_at = self.cache[cache_key][0]
            for scope, free in {(allowance_scope(c), c["model"].endswith(":free")) for c in linked}:
                self.store.save_allowances(uid, scope, openrouter_observations(fields, free, observed_at))

        async def size_router_free():
            """A 9Router holds the OpenRouter key, so its balance cannot be read. The free tier's daily size is known, though,
            so give each router-routed free model group that limit; its use is then counted from this account's own calls."""
            cache_key = (uid, "router-free")
            if cache_key in self.cache:
                return
            self.cache[cache_key] = (now, [])
            for scope in {allowance_scope(c) for c in routed_free}:
                self.store.save_allowances(uid, scope, [observation("requests", "day", "counted", limit=OPENROUTER_FREE_REQUESTS, as_of=now)])

        routed_free = [m for m in models if router and m["base_url"].startswith(router["url"]) and m["model"].startswith("openrouter/")
                       and (m["model"].endswith(":free") or m["model"] == "openrouter/openrouter/free")]
        if connection:
            routed_free = [m for m in routed_free if m["id"] == connection["id"]]
        if routed_free:
            await size_router_free()
        keys = {}
        selected_key = self.store.decrypt(connection) if connection and urlsplit(connection["base_url"]).hostname == "openrouter.ai" else None
        for model in models:
            if urlsplit(model["base_url"]).hostname != "openrouter.ai":
                continue
            key = self.store.decrypt(model)
            if key and (not connection or key == selected_key):
                keys.setdefault(key, []).append(model)
        tasks = [read_key(key, linked) for key, linked in keys.items()]
        if codex:
            tasks.insert(0, read_codex())
        results = await asyncio.gather(*tasks)
        return results[0] if codex else []
