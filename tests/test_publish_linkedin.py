from types import SimpleNamespace

import pytest

from content_agent.config import Settings
from content_agent.db import Store
from content_agent.publishers import publish_post
from content_agent.publishers import linkedin


def test_little_text_escapes_but_keeps_hashtags():
    out = linkedin.to_little_text("Scores (63.0%) went up #AIAgents see a_b")
    assert out == "Scores \\(63.0%\\) went up #AIAgents see a\\_b"


def approved_post(tmp_path, platform="linkedin", body="Hello (world) #AI", dry_run=True):
    settings = Settings(data_dir=tmp_path, dry_run=dry_run, linkedin_access_token="tok",
                        linkedin_author_urn="urn:li:person:abc")
    store = Store(settings.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, platform, body)
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    return settings, store, pid


def test_dry_run_never_calls_api(tmp_path, monkeypatch):
    settings, store, pid = approved_post(tmp_path)
    monkeypatch.setattr(linkedin.requests, "post", lambda *a, **k: pytest.fail("API called in dry run"))
    assert publish_post(settings, store, pid) == "published"
    assert store.get_post(pid)["remote_id"] == "dry-run"
    assert publish_post(settings, store, pid) == "published"  # second call is a no-op


def test_live_publish_sends_expected_request(tmp_path, monkeypatch):
    settings, store, pid = approved_post(tmp_path, dry_run=False)
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return SimpleNamespace(status_code=201, headers={"x-restli-id": "urn:li:share:1"}, text="")

    monkeypatch.setattr(linkedin.requests, "post", fake_post)
    assert publish_post(settings, store, pid) == "published"
    assert sent["url"].endswith("/rest/posts")
    assert sent["headers"]["Linkedin-Version"] == "202611"
    assert sent["json"]["author"] == "urn:li:person:abc"
    assert sent["json"]["commentary"] == "Hello \\(world\\) #AI"
    assert store.get_post(pid)["remote_id"].endswith("urn:li:share:1/")


def test_api_error_marks_failed(tmp_path, monkeypatch):
    settings, store, pid = approved_post(tmp_path, dry_run=False)
    monkeypatch.setattr(linkedin.requests, "post",
                        lambda *a, **k: SimpleNamespace(status_code=401, headers={}, text="expired token"))
    assert publish_post(settings, store, pid) == "failed"
    assert "401" in store.get_post(pid)["error"]


def test_missing_settings_fail_cleanly(tmp_path):
    settings = Settings(data_dir=tmp_path, dry_run=False)
    store = Store(settings.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "linkedin", "x")
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    assert publish_post(settings, store, pid) == "failed"
    assert "LINKEDIN_ACCESS_TOKEN" in store.get_post(pid)["error"]


def test_image_is_uploaded_and_attached(tmp_path, monkeypatch):
    import json as _json
    settings = Settings(data_dir=tmp_path, dry_run=False, linkedin_access_token="tok",
                        linkedin_author_urn="urn:li:person:abc")
    store = Store(settings.db_path)
    (tmp_path / "media").mkdir()
    name = "b" * 32 + ".jpg"
    (tmp_path / "media" / name).write_bytes(b"\xff\xd8\xffjpeg")
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "linkedin", "Post", {"attach_image": True, "headline": "Same model.",
                                                  "subline": "Better harness."}, image_path=name)
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url, json))
        if "initializeUpload" in url:
            return SimpleNamespace(status_code=200, text="", headers={},
                                   json=lambda: {"value": {"uploadUrl": "https://upload.example/x",
                                                           "image": "urn:li:image:1"}})
        return SimpleNamespace(status_code=201, headers={"x-restli-id": "urn:li:share:2"}, text="")

    puts = []
    monkeypatch.setattr(linkedin.requests, "post", fake_post)
    monkeypatch.setattr(linkedin.requests, "put",
                        lambda url, data, timeout, headers: puts.append((url, data)) or SimpleNamespace(status_code=201, text=""))
    assert publish_post(settings, store, pid) == "published"
    assert calls[0][1] == {"initializeUploadRequest": {"owner": "urn:li:person:abc"}}
    assert puts == [("https://upload.example/x", b"\xff\xd8\xffjpeg")]
    assert calls[1][1]["content"] == {"media": {"id": "urn:li:image:1", "altText": "Same model. Better harness."}}


def test_image_skipped_when_unticked(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path, dry_run=False, linkedin_access_token="tok",
                        linkedin_author_urn="urn:li:person:abc")
    store = Store(settings.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "linkedin", "Post", {"attach_image": False}, image_path="c" * 32 + ".jpg")
    store.set_status(pid, "approved", publish_at="2026-01-01T00:00:00+00:00")
    sent = []
    monkeypatch.setattr(linkedin.requests, "post", lambda url, headers, json, timeout: sent.append(json) or
                        SimpleNamespace(status_code=201, headers={"x-restli-id": "urn:li:share:3"}, text=""))
    assert publish_post(settings, store, pid) == "published"
    assert len(sent) == 1 and "content" not in sent[0]
