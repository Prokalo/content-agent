from types import SimpleNamespace

import pytest

from content_agent.config import Settings
from content_agent.db import Store
from content_agent.publishers import instagram as ig


def resp(status=200, **data):
    return SimpleNamespace(status_code=status, json=lambda: data, text=str(data))


@pytest.fixture
def setup(tmp_path):
    settings = Settings(data_dir=tmp_path, dry_run=False, instagram_user_id="17841",
                        instagram_access_token="env-token", public_base_url="https://agent.example")
    store = Store(settings.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "instagram", "caption #a", image_path="a" * 32 + ".jpg")
    return settings, store, store.get_post(pid)


def test_container_poll_publish(setup, monkeypatch):
    settings, store, post = setup
    posts, gets = [], []

    def fake_post(url, headers, data, timeout):
        posts.append((url, data, headers))
        return resp(id="C1") if url.endswith("/media") else resp(id="M1")

    statuses = ["IN_PROGRESS", "FINISHED"]

    def fake_get(url, headers, params, timeout):
        gets.append(params)
        if params["fields"] == "status_code":
            return resp(status_code=statuses.pop(0))
        return resp(permalink="https://www.instagram.com/p/abc/")

    monkeypatch.setattr(ig.requests, "post", fake_post)
    monkeypatch.setattr(ig.requests, "get", fake_get)
    result = ig.publish(settings, store, post, sleep=lambda s: None)
    assert posts[0][1]["image_url"] == "https://agent.example/media/" + "a" * 32 + ".jpg"
    assert posts[0][2]["Authorization"] == "Bearer env-token"
    assert posts[1][1] == {"creation_id": "C1"}
    assert result.url == "https://www.instagram.com/p/abc/"


def test_container_error(setup, monkeypatch):
    settings, store, post = setup
    monkeypatch.setattr(ig.requests, "post", lambda *a, **k: resp(id="C1"))
    monkeypatch.setattr(ig.requests, "get", lambda *a, **k: resp(status_code="ERROR"))
    with pytest.raises(ig.PublishError):
        ig.publish(settings, store, post, sleep=lambda s: None)


def test_refresh_stores_new_token(setup, monkeypatch):
    settings, store, post = setup
    monkeypatch.setattr(ig.requests, "get", lambda url, params, timeout: resp(access_token="new", expires_in=5183944))
    assert ig.refresh_token(settings, store) == 5183944
    assert ig.current_token(settings, store) == "new"


def test_gif_is_rejected(tmp_path):
    from content_agent.publishers import PublishError
    settings = Settings(data_dir=tmp_path, dry_run=False, instagram_user_id="1", instagram_access_token="t",
                        public_base_url="https://agent.example")
    store = Store(settings.db_path)
    pid = store.add_post(store.create_batch("T", "u", "s"), "instagram", "c", image_path="b" * 32 + ".gif")
    with pytest.raises(PublishError):
        ig.publish(settings, store, store.get_post(pid))
