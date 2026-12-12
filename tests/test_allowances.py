import json
import time

import httpx
import pytest

from backend.allowances import display_row, observation
from backend.providers import allowance_scope, read_limits, upstream_host
from backend.schemas import Connection
from .conftest import make_run, sse_response
from .test_cli_server import anonymous, sign_in_device
from .test_orchestrator import execute


@pytest.mark.parametrize(("host", "headers", "unit", "window", "reset"), [
    ("api.openai.com", {"x-ratelimit-limit-requests": "50", "x-ratelimit-remaining-requests": "9",
                        "x-ratelimit-reset-requests": "6m0s"}, "requests", "minute", 1700000360),
    ("api.groq.com", {"x-ratelimit-limit-requests": "50", "x-ratelimit-remaining-requests": "9",
                      "x-ratelimit-reset-requests": "1700000060000"}, "requests", "day", 1700000060),
    ("api.anthropic.com", {"anthropic-ratelimit-input-tokens-limit": "50", "anthropic-ratelimit-input-tokens-remaining": "9",
                           "anthropic-ratelimit-input-tokens-reset": "2023-11-14T22:14:20Z"}, "input_tokens", "minute", 1700000060),
    ("gateway.test", {"ratelimit-limit": "50", "ratelimit-remaining": "9", "ratelimit-reset": "60"}, "requests", "unknown", 1700000060),
])
def test_header_families(host, headers, unit, window, reset):
    [row] = read_limits(httpx.Response(200, headers=headers), {"base_url": f"https://{host}/v1"}, 1700000000)
    assert (row["unit"], row["window"], row["resets_at"]) == (unit, window, reset)
    assert (row["used"], row["left"], row["limit"]) == (41, 9, 50)


