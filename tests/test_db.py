from content_agent.db import Store


def make_store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def test_batch_and_posts_roundtrip(tmp_path):
    s = make_store(tmp_path)
    b = s.create_batch("Title", "https://example.com/a", "Example", "angle")
    p = s.add_post(b, "linkedin", "hello", {"k": 1})
    assert s.latest_batch()["id"] == b
    assert s.get_post(p)["status"] == "draft"
    s.update_body(p, "edited")
    assert s.get_post(p)["body"] == "edited"


def test_claim_is_atomic(tmp_path):
    s = make_store(tmp_path)
    b = s.create_batch("T", "u", "src")
    p = s.add_post(b, "x", "body")
    assert s.claim_for_publishing(p) is False  # still a draft
    s.set_status(p, "approved", publish_at="2026-01-01T00:00:00+00:00")
    assert s.claim_for_publishing(p) is True
    assert s.claim_for_publishing(p) is False  # second claim fails


def test_due_posts_and_seen(tmp_path):
    s = make_store(tmp_path)
    b = s.create_batch("T", "u", "src")
    p = s.add_post(b, "x", "body")
    s.set_status(p, "approved", publish_at="2026-01-01T00:00:00+00:00")
    assert [r["id"] for r in s.due_posts("2026-01-02T00:00:00+00:00")] == [p]
    assert s.due_posts("2025-12-31T00:00:00+00:00") == []
    assert not s.seen("https://a")
    s.mark_seen("https://a")
    assert s.seen("https://a")


def test_edit_only_while_draft(tmp_path):
    s = make_store(tmp_path)
    b = s.create_batch("T", "u", "src")
    p = s.add_post(b, "x", "body")
    s.set_status(p, "approved", publish_at="2026-01-01T00:00:00+00:00")
    s.update_body(p, "changed")
    assert s.get_post(p)["body"] == "body"
