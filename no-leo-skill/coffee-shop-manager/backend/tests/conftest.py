import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402
from app.seed import DEMO_PASSWORD  # noqa: E402

TABLE = "window-7k2m"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """Returns client(role): a separate browser, signed in with that demo account if given."""
    monkeypatch.setenv("COFFEE_DB", str(tmp_path / "shop.db"))
    with TestClient(app):  # runs migrations and seed
        def client(role=None):
            c = TestClient(app)
            if role:
                r = c.post("/api/auth/login", json={"email": f"{role}@example.com", "password": DEMO_PASSWORD})
                assert r.status_code == 200
            return c

        yield client


@pytest.fixture
def item(shop):
    menu = {i["slug"]: i for i in shop().get("/api/menu").json()}
    return lambda slug, quantity=1: {"menu_item_id": menu[slug]["id"], "quantity": quantity}


def register(client, name):
    r = client.post("/api/auth/register",
                    json={"name": name, "email": f"{name.lower()}@example.com", "password": "long-enough"})
    assert r.status_code == 201
    return r.json()
