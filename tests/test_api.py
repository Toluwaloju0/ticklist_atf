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
        for t in ("sessions", "items", "list_members", "lists", "users"):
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
    assert [i["text"] for i in alice.get(f"/api/lists/{state['list']}/items").json()] == ["Mop", "Cook"]  # manual order, done items stay put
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


def _make(client, name, texts):
    list_id = client.post("/api/lists", json={"name": name}).json()["id"]
    ids = [client.post(f"/api/lists/{list_id}/items", json={"text": t}).json()["id"] for t in texts]
    return list_id, ids


def _texts(client, list_id):
    return [i["text"] for i in client.get(f"/api/lists/{list_id}/items").json()]


def test_due_dates(app):
    c = TestClient(app, follow_redirects=False)
    c.post("/api/auth/signup", json={"identifier": "dora", "password": "password123"})
    list_id, _ = _make(c, "Dates", [])
    made = c.post(f"/api/lists/{list_id}/items", json={"text": "Pay rent", "due_date": "2026-12-31"}).json()
    assert made["due_date"] == "2026-12-31"
    assert c.post(f"/api/lists/{list_id}/items", json={"text": "No date"}).json()["due_date"] is None
    assert c.patch(f"/api/items/{made['id']}", json={"due_date": "2027-01-15"}).json()["due_date"] == "2027-01-15"
    assert c.patch(f"/api/items/{made['id']}", json={"text": "Pay rent now"}).json()["due_date"] == "2027-01-15"  # untouched
    assert c.patch(f"/api/items/{made['id']}", json={"due_date": None}).json()["due_date"] is None  # cleared
    for bad in ("tomorrow", "2026-13-40", "1850-01-01", 5):
        assert c.patch(f"/api/items/{made['id']}", json={"due_date": bad}).status_code == 400, bad


def test_reorder_full_and_filtered_view(app):
    c = TestClient(app, follow_redirects=False)
    c.post("/api/auth/signup", json={"identifier": "erin", "password": "password123"})
    list_id, ids = _make(c, "Order", ["a", "b", "c", "d"])
    assert _texts(c, list_id) == ["a", "b", "c", "d"]
    r = c.put(f"/api/lists/{list_id}/items/order", json={"ids": [ids[3], ids[2], ids[1], ids[0]]})
    assert r.status_code == 200 and [i["text"] for i in r.json()] == ["d", "c", "b", "a"]
    assert _texts(c, list_id) == ["d", "c", "b", "a"]
    # a filtered view sends only some items; they swap among their own places
    c.put(f"/api/lists/{list_id}/items/order", json={"ids": [ids[1], ids[3]]})  # b and d
    assert _texts(c, list_id) == ["b", "c", "d", "a"]
    new = c.post(f"/api/lists/{list_id}/items", json={"text": "e"}).json()  # new items go last
    assert _texts(c, list_id)[-1] == "e" and new["position"] > 0
    for bad in ([], [ids[0], ids[0]]):
        assert c.put(f"/api/lists/{list_id}/items/order", json={"ids": bad}).status_code == 400
    assert c.put(f"/api/lists/{list_id}/items/order", json={"ids": [999999]}).status_code == 404


def test_reorder_cannot_touch_other_users_items(app):
    owner, intruder = TestClient(app, follow_redirects=False), TestClient(app, follow_redirects=False)
    owner.post("/api/auth/signup", json={"identifier": "fay", "password": "password123"})
    intruder.post("/api/auth/signup", json={"identifier": "gus", "password": "password123"})
    theirs, their_ids = _make(owner, "Private", ["x", "y"])
    mine, my_ids = _make(intruder, "Mine", ["m"])
    assert intruder.put(f"/api/lists/{theirs}/items/order", json={"ids": their_ids[::-1]}).status_code == 404
    assert intruder.put(f"/api/lists/{mine}/items/order", json={"ids": [my_ids[0], their_ids[0]]}).status_code == 404
    assert intruder.delete(f"/api/lists/{theirs}/items/completed").status_code == 404
    assert _texts(owner, theirs) == ["x", "y"]


def test_clear_completed(app):
    c = TestClient(app, follow_redirects=False)
    c.post("/api/auth/signup", json={"identifier": "hana", "password": "password123"})
    list_id, ids = _make(c, "Clear", ["one", "two", "three"])
    other_id, other_ids = _make(c, "Other list", ["keep me"])
    for i in (ids[0], ids[2], other_ids[0]):
        c.patch(f"/api/items/{i}", json={"done": True})
    assert c.delete(f"/api/lists/{list_id}/items/completed").json() == {"deleted": 2}
    assert _texts(c, list_id) == ["two"]
    assert _texts(c, other_id) == ["keep me"]  # other lists untouched
    assert c.delete(f"/api/lists/{list_id}/items/completed").json() == {"deleted": 0}


def test_existing_database_is_upgraded(tmp_path):
    """A database made before due dates and ordering existed gets the new columns."""
    from sqlalchemy import create_engine
    from app.db import init_db
    url = f"sqlite:///{tmp_path}/old.db"
    old = create_engine(url)
    with old.begin() as c:
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, identifier TEXT, password_hash TEXT, created_at TIMESTAMP)"))
        c.execute(text("CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER, expires_at TIMESTAMP)"))
        c.execute(text("CREATE TABLE lists (id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT, created_at TIMESTAMP)"))
        c.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, list_id INTEGER, text TEXT, done BOOLEAN, created_at TIMESTAMP)"))
        c.execute(text("INSERT INTO items (id, list_id, text, done) VALUES (7, 1, 'old item', 0)"))
    init_db(old)
    init_db(old)  # running it again is harmless
    with old.connect() as c:
        row = c.execute(text("SELECT position, due_date FROM items WHERE id = 7")).one()
    assert row[0] == 7 and row[1] is None


