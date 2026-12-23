from types import SimpleNamespace

from PIL import Image

from content_agent.config import Settings
from content_agent.db import Store
from content_agent.pipeline import run_daily, x_thread
from content_agent.sources import Story
from content_agent.writer import DailyDraft


class FakeWriter:
    def pick(self, stories):
        return stories[0], "best"

    def write(self, story, text):
        return DailyDraft(
            angle="a", linkedin="LinkedIn body\n\nhttps://example.com/a",
            x_posts=["first part", "second part"], instagram_caption="caption #a #b #c",
            image_kicker="Agent harnesses", image_number="+8.6 pts",
        image_headline="Same model. Better harness.", image_subline="63.0% to 71.6% with identical weights",
        )


def test_run_daily_creates_three_drafts(tmp_path):
    settings = Settings(data_dir=tmp_path)
    store = Store(settings.db_path)
    stories = [Story("T", "https://example.com/a", "Lab", "s", None, 1.0)]
    batch_id = run_daily(settings, store, writer=FakeWriter(), stories=stories, article_fetcher=lambda u: "text")
    posts = {p["platform"]: p for p in store.posts_for_batch(batch_id)}
    assert set(posts) == {"linkedin", "x", "instagram"}
    assert x_thread(posts["x"]) == ["first part", "second part"]
    img = Image.open(settings.media_dir / posts["instagram"]["image_path"])
    assert img.format == "JPEG" and img.size == (1080, 1350)
    wide = Image.open(settings.media_dir / posts["linkedin"]["image_path"])
    assert wide.format == "JPEG" and wide.size == (1200, 675)
    assert store.seen("https://example.com/a")
    import json
    picks = {pl: json.loads(p["extra"])["attach_image"] for pl, p in posts.items()}
    assert picks == {"linkedin": True, "x": False, "instagram": True}
    # LinkedIn and X share the wide card; Instagram gets the portrait one.
    assert posts["linkedin"]["image_path"] == posts["x"]["image_path"] != posts["instagram"]["image_path"]


def test_run_daily_skips_seen(tmp_path):
    settings = Settings(data_dir=tmp_path)
    store = Store(settings.db_path)
    store.mark_seen("https://example.com/a")
    stories = [Story("T", "https://example.com/a", "Lab", "s", None, 1.0)]
    try:
        run_daily(settings, store, writer=FakeWriter(), stories=stories)
    except RuntimeError as e:
        assert "no new stories" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_run_daily_only_due_platforms(tmp_path):
    settings = Settings(data_dir=tmp_path)
    store = Store(settings.db_path)
    stories = [Story("T", "https://example.com/b", "Lab", "s", None, 1.0)]
    batch_id = run_daily(settings, store, writer=FakeWriter(), stories=stories,
                         article_fetcher=lambda u: "text", platforms=["x"])
    assert [p["platform"] for p in store.posts_for_batch(batch_id)] == ["x"]
