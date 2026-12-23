from types import SimpleNamespace

from content_agent.config import Settings
from content_agent.db import Store
from content_agent.publishers import publish_post
from content_agent.publishers import x as xpub


def setup(tmp_path, body):
    settings = Settings(data_dir=tmp_path, dry_run=False, x_api_key="k", x_api_secret="s",
                        x_access_token="t", x_access_token_secret="ts")
    store = Store(settings.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "x", body)
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    return settings, store, pid


def test_thread_is_posted_as_replies(tmp_path, monkeypatch):
    settings, store, pid = setup(tmp_path, "one\n\n---\n\ntwo\n\n---\n\nthree")
    calls = []

    def fake_post(url, json, auth, timeout):
        calls.append(json)
        return SimpleNamespace(status_code=201, json=lambda: {"data": {"id": str(100 + len(calls))}}, text="")

    monkeypatch.setattr(xpub.requests, "post", fake_post)
    assert publish_post(settings, store, pid) == "published"
    assert calls[0] == {"text": "one"}
    assert calls[1] == {"text": "two", "reply": {"in_reply_to_tweet_id": "101"}}
    assert calls[2]["reply"]["in_reply_to_tweet_id"] == "102"
    assert store.get_post(pid)["remote_id"] == "https://x.com/i/status/101"


def test_too_long_is_rejected_before_any_call(tmp_path, monkeypatch):
    settings, store, pid = setup(tmp_path, "x" * 281)
    monkeypatch.setattr(xpub.requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    assert publish_post(settings, store, pid) == "failed"
    assert "280" in store.get_post(pid)["error"]


def test_partial_thread_failure_is_reported(tmp_path, monkeypatch):
    settings, store, pid = setup(tmp_path, "one\n\n---\n\ntwo")
    responses = [SimpleNamespace(status_code=201, json=lambda: {"data": {"id": "1"}}, text=""),
                 SimpleNamespace(status_code=429, json=lambda: {}, text="rate limited")]
    monkeypatch.setattr(xpub.requests, "post", lambda *a, **k: responses.pop(0))
    assert publish_post(settings, store, pid) == "failed"
    assert "first post 1 is live" in store.get_post(pid)["error"]


def test_ticked_picture_goes_on_first_post_only(tmp_path, monkeypatch):
    settings, store, _ = setup(tmp_path, "unused")
    (tmp_path / "media").mkdir()
    name = "d" * 32 + ".jpg"
    (tmp_path / "media" / name).write_bytes(b"\xff\xd8\xff")
    b = store.create_batch("T2", "u2", "s")
    pid = store.add_post(b, "x", "one\n\n---\n\ntwo", {"attach_image": True}, image_path=name)
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    calls = []

    def fake_post(url, json, auth, timeout):
        calls.append((url, json))
        if url.endswith("/media/upload"):
            return SimpleNamespace(status_code=200, json=lambda: {"data": {"id": "M9"}}, text="")
        return SimpleNamespace(status_code=201, json=lambda: {"data": {"id": str(len(calls))}}, text="")

    monkeypatch.setattr(xpub.requests, "post", fake_post)
    assert publish_post(settings, store, pid) == "published"
    assert calls[0][0].endswith("/2/media/upload") and calls[0][1]["media_category"] == "tweet_image"
    assert calls[1][1]["media"] == {"media_ids": ["M9"]}
    assert "media" not in calls[2][1]


def test_gif_uses_chunked_upload(tmp_path, monkeypatch):
    settings, store, _ = setup(tmp_path, "unused")
    name = "d" * 32 + ".gif"
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / name).write_bytes(b"GIF89a" + b"x" * 100)
    pid = store.add_post(store.create_batch("T2", "u2", "s"), "x", "one", {"attach_image": True}, image_path=name)
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    calls = []

    def fake_post(url, auth=None, timeout=None, json=None, data=None, files=None):
        calls.append((url, json, data, files))
        if url.endswith("/initialize"):
            return SimpleNamespace(status_code=200, json=lambda: {"data": {"id": "m1"}}, text="")
        if url.endswith("/append"):
            return SimpleNamespace(status_code=204, json=lambda: {}, text="")
        if url.endswith("/finalize"):
            return SimpleNamespace(status_code=200, text="",
                                   json=lambda: {"data": {"id": "m1", "processing_info": {"state": "pending", "check_after_secs": 1}}})
        return SimpleNamespace(status_code=201, json=lambda: {"data": {"id": "500"}}, text="")

    def fake_get(url, auth=None, timeout=None, params=None):
        calls.append((url, params, None, None))
        return SimpleNamespace(status_code=200, text="", json=lambda: {"data": {"processing_info": {"state": "succeeded"}}})

    monkeypatch.setattr(xpub.requests, "post", fake_post)
    monkeypatch.setattr(xpub.requests, "get", fake_get)
    monkeypatch.setattr(xpub.time, "sleep", lambda s: None)
    assert publish_post(settings, store, pid) == "published"
    urls = [c[0] for c in calls]
    assert urls[0].endswith("/2/media/upload/initialize") and calls[0][1]["media_category"] == "tweet_gif"
    assert calls[0][1]["media_type"] == "image/gif" and calls[0][1]["total_bytes"] == 106
    assert urls[1].endswith("/m1/append") and calls[1][2] == {"segment_index": "0"}
    assert urls[2].endswith("/m1/finalize") and calls[3][1] == {"command": "STATUS", "media_id": "m1"}
    assert calls[-1][1] == {"text": "one", "media": {"media_ids": ["m1"]}}
