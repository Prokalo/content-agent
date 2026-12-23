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
