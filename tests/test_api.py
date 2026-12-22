import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.factory import create_app

CREDS = {"identifier": "Alice@Example.com", "password": "password123"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path_factory.mktemp('db')}/t.db"
    app = create_app(url)
    with app.state.engine.begin() as c:  # start clean when using a shared Postgres
        for t in ("sessions", "items", "lists", "users"):
            c.execute(text(f"DELETE FROM {t}"))
    return app


@pytest.fixture(scope="module")
def alice(app): return TestClient(app, follow_redirects=False)
@pytest.fixture(scope="module")
def bob(app): return TestClient(app, follow_redirects=False)
@pytest.fixture(scope="module")
def anon(app): return TestClient(app, follow_redirects=False)

state = {}


def test_signed_out_visitors_are_redirected_and_refused(anon):
    r = anon.get("/")
    assert r.status_code == 302 and r.headers["location"] == "/login"
    assert anon.get("/app.html").headers["location"] == "/"  # raw page files are not served
    for method, path in [("get", "/api/lists"), ("get", "/api/lists/1/items"),
                         ("patch", "/api/items/1"), ("delete", "/api/lists/1")]:
        assert getattr(anon, method)(path).status_code == 401, path


def test_signup_duplicates_empty_fields_wrong_password(alice, bob, anon, app):
    assert alice.post("/api/auth/signup", json=CREDS).status_code == 201
    assert bob.post("/api/auth/signup", json={"identifier": "bob", "password": "password123"}).status_code == 201
    assert anon.post("/api/auth/signup", json={**CREDS, "identifier": "alice@example.com"}).status_code == 409
    r = anon.post("/api/auth/signup", json={"identifier": "", "password": ""})
    assert r.status_code == 400 and "error" in r.json()
    assert anon.post("/api/auth/login", json={"identifier": "bob", "password": "wrongpass"}).status_code == 401
    assert anon.post("/api/auth/signup", json={"identifier": "carol", "password": "short"}).status_code == 400
    with app.state.engine.connect() as c:
        hashes = [row[0] for row in c.execute(text("SELECT password_hash FROM users"))]
    assert all("password123" not in h for h in hashes)


def test_lists_and_items(alice):
    state["list"] = alice.post("/api/lists", json={"name": "Home"}).json()["id"]
    assert alice.patch(f"/api/lists/{state['list']}", json={"name": "House"}).json()["name"] == "House"
    state["item"] = alice.post(f"/api/lists/{state['list']}/items", json={"text": "Sweep"}).json()["id"]
    alice.post(f"/api/lists/{state['list']}/items", json={"text": "Cook"})
    r = alice.patch(f"/api/items/{state['item']}", json={"text": "Mop", "done": True})
    assert r.json()["done"] is True
    assert alice.get("/api/lists").json()[0]["open_count"] == 1
    assert [i["text"] for i in alice.get(f"/api/lists/{state['list']}/items").json()] == ["Cook", "Mop"]
    assert alice.patch(f"/api/items/{state['item']}", json={"done": False}).json()["done"] is False
    assert alice.post(f"/api/lists/{state['list']}/items", json={"text": "  "}).status_code == 400
    assert alice.patch(f"/api/items/{state['item']}", json={"done": "yes"}).status_code == 400


def test_another_user_cannot_read_or_change_data(alice, bob):
    assert bob.get("/api/lists").json() == []
    l, i = state["list"], state["item"]
    attempts = [("get", f"/api/lists/{l}/items", None), ("post", f"/api/lists/{l}/items", {"text": "x"}),
                ("patch", f"/api/lists/{l}", {"name": "x"}), ("delete", f"/api/lists/{l}", None),
                ("patch", f"/api/items/{i}", {"done": True}), ("delete", f"/api/items/{i}", None),
                ("get", "/api/lists/abc/items", None)]
    for method, path, body in attempts:
        r = getattr(bob, method)(path, **({"json": body} if body else {}))
        assert r.status_code == 404, (method, path)
    assert len(alice.get(f"/api/lists/{l}/items").json()) == 2


def test_cross_site_writes_blocked(alice):
    r = alice.post("/api/lists", json={"name": "x"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_second_device_and_logout(app):
    phone = TestClient(app, follow_redirects=False)
    assert phone.post("/api/auth/login", json={"identifier": "alice@example.com", "password": "password123"}).status_code == 200
    assert phone.get("/api/lists").json()[0]["name"] == "House"
    assert phone.delete(f"/api/items/{state['item']}").status_code == 204
    assert phone.delete(f"/api/lists/{state['list']}").status_code == 204
    assert phone.post("/api/auth/logout").status_code == 204
    assert phone.get("/api/lists").status_code == 401


def test_frontend_config_and_cors(tmp_path, monkeypatch):
    monkeypatch.setenv("API_URL", "https://api.example.com/")
    monkeypatch.setenv("CORS_ORIGINS", "https://web.example.com")
    client = TestClient(create_app(f"sqlite:///{tmp_path}/c.db"))
    assert client.get("/js/config.js").text == 'window.APP_CONFIG = {"API_URL": "https://api.example.com"};'
    ok = client.options("/api/lists", headers={"origin": "https://web.example.com", "access-control-request-method": "POST"})
    assert ok.headers["access-control-allow-origin"] == "https://web.example.com"
    assert ok.headers["access-control-allow-credentials"] == "true"
    bad = client.post("/api/lists", json={"name": "x"}, headers={"origin": "https://evil.example"})
    assert bad.status_code == 403
    r = client.post("/api/auth/signup", json={"identifier": "dave", "password": "password123"},
                    headers={"origin": "https://web.example.com"})
    assert r.status_code == 201 and "samesite=none" in r.headers["set-cookie"].lower()


def test_app_refuses_to_start_without_database_url(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "ROOT", tmp_path)          # a project folder with no .env file
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(config.ConfigError, match="DATABASE_URL is not set"):
        create_app()
    (tmp_path / ".env").write_text("DATABASE_URL=\n")      # present but empty still counts as missing
    with pytest.raises(config.ConfigError):
        create_app()
    (tmp_path / ".env").write_text("DATABASE_URL=not-a-url\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(config.ConfigError, match="not a valid"):
        create_app()


def test_app_starts_when_env_file_has_database_url(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / ".env").write_text(f"DATABASE_URL=sqlite:///{tmp_path}/e.db\n")
    client = TestClient(create_app())
    assert client.get("/healthz").text == "ok"
    monkeypatch.delenv("DATABASE_URL", raising=False)  # load_dotenv wrote it into the process
