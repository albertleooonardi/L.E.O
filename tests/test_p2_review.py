import hashlib
import io
import socket
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from backend.api import create_app
from backend.auth import Auth
from backend.public_http import PublicTransport
from backend.sandbox import collect_archive, tar_to_zip, zip_to_tar
from backend.store import CLI_DEVICE_IDLE_SECONDS, cli_devices, runs
from backend.worker import process_one

from .conftest import add_provider, make_run, sse_response


def test_frame_protection_and_legacy_session_uses_revocable_cookie(store):
    store.config.api_token = "server-secret"
    app = create_app(store.config, store)
    with TestClient(app, base_url="https://testserver") as browser, TestClient(app) as replay:
        response = browser.get("/")
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "max-age=" in response.headers["Strict-Transport-Security"]
        assert "Strict-Transport-Security" not in replay.get("/").headers
        response = browser.post("/api/session", json={"token": store.config.api_token})
        cookie = response.cookies["leo_session"]
        assert cookie != store.config.api_token
        assert browser.get("/api/connections").status_code == 200
        assert browser.delete("/api/session").status_code == 200
        replay.cookies.set("leo_session", cookie)
        assert replay.get("/api/connections").status_code == 401
        replay.cookies.set("leo_session", store.config.api_token)
        assert replay.get("/api/connections").status_code == 401
        assert replay.get("/api/connections", headers={"Authorization": "Bearer server-secret"}).status_code == 200


def create_device(store, suffix):
    device_hash = hashlib.sha256(suffix.encode()).hexdigest()
    store.create_cli_login(device_hash, suffix, "Laptop", time.time() + 60)
    store.answer_cli_login(suffix, store.user_id, True, suffix)
    assert store.take_cli_token(device_hash) == suffix


def test_password_change_revokes_other_sessions_and_optional_devices(client, store):
    auth = Auth(store, store.config)
    other = auth.create_session(store.user_id)
    create_device(store, "laptop")
    response = client.put("/api/auth/password", json={"current_password": "testpass123",
                                                     "new_password": "newpass123",
                                                     "sign_out_devices": False})
    assert response.status_code == 200
    assert auth.current_user(other) is None
    assert client.get("/api/auth/me").status_code == 200
    assert store.cli_device("laptop")
    response = client.put("/api/auth/password", json={"current_password": "newpass123",
                                                     "new_password": "anotherpass123"})
    assert response.status_code == 200
    assert store.cli_device("laptop") is None


def test_device_inactivity_expires_existing_tokens(store):
    create_device(store, "laptop")
    old = time.time() - CLI_DEVICE_IDLE_SECONDS - 1
    with store.writing.begin() as db:
        db.execute(update(cli_devices).values(created_at=old))
    assert store.cli_device("laptop") is None
    assert store.list_cli_devices(store.user_id) == []


async def test_public_transport_preserves_host_and_tls_identity():
    def resolve(host, port):
        assert host == "docs.example"
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 0))]

    def check(request):
        assert request.url.host == "93.184.216.34"
        assert request.url.path == "/guide"
        assert request.headers["Host"] == "docs.example:8443"
        assert request.extensions["sni_hostname"] == "docs.example"
        return httpx.Response(200)

    transport = PublicTransport(httpx.MockTransport(check), resolve)
    async with httpx.AsyncClient(transport=transport) as client:
        assert (await client.get("https://docs.example:8443/guide")).status_code == 200


def test_event_replay_drains_all_batches(client, store):
    add_provider(store)
    run_id = make_run(store)["id"]
    for index in range(205):
        store.event(run_id, "delta", {"index": index})
    store.cancel(run_id, store.user_id)
    cursor = store.get_events(run_id)[2]["id"]
    response = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(cursor)})
    assert response.status_code == 200
    assert response.text.count("event: delta") == 203
    assert "event: done" in response.text


async def test_archive_chunks_stop_at_limit_and_file_conversion(tmp_path):
    async def chunks():
        yield b"first"
        yield b"too much"
        pytest.fail("Read past the size limit")

    with (tmp_path / "upload").open("w+b") as upload:
        assert not await collect_archive(chunks(), upload, 10)
        upload.seek(0)
        assert upload.read() == b"first"
        upload.seek(0)
        upload.truncate()
        with zipfile.ZipFile(upload, "w") as archive:
            archive.writestr("workspace/main.txt", "contents")
        upload.seek(0)
        with (tmp_path / "archive").open("w+b") as tar, (tmp_path / "export").open("w+b") as output:
            zip_to_tar(upload, tar)
            import tarfile
            from backend.sandbox import TarBuilder

            with tarfile.open(fileobj=tar) as source:
                member = source.getmember("main.txt")
                builder = TarBuilder(prefix="workspace")
                with source.extractfile(member) as file:
                    builder.add_stream(member.name, file, member.size)
            tar_to_zip(io.BytesIO(builder.getvalue()), output)
            with zipfile.ZipFile(output) as archive:
                assert archive.read("main.txt") == b"contents"


async def test_run_uses_current_key_and_scrubs_legacy_snapshots(store):
    provider = add_provider(store, api_key="old-key")
    run_id = make_run(store)["id"]
    with store.writing.begin() as db:
        state = db.execute(select(runs.c.state).where(runs.c.id == run_id)).scalar_one()
        assert "secret" not in state["providers"][0]
        state["providers"][0]["secret"] = "old-ciphertext"
        db.execute(update(runs).where(runs.c.id == run_id).values(state=state))
        db.execute(text("UPDATE leo_schema_version SET version = 1"))
    store.migrate()
    assert "secret" not in store.get_run(run_id, private=True)["state"]["providers"][0]
    store.save_connection({**provider, "api_key": "rotated-key"}, provider["id"], store.user_id)

    def stream(request):
        assert request.headers["Authorization"] == "Bearer rotated-key"
        return sse_response("Finished")

    await process_one(store, "worker", httpx.MockTransport(stream))
    assert store.get_run(run_id)["status"] == "completed"


def test_retention_prunes_terminal_data_without_removing_chat(store):
    add_provider(store)
    finished = make_run(store)
    active = make_run(store)
    store.cancel(finished["id"], store.user_id)
    store.config.run_retention_days = 1
    store.prune_history(now=time.time() + 2 * 86400)
    assert store.get_run(finished["id"]) is None
    assert not store.get_events(finished["id"])
    assert store.conversation(finished["conversation_id"], store.user_id)["messages"]
    assert store.get_run(active["id"])["status"] == "queued"
