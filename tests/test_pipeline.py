import json

from PIL import Image

from content_agent.capture import CaptureError, SourceShots
from content_agent.config import Settings
from content_agent.db import Store
from content_agent.pipeline import run_daily, x_thread
from content_agent.platforms.source_post import SourcePost
from content_agent.platforms.x import XPost
from content_agent.sources import Story
from source_sample import ARTICLE, POST

X = XPost(hook="I think agent limits belong on the device.", core_point="Anthropic's hardware standard gives every "
          "device its own safety limits, and the agent works inside them.", closer="Not in the prompt.")


class FakeWriter:
    def __init__(self):
        self.asked, self.briefs = [], []

    def pick(self, stories):
        return stories[0], "best"

    def generate(self, schema, validators, user, task, effort="medium"):
        self.asked.append(schema)
        self.briefs.append(user)
        post = {SourcePost: POST, XPost: X}[schema]
        assert all(v(post) == [] for v in validators)
        return post


def fake_render(html, platform, png_path):
    size = (1200, 1200) if platform == "linkedin" else (1080, 1350)
    assert "<html" in html and f'class="frame {platform}"' in html
    Image.new("RGB", size, (250, 249, 245)).save(png_path, "PNG")
    return png_path


def fake_capture(url, quote, circle, out_dir):
    for n in ("top", "quote"):
        Image.new("RGB", (20, 10), (255, 255, 255)).save(out_dir / f"{n}.png")
    return SourceShots(top=out_dir / "top.png", quote=out_dir / "quote.png", title="T", circled=True)


def failing_capture(url, quote, circle, out_dir):
    raise CaptureError("blocked")


def run(tmp_path, capturer=fake_capture, **kw):
    settings = Settings(data_dir=tmp_path)
    store = Store(settings.db_path)
    stories = [Story("T", "https://www.anthropic.com/news/a", "Anthropic", "s", None, 1.0)]
    writer = FakeWriter()
    batch_id = run_daily(settings, store, writer=writer, stories=stories, article_fetcher=lambda u: ARTICLE,
                         render=fake_render, capturer=capturer, **kw)
    return settings, store, writer, {p["platform"]: p for p in store.posts_for_batch(batch_id)}


def test_run_daily_creates_three_drafts(tmp_path):
    settings, store, writer, posts = run(tmp_path / "a")
    assert set(posts) == {"linkedin", "x", "instagram"}
    assert writer.asked == [SourcePost, XPost] and "Today's opinion: I think safety limits" in writer.briefs[1]
    assert x_thread(posts["x"]) == [posts["x"]["body"]] and posts["x"]["image_path"] is None
    assert posts["linkedin"]["body"].endswith("Source: https://www.anthropic.com/news/a")
    assert posts["instagram"]["body"].endswith("Source: Anthropic")
    ig = Image.open(settings.media_dir / posts["instagram"]["image_path"])
    assert ig.format == "JPEG" and ig.size == (1080, 1350)
    li = Image.open(settings.media_dir / posts["linkedin"]["image_path"])
    assert li.format == "JPEG" and li.size == (1200, 1200)
    extras = {pl: json.loads(p["extra"]) for pl, p in posts.items()}
    assert {pl: e["attach_image"] for pl, e in extras.items()} == {"linkedin": True, "x": False, "instagram": True}
    assert extras["linkedin"]["captured"] is True and extras["instagram"]["headline"] == POST.opinion
    assert store.seen("https://www.anthropic.com/news/a")


def test_capture_failure_falls_back_to_typed_quote(tmp_path):
    _, _, _, posts = run(tmp_path / "b", capturer=failing_capture)
    from content_agent.pipeline import typed_fallback
    assert typed_fallback(posts["linkedin"]) and typed_fallback(posts["instagram"]) and not typed_fallback(posts["x"])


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
    _, _, writer, posts = run(tmp_path / "c", platforms=["x"])
    assert list(posts) == ["x"] and writer.asked == [XPost]