def _user(app, name):
    c = TestClient(app, follow_redirects=False)
    assert c.post("/api/auth/signup", json={"identifier": name, "password": "password123"}).status_code == 201
    return c


def test_sharing_gives_members_access_to_items_only(app):
    owner, member, stranger = _user(app, "olga"), _user(app, "mike@example.com"), _user(app, "sam")
    list_id, ids = _make(owner, "Shared trip", ["tent", "stove"])
    # before sharing, the member cannot see it
    assert member.get("/api/lists").json() == []
    assert member.get(f"/api/lists/{list_id}/items").status_code == 404
    # someone who has no access cannot share it either
    assert member.post(f"/api/lists/{list_id}/members", json={"identifier": "sam"}).status_code == 404
    r = owner.post(f"/api/lists/{list_id}/members", json={"identifier": " Mike@Example.com "})
    assert r.status_code == 201 and r.json()["identifier"] == "mike@example.com"
    # the member now sees the list, marked as shared with them
    seen = member.get("/api/lists").json()
    assert [(l["name"], l["role"], l["owner"], l["open_count"]) for l in seen] == [("Shared trip", "member", "olga", 2)]
    assert owner.get("/api/lists").json()[0]["member_count"] == 1
    # the member can work on the items: add, edit, tick, reorder, delete, clear completed
    new = member.post(f"/api/lists/{list_id}/items", json={"text": "lantern"}).json()
    assert member.patch(f"/api/items/{ids[0]}", json={"text": "big tent", "done": True, "due_date": "2027-01-01"}).status_code == 200
    assert member.put(f"/api/lists/{list_id}/items/order", json={"ids": [new["id"], ids[1], ids[0]]}).status_code == 200
    assert _texts(owner, list_id) == ["lantern", "stove", "big tent"]  # the owner sees the change
    assert member.delete(f"/api/lists/{list_id}/items/completed").json() == {"deleted": 1}
    assert member.delete(f"/api/items/{ids[1]}").status_code == 204
    assert _texts(owner, list_id) == ["lantern"]
    # ...but cannot rename, delete or share the list, or remove other people
    assert member.patch(f"/api/lists/{list_id}", json={"name": "mine now"}).status_code == 403
    assert member.delete(f"/api/lists/{list_id}").status_code == 403
    assert member.post(f"/api/lists/{list_id}/members", json={"identifier": "sam"}).status_code == 403
    assert member.get(f"/api/lists/{list_id}/members").json()["role"] == "member"
    # a stranger still sees nothing, and gets the same "not found" as for a missing list
    assert stranger.get("/api/lists").json() == []
    for method, path, body in [("get", f"/api/lists/{list_id}/items", None), ("get", f"/api/lists/{list_id}/members", None),
                               ("delete", f"/api/lists/{list_id}/members/me", None), ("patch", f"/api/items/{new['id']}", {"done": True})]:
        assert getattr(stranger, method)(path, **({"json": body} if body else {})).status_code == 404, path
    people = owner.get(f"/api/lists/{list_id}/members").json()
    assert people["owner"] == "olga" and people["role"] == "owner"
    assert [m["identifier"] for m in people["members"]] == ["mike@example.com"]


def test_sharing_rules_and_removal(app):
    owner, friend, other = _user(app, "paula"), _user(app, "quinn"), _user(app, "rex")
    list_id, _ = _make(owner, "Rules", ["one"])
    url = f"/api/lists/{list_id}/members"
    assert owner.post(url, json={"identifier": ""}).status_code == 400
    assert owner.post(url, json={"identifier": "nobody-here"}).status_code == 404
    assert owner.post(url, json={"identifier": "paula"}).status_code == 400  # yourself
    assert owner.post(url, json={"identifier": "quinn"}).status_code == 201
    assert owner.post(url, json={"identifier": "QUINN"}).status_code == 409  # already shared
    assert owner.post(url, json={"identifier": "rex"}).status_code == 201
    # a member cannot remove another member; the owner can
    rex_id = [m["id"] for m in owner.get(url).json()["members"] if m["identifier"] == "rex"][0]
    assert friend.delete(f"{url}/{rex_id}").status_code == 403
    assert owner.delete(f"{url}/{rex_id}").status_code == 204
    assert other.get(f"/api/lists/{list_id}/items").status_code == 404  # access ended at once
    assert owner.delete(f"{url}/{rex_id}").status_code == 404
    # the owner cannot be removed or "leave"
    assert owner.delete(f"{url}/me").status_code == 400
    # a member can leave
    assert friend.get(f"/api/lists/{list_id}/items").status_code == 200
    assert friend.delete(f"{url}/me").status_code == 204
    assert friend.get(f"/api/lists/{list_id}/items").status_code == 404
    assert friend.get("/api/lists").json() == []


def test_deleting_a_shared_list_removes_it_for_members(app):
    owner, member = _user(app, "tara"), _user(app, "uma")
    list_id, ids = _make(owner, "Going away", ["x"])
    owner.post(f"/api/lists/{list_id}/members", json={"identifier": "uma"})
    assert len(member.get("/api/lists").json()) == 1
    assert owner.delete(f"/api/lists/{list_id}").status_code == 204
    assert member.get("/api/lists").json() == []
    assert member.patch(f"/api/items/{ids[0]}", json={"done": True}).status_code == 404
