import json

from PIL import Image

from content_agent.config import Settings
from content_agent.db import Store
from content_agent.image_gen import MockImages
from content_agent.pipeline import run_daily, x_thread
from content_agent.platforms.instagram import InstagramPost
from content_agent.platforms.linkedin import LinkedInPost
from content_agent.platforms.x import XPost
from content_agent.sources import Story
from instagram_sample import POST as IG
from linkedin_sample import POST as LI

X = XPost(hook="Long agent turns can now resume.", core_point="A cut-off turn returns its finished blocks and a "
          "token; send both back within 24 hours to continue.", closer="Cap your resumes.")


class FakeWriter:
    def __init__(self):
        self.asked = []

    def pick(self, stories):
        return stories[0], "best"

    def generate(self, schema, validators, user, task, effort="medium"):
        self.asked.append(schema)
        post = {LinkedInPost: LI, XPost: X, InstagramPost: IG}[schema]
        assert all(v(post) == [] for v in validators)
        return post


def fake_render(html, platform, png_path):
    size = (1200, 1200) if platform == "linkedin" else (1080, 1350)
    assert "<html" in html and f'class="frame {platform}"' in html
    Image.new("RGB", size, (8, 10, 16)).save(png_path, "PNG")
    return png_path


def run(tmp_path, **kw):
    settings = Settings(data_dir=tmp_path)
    store = Store(settings.db_path)
    stories = [Story("T", "https://example.com/a", "Claude docs", "s", None, 1.0)]
    writer = FakeWriter()
    batch_id = run_daily(settings, store, writer=writer, stories=stories, article_fetcher=lambda u: "text",
                         images=MockImages(), render=fake_render, **kw)
    return settings, store, writer, {p["platform"]: p for p in store.posts_for_batch(batch_id)}


def test_run_daily_creates_three_drafts(tmp_path):
    settings, store, writer, posts = run(tmp_path / "a")
    assert set(posts) == {"linkedin", "x", "instagram"}
    assert x_thread(posts["x"]) == [posts["x"]["body"]] and posts["x"]["image_path"] is None
    assert posts["x"]["body"].startswith("Long agent turns can now resume.\n\n")
    assert posts["linkedin"]["body"].endswith("Source: https://example.com/a")
    assert posts["instagram"]["body"].endswith("Source: Claude docs")
    ig = Image.open(settings.media_dir / posts["instagram"]["image_path"])
    assert ig.format == "JPEG" and ig.size == (1080, 1350)
    li = Image.open(settings.media_dir / posts["linkedin"]["image_path"])
    assert li.format == "JPEG" and li.size == (1200, 1200)
    extras = {pl: json.loads(p["extra"]) for pl, p in posts.items()}
    assert {pl: e["attach_image"] for pl, e in extras.items()} == {"linkedin": True, "x": False, "instagram": True}
    assert extras["instagram"]["mock_image"] is True and extras["linkedin"]["fields"]["edges"][0]["from"] == "req"
    assert store.seen("https://example.com/a")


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
    _, _, writer, posts = run(tmp_path / "b", platforms=["x"])
    assert list(posts) == ["x"] and writer.asked == [XPost]
