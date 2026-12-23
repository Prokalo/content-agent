import base64
import pytest

from content_agent.config import Settings
from content_agent.db import Store

AUTH = {"Authorization": "Basic " + base64.b64encode(b"elias:pw").decode()}


@pytest.fixture
def env(tmp_path):
    from content_agent.web import create_app
    settings = Settings(data_dir=tmp_path, review_username="elias", review_password="pw")
    store = Store(settings.db_path)
    b = store.create_batch("Story", "https://example.com/a", "Lab")
    ids = {pl: store.add_post(b, pl, f"{pl} body") for pl in ("linkedin", "x", "instagram")}
    approved = []
    app = create_app(settings, store, on_approve=approved.append)
    return app.test_client(), store, ids, approved, app


def token_for(app, post_id):
    import hashlib, hmac
    return hmac.new(b"pw", f"post:{post_id}".encode(), hashlib.sha256).hexdigest()


def test_requires_login(env):
    client, *_ = env
    assert client.get("/").status_code == 401
    assert client.get("/", headers=AUTH).status_code == 200


def test_approve_saves_edit_and_calls_hook(env):
    client, store, ids, approved, app = env
    pid = ids["linkedin"]
    r = client.post(f"/posts/{pid}", headers=AUTH,
                    data={"action": "approve", "body": "edited text", "token": token_for(app, pid)})
    assert r.status_code == 302
    post = store.get_post(pid)
    assert post["status"] == "approved" and post["body"] == "edited text" and post["publish_at"]
    assert approved == [pid]


def test_bad_token_rejected(env):
    client, store, ids, approved, _ = env
    r = client.post(f"/posts/{ids['x']}", headers=AUTH, data={"action": "approve", "body": "b", "token": "nope"})
    assert r.status_code == 403 and approved == []


def test_skip(env):
    client, store, ids, _, app = env
    pid = ids["x"]
    client.post(f"/posts/{pid}", headers=AUTH, data={"action": "skip", "token": token_for(app, pid)})
    assert store.get_post(pid)["status"] == "skipped"


def test_media_is_public_but_strict(env, tmp_path):
    client, *_ = env
    (tmp_path / "media").mkdir()
    name = "a" * 32 + ".jpg"
    (tmp_path / "media" / name).write_bytes(b"\xff\xd8\xff")
    assert client.get(f"/media/{name}").status_code == 200
    assert client.get("/media/..%2Fcontent_agent.sqlite3").status_code in (401, 404)
    assert client.get("/media/notes.txt").status_code == 404


def test_refuses_without_password(tmp_path):
    from content_agent.web import create_app
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path), Store(tmp_path / "db.sqlite3"))