def test_header_garbage_and_gemini_quota():
    provider = {"base_url": "https://generativelanguage.googleapis.com/v1"}
    assert read_limits(httpx.Response(200, headers={"ratelimit-limit": "NaN", "ratelimit-remaining": "-42"}), provider) == []
    response = httpx.Response(429, json={"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}]}]}})
    [row] = read_limits(response, provider, 1700000000)
    assert (row["source"], row["window"], row["unit"], row["resets_at"]) == ("learned", "minute", "requests", 1700000060)


@pytest.mark.parametrize(("base_url", "model", "host"), [
    ("http://127.0.0.1:49877/v1", "gemini/gemini-3.5-flash", "generativelanguage.googleapis.com"),
    ("http://127.0.0.1:49877/v1", "openrouter/google/gemma-4-26b-a4b-it:free", "openrouter.ai"),
    ("http://127.0.0.1:49877/v1", "cx/gpt-5", "127.0.0.1"),
    ("http://127.0.0.1:49877/v1", "local-model", "127.0.0.1"),
    ("https://api.openai.com/v1", "groq/llama", "api.openai.com"),
])
def test_router_models_name_their_upstream_host(base_url, model, host):
    assert upstream_host({"base_url": base_url, "model": model}) == host


def test_router_routed_gemini_429_and_groq_headers_give_readings():
    router = "http://127.0.0.1:49877/v1"
    response = httpx.Response(429, json={"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]}]}})
    [row] = read_limits(response, {"base_url": router, "model": "gemini/gemini-3.5-flash"}, 1700000000)
    assert (row["source"], row["window"], row["unit"], row["left"]) == ("learned", "day", "requests", 0)
    headers = {"x-ratelimit-limit-requests": "50", "x-ratelimit-remaining-requests": "9"}
    [row] = read_limits(httpx.Response(200, headers=headers), {"base_url": router, "model": "groq/llama-3.3-70b"}, 1700000000)
    assert row["window"] == "day"


def test_freshest_trusted_and_counted_fallback():
    provider = observation("requests", "day", "provider", left=10, limit=20, as_of=80, resets_at=200)
    headers = observation("requests", "day", "headers", left=4, limit=20, as_of=90, resets_at=200)
    blocked = observation("requests", "day", "learned", left=0, limit=20, as_of=100, resets_at=200)
    assert display_row([provider, headers], 110, lambda _: 0) == provider
    assert display_row([provider, headers, blocked], 110, lambda _: 0) == blocked
    fallback = display_row([provider, headers, blocked], 86401, lambda start: 3 if start == 86400 else 0)
    assert (fallback["source"], fallback["left"], fallback["resets_at"]) == ("counted", 17, 172800)


def model(store, name, priority=10, **options):
    return store.save_connection(Connection(name=name, base_url=f"http://{name}.test/v1", model=name, priority=priority,
                                            free=True, **options).model_dump(), user_id=store.user_id)


def test_device_reports_are_scoped_and_older_observations_are_ignored(client, store):
    connected = model(store, "model-a")
    scope = allowance_scope(connected)
    now = time.time()
    row = dict(observation("requests", "minute", "headers", limit=50, left=9, as_of=now - 1), scope=scope)
    _, token = sign_in_device(client, store)
    auth = {"Authorization": f"Bearer {token}"}
    with anonymous(store) as device:
        for upload in (row, dict(row, left=40, as_of=now - 2), dict(row, scope="model:someone-else"), dict(row, left=50, as_of=now + 3600)):
            assert device.post("/api/cli/usage", headers=auth, json={"allowances": [upload]}).is_success
        sync = device.get("/api/cli/sync", headers=auth).json()
        assert "codex_quota" in sync
        allowance = sync["allowances"]["groups"][0]["allowances"][0]
        assert (allowance["left"], allowance["state"]) == (9, "low")
        assert device.get("/api/allowances", headers=auth).json()["groups"] == sync["allowances"]["groups"]
        assert device.get("/api/usage?conversation_id=private", headers=auth).status_code == 403
    assert len(store.allowance_observations(store.user_id, 0)) == 1
    stranger = store.create_user("someone-else", "")
    assert store.allowance_report(stranger["id"])["groups"] == []


async def test_limit_fallback_emits_quota_and_budget_and_updates_account(client, store):
    first = model(store, "model-a")
    model(store, "model-b", priority=40)
    store.set_preferences({**store.preferences(), "generator_id": first["id"]})

    def provider(request):
        if request.url.host == "model-a.test":
            return httpx.Response(429, headers={"retry-after": "90", "ratelimit-limit": "5", "ratelimit-remaining": "0",
                                                "ratelimit-reset": "90"})
        response = sse_response("Fallback succeeded")
        response.headers.update({"ratelimit-limit": "5", "ratelimit-remaining": "1", "ratelimit-reset": "90"})
        return response

    run = make_run(store)
    result = await execute(store, run, provider)
    assert result["output"] == "Fallback succeeded"
    assert result["usage"]["quota_notices"][0]["model"] == "model-a"
    stream = client.get(f"/api/runs/{run['id']}/events").text
    assert "event: quota" in stream and "event: budget" in stream
    groups = client.get("/api/allowances").json()["groups"]
    assert [(g["models"][0], g["state"]) for g in groups] == [("model-a", "blocked"), ("model-b", "low")]

    now = time.time()
    midnight = now - now % 86400
    base = dict(session="term", model="model-b", connection="Terminal", calls=2, input_tokens=50,
                output_tokens=10, cost=.02, estimated=True)
    store.add_cli_usage(store.user_id, "laptop", [dict(base, at=midnight - 1), dict(base, at=midnight)])
    today = client.get("/api/usage?range=today").json()
    merged = next(m for m in today["models"] if m["model"] == "model-b")
    assert merged["calls"] == 3 and merged["by_origin"]["web"]["calls"] == 1
    assert merged["by_origin"]["cli"]["calls"] == 2 and merged["input_tokens"] == 75
    week = client.get("/api/usage?range=7d").json()
    assert sorted(d["calls"] for d in week["daily"] if d["model"] == "model-b") == [2, 3]


async def test_openrouter_balance_is_cached_per_key_and_counted_across_devices(store, monkeypatch):
    from backend.allowance_balances import BalanceReader
    from backend import allowance_balances

    def connection(name, key):
        return store.save_connection(Connection(name=name, base_url="https://openrouter.ai/api/v1",
                                                model=f"provider/{name}:free", free=True, api_key=key).model_dump(),
                                     user_id=store.user_id)

    first = connection("first", "fixture-key-one")
    same_key = connection("second", "fixture-key-one")
    other_key = connection("third", "fixture-key-two")
    assert allowance_scope(first) == allowance_scope(same_key) != allowance_scope(other_key)
    reads = []

    async def mock_balance(c, secret, transport):
        reads.append(secret)
        if secret == "fixture-key-one":
            return {"is_free_tier": True, "usage": .07, "limit": .10, "limit_remaining": .03}
        return {"free_requests_daily_limit": 1000, "usage": .2}

    monkeypatch.setattr(allowance_balances, "balance", mock_balance)
    reader = BalanceReader(store)
    await reader.refresh(store.user_id)
    await reader.refresh(store.user_id)
    assert sorted(reads) == ["fixture-key-one", "fixture-key-two"]
    entry = dict(session="session", model=first["model"], connection=first["name"], calls=12, input_tokens=0,
                 output_tokens=0, cost=0, estimated=False, at=time.time())
    for device in ("laptop", "desktop"):
        store.add_cli_usage(store.user_id, device, [entry])
    reports = {g["scope"]: g for g in store.allowance_report(store.user_id)["groups"]}
    first_rows = {r["unit"]: r for r in reports[allowance_scope(first)]["allowances"]}
    assert first_rows["requests"]["left"] == 26
    assert first_rows["dollars"]["left"] == .03
    other_rows = {r["unit"]: r for r in reports[allowance_scope(other_key)]["allowances"]}
    assert other_rows["requests"]["left"] == 1000
    assert other_rows["dollars"]["used"] == .2
    private = store.get_connection(first["id"], store.user_id, private=True)
    await reader.refresh_after_limit(store.user_id, private)
    assert reads.count("fixture-key-one") == 2
    assert reads.count("fixture-key-two") == 1
    await reader.refresh(store.user_id, force=True)
    assert len(reads) == 5


def test_modern_cli_usage_retry_is_idempotent(client, store):
    _, token = sign_in_device(client, store)
    auth = {"Authorization": f"Bearer {token}"}
    row = dict(entry_id="original-call", session="session", model="model-a", connection="Test", calls=1, failed=1,
               input_tokens=0, output_tokens=0, cost=.01, at=time.time())
    with anonymous(store) as device:
        for _ in range(2):
            assert device.post("/api/cli/usage", headers=auth, json={"entries": [row]}).is_success
        account = device.get("/api/usage?range=today", headers=auth).json()
        assert account["totals"]["calls"] == account["totals"]["failed"] == 1
        assert account["daily"][0]["cost"] == .01
    assert client.get("/api/usage").json()["cli"]["totals"]["calls"] == 1


def test_daily_upgrade_backfills_existing_web_and_cli_rows(store):
    import uuid
    from sqlalchemy import text
    from backend.store import quota_days, usage_daily

    model(store, "model-a")
    run = make_run(store)
    at = time.time()
    with store.writing.begin() as db:
        usage_daily.drop(db)
        quota_days.drop(db)
        db.execute(text("UPDATE leo_schema_version SET version = 3"))
    store.add_call(dict(id=str(uuid.uuid4()), run_id=run["id"], stage="generating", provider="model-a", model="model-a",
                        status="completed", input_tokens=5, output_tokens=3, reserved_tokens=0, reserved_cost=0,
                        cost=.02, estimated=False, created_at=at, elapsed_ms=1))
    with store.writing.begin() as db:
        from backend.store import cli_usage
        db.execute(cli_usage.insert().values(user_id=store.user_id, device_id="old-device", session="old-session",
                   model="model-a", connection="model-a", calls=3, input_tokens=7, output_tokens=1,
                   cost=.01, estimated=True, at=at))
    store.migrate()
    store.migrate()
    report = store.account_usage(store.user_id, "all")
    assert report["totals"]["calls"] == 4
    assert report["models"][0]["by_origin"]["web"]["input_tokens"] == 5
    assert report["models"][0]["by_origin"]["cli"]["input_tokens"] == 7


def test_relay_records_response_headers_for_signed_in_device(client, store):
    from fastapi.testclient import TestClient
    from backend.api import create_app

    uid = store.user_id
    store.save_router(uid, "http://router.test:20128", "fixture-password")
    route = store.save_connection(Connection(name="Relay", base_url="http://router.test:20128/v1",
                                             model="relay/model", free=True, api_key="fixture-key").model_dump(), user_id=uid)
    _, token = sign_in_device(client, store)

    def provider(request):
        assert request.url.path == "/v1/chat/completions"
        response = sse_response("relayed")
        response.headers.update({"ratelimit-limit": "20", "ratelimit-remaining": "3", "ratelimit-reset": "60"})
        return response

    app = create_app(store.config, store, relay_transport=httpx.MockTransport(provider))
    with TestClient(app) as device:
        response = device.post(f"/api/cli/relay/{route['id']}/chat/completions", json={"model": "relay/model"},
                               headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200 and "relayed" in response.text
    [reading] = client.get("/api/allowances").json()["groups"][0]["allowances"]
    assert (reading["left"], reading["source"], reading["state"]) == (3, "headers", "low")


def test_counted_usage_follows_connection_id_after_rename(store):
    uid = store.user_id
    start = store.save_connection(Connection(name="Former label", base_url="https://openrouter.ai/api/v1",
                                             model="example/model:free", free=True, api_key="fixture-key").model_dump(), user_id=uid)
    store.add_cli_usage(uid, "device", [dict(session="session", model=start["model"], connection=start["name"],
                        connection_id=start["id"], calls=3, input_tokens=0, output_tokens=0, cost=0, estimated=False, at=time.time())])
    model = store.save_connection(Connection(name="New label", base_url=start["base_url"], model=start["model"],
                                             free=True).model_dump(), connection_id=start["id"], user_id=uid)
    scope = allowance_scope(model)
    store.save_allowances(uid, scope, [observation("requests", "day", "counted", limit=50)])
    [group] = store.allowance_report(uid)["groups"]
    assert group["scope"] == scope and group["allowances"][0]["left"] == 47


ROUTER_GEMINI_429 = {"error": {"message": "[gemini/gemini-3.5-flash] [429]: " + json.dumps({"error": {
    "code": 429, "message": "Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, model: gemini-3.6-flash. Please retry in 23h17m18s.",
    "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
        {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}, indent=2)}}


def test_router_wrapped_gemini_429_gives_a_learned_reading():
    """9Router turns a Gemini 429 into a 503 and quotes the upstream body inside error.message."""
    router = {"base_url": "http://127.0.0.1:49877/v1", "model": "gemini/gemini-3.5-flash"}
    [row] = read_limits(httpx.Response(503, json=ROUTER_GEMINI_429, headers={"retry-after": "30"}), router, 1700000000)
    assert (row["source"], row["window"], row["unit"], row["left"], row["limit"]) == ("learned", "day", "requests", 0, 20)


def test_router_wrapped_errors_other_than_429_give_no_reading():
    router = {"base_url": "http://127.0.0.1:49877/v1", "model": "gemini/gemini-3.5-flash"}
    body = {"error": {"message": "[gemini/gemini-3.5-flash] [500]: boom"}}
    assert read_limits(httpx.Response(503, json=body), router, 1700000000) == []


def test_gemini_quota_day_count_survives_deleting_the_conversation(store, monkeypatch):
    import uuid
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from backend import store as store_module

    gemini = store.save_connection(Connection(name="Gemini", base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                                              model="gemini-flash", free=True).model_dump(), user_id=store.user_id)
    pacific = ZoneInfo("America/Los_Angeles")
    now = datetime(2026, 12, 12, 9, 0, tzinfo=pacific).timestamp()
    monkeypatch.setattr(store_module.time, "time", lambda: now)
    scope = allowance_scope(gemini)
    # A limit learned yesterday that has since expired: the report falls back to counting requests.
    store.save_allowances(store.user_id, scope, [observation("requests", "day", "headers", limit=20, left=5, as_of=now - 90000)])
    run = make_run(store)
    for number in range(3):
        call_id = str(uuid.uuid4())
        store.add_call(dict(id=call_id, run_id=run["id"], stage="generating", provider="Gemini", model="gemini-flash",
                            connection_id=gemini["id"], status="started", input_tokens=0, output_tokens=0, reserved_tokens=0,
                            reserved_cost=0, cost=0, estimated=False, created_at=now - 60 * number, elapsed_ms=0))
        store.update_call(call_id, status="completed", input_tokens=1, output_tokens=1)

    def left():
        [group] = [g for g in store.allowance_report(store.user_id)["groups"] if g["scope"] == scope]
        return group["allowances"][0]["left"]

    assert left() == 17
    with store.writing.begin() as db:
        db.execute(store_module.conversations.update().values(active_run=None))
    store.delete_conversation(run["conversation_id"], store.user_id)
    assert left() == 17, "deleting history does not give requests back"
    # Midnight in Los Angeles starts a new window.
    monkeypatch.setattr(store_module.time, "time", lambda: datetime(2026, 12, 13, 0, 5, tzinfo=pacific).timestamp())
    assert left() == 20


def test_upload_receipts_expire_and_old_replays_are_refused(store, monkeypatch):
    from sqlalchemy import func, select
    from backend.store import CLI_RECEIPT_DAYS, cli_usage_receipts

    now = time.time()

    def entry(entry_id, at):
        return dict(entry_id=entry_id, session="s", model="m", connection="Test", calls=1, input_tokens=0, output_tokens=0,
                    cost=0, estimated=False, at=at)

    def receipts():
        with store.engine.connect() as db:
            return db.scalar(select(func.count()).select_from(cli_usage_receipts))

    recent, old = entry("recent", now - 86400), entry("old", now - (CLI_RECEIPT_DAYS - 1) * 86400)
    store.add_cli_usage(store.user_id, "device", [recent, old])
    assert receipts() == 2
    # Time passes beyond the horizon for the old call only; its receipt is pruned and a replay is refused, not counted again.
    later = now + 2 * 86400
    store.prune_history(now=later)
    assert receipts() == 1
    monkeypatch.setattr(time, "time", lambda: later)
    store.add_cli_usage(store.user_id, "device", [old, recent])
    assert receipts() == 1
    assert store.cli_usage_report(store.user_id)["totals"]["calls"] == 2


def test_a_rejection_without_a_size_takes_the_limit_from_an_earlier_reading_of_the_window():
    blocked = observation("requests", "day", "learned", left=0, as_of=100, resets_at=500)
    size = observation("requests", "day", "counted", limit=50, as_of=90)
    row = display_row([blocked, size], 110, lambda _: 0)
    assert (row["source"], row["limit"], row["left"], row["used"]) == ("learned", 50, 0, 50)
    assert display_row([blocked], 110, lambda _: 0)["limit"] is None


def test_upgrade_creates_quota_days_for_existing_call_ledger(store):
    import uuid
    from sqlalchemy import select, text
    from backend.store import quota_days

    model(store, "model-a")
    run = make_run(store)
    call_id = str(uuid.uuid4())
    with store.writing.begin() as db:
        quota_days.drop(db)
        db.execute(text("UPDATE leo_schema_version SET version = 6"))
    store.add_call(dict(id=call_id, run_id=run["id"], stage="generating", provider="model-a", model="model-a",
                        status="started", input_tokens=5, output_tokens=0, reserved_tokens=20, reserved_cost=0,
                        cost=0, estimated=True, created_at=time.time(), elapsed_ms=0))

    store.migrate()
    store.update_call(call_id, status="completed", output_tokens=3)
    store.migrate()

    assert store.call_rows(run["id"])[0]["status"] == "completed"
    with store.engine.connect() as db:
        assert db.scalar(select(quota_days.c.calls).where(quota_days.c.user_id == store.user_id)) == 1
