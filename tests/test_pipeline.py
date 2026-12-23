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


class DiagramWriter(FakeWriter):
    def __init__(self, result):
        self.result = result

    def diagram(self, story, text, draft):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _run(tmp_path, writer, **settings_kw):
    settings = Settings(data_dir=tmp_path, **settings_kw)
    store = Store(settings.db_path)
    stories = [Story("T", "https://example.com/a", "Lab", "s", None, 1.0)]
    batch_id = run_daily(settings, store, writer=writer, stories=stories, article_fetcher=lambda u: "text")
    return settings, {p["platform"]: p for p in store.posts_for_batch(batch_id)}


def test_workflow_diagram_goes_still_to_instagram_and_moving_to_linkedin_and_x(tmp_path):
    import json
    from diagram_specs import WORKFLOW
    settings, posts = _run(tmp_path, DiagramWriter(WORKFLOW))
    assert posts["instagram"]["image_path"].endswith(".jpg")
    assert posts["linkedin"]["image_path"].endswith(".gif") and posts["x"]["image_path"] == posts["linkedin"]["image_path"]
    assert Image.open(settings.media_dir / posts["instagram"]["image_path"]).size == (1080, 1350)
    extra = json.loads(posts["linkedin"]["extra"])
    assert extra["diagram"] == "workflow" and extra["headline"] == "Fast agents need brakes"


def test_still_diagram_everywhere_when_animation_is_off(tmp_path):
    from diagram_specs import COMPARISON, WORKFLOW
    for i, (spec, kw) in enumerate(((WORKFLOW, {"animate": False}), (COMPARISON, {}))):
        _, posts = _run(tmp_path / str(i), DiagramWriter(spec), **kw)
        paths = {p["image_path"] for p in posts.values()}
        assert len(paths) == 1 and paths.pop().endswith(".jpg")


def test_falls_back_to_number_card(tmp_path):
    from content_agent.diagrams import Diagram
    from content_agent.writer import DraftError
    from diagram_specs import WORKFLOW
    for i, (writer, kw) in enumerate(((DiagramWriter(Diagram(kind="none")), {}), (DiagramWriter(DraftError("nope")), {}),
                                      (DiagramWriter(WORKFLOW), {"diagrams": False}))):
        settings, posts = _run(tmp_path / str(i), writer, **kw)
        assert Image.open(settings.media_dir / posts["linkedin"]["image_path"]).size == (1200, 675)
        assert Image.open(settings.media_dir / posts["instagram"]["image_path"]).size == (1080, 1350)
