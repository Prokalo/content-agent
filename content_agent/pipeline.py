"""The daily run: collect -> pick -> fill each platform's schema -> render -> store -> notify.

Claude only fills small, checked schemas (platforms/x.py, linkedin.py, instagram.py).
Code assembles every post's text and draws every picture inside the shared frame,
so the layout, fonts and brand marks never vary from day to day.
"""

from __future__ import annotations

import json
import logging
import tempfile
import uuid
from pathlib import Path
from typing import Callable

from PIL import Image

from . import frame
from .config import PLATFORMS, Settings
from .db import Store
from .notify import send_morning_ping
from .capture import CaptureError, capture_source
from .platforms import source_post as sp, x as xp
from .sources import collect
from .writer import Writer, fetch_article_text

log = logging.getLogger(__name__)

Render = Callable[[str, str, Path], Path]  # (html, platform, png_path) -> png_path


def story_brief(story, article_text: str) -> str:
    return (f"Title: {story.title}\nSource: {story.source}\nURL: {story.url}\n\nFeed summary: {story.summary}\n\n"
            f"Article text:\n{article_text or '(article text unavailable; use only the summary)'}\n\n"
            "Every fact must come from the story text above.")


def to_media(png: Path, media_dir: Path) -> str:
    """Save a rendered PNG as a JPEG under an unguessable name and return the name.
    JPEG because Instagram only publishes JPEG; LinkedIn and X take it too."""
    media_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    Image.open(png).convert("RGB").save(media_dir / name, "JPEG", quality=92, optimize=True)
    return name


def render_frame(html: str, platform: str, media_dir: Path, render: Render) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        return to_media(render(html, platform, Path(tmp) / f"{platform}.png"), media_dir)


def run_daily(settings: Settings, store: Store, writer: Writer | None = None,
              stories=None, article_fetcher=fetch_article_text,
              platforms: list[str] | tuple[str, ...] = PLATFORMS,
              render: Render = frame.render_png, capturer=capture_source) -> int:
    """Create today's batch of drafts for the given platforms and return its id.

    LinkedIn and Instagram share one marked-up source post: the story's own page with the
    key sentence highlighted, a phrase circled and a handwritten note. X is text only."""
    if not platforms:
        raise ValueError("no platforms to draft for")
    writer = writer or Writer(model=settings.claude_model)
    candidates = stories if stories is not None else collect()
    fresh = [s for s in candidates if not store.seen(s.url)][:25]
    if not fresh:
        raise RuntimeError("no new stories found today")

    story, reason = writer.pick(fresh)
    log.info("picked %s (%s): %s", story.title, story.source, reason)
    article = article_fetcher(story.url)
    brief = story_brief(story, article)
    published = story.published.date() if story.published else None
    posts: list[tuple[str, str, dict, str | None]] = []  # platform, body, extra, image
    opinion = ""

    visual = [p for p in ("linkedin", "instagram") if p in platforms]
    if visual:
        post = writer.generate(sp.SourcePost, [sp.validate, sp.in_article(article)], brief, sp.INSTRUCTIONS)
        opinion = post.opinion
        with tempfile.TemporaryDirectory() as tmp:
            shots = None
            try:
                shots = capturer(story.url, post.key_quote, post.circle_phrase, Path(tmp))
            except CaptureError as exc:
                log.warning("could not capture %s, using the typed version: %s", story.url, exc)
            for platform in visual:
                html = frame.build_source_html(
                    platform, note=post.note, source_line=sp.source_line(story.url, published),
                    top_png=shots.top if shots else None, quote_png=shots.quote if shots else None,
                    title=story.title, quote=post.key_quote, circle=post.circle_phrase)
                body = (sp.linkedin_text(post, story.url) if platform == "linkedin"
                        else sp.instagram_text(post, story.source, published))
                posts.append((platform, body,
                              {"headline": post.opinion, "subline": f"Highlighted: {post.key_quote}",
                               "attach_image": True, "captured": shots is not None, "fields": post.model_dump()},
                              render_frame(html, platform, settings.media_dir, render)))
    if "x" in platforms:
        x_brief = brief + (f"\n\nToday's opinion: {opinion}" if opinion else "")
        post = writer.generate(xp.XPost, [xp.validate], x_brief, xp.INSTRUCTIONS)
        posts.append(("x", xp.assemble(post), {"attach_image": False, "fields": post.model_dump()}, None))

    order = {"linkedin": 0, "x": 1, "instagram": 2}
    posts.sort(key=lambda p: order[p[0]])
    batch_id = store.create_batch(story.title, story.url, story.source, opinion)
    for platform, body, extra, image in posts:
        store.add_post(batch_id, platform, body, extra, image_path=image)
    store.mark_seen(story.url)

    names = ", ".join({"linkedin": "LinkedIn", "x": "X", "instagram": "Instagram"}[p] for p in platforms)
    send_morning_ping(settings, f"Today's drafts ({names}) are ready: {story.title}\n{settings.public_base_url}/")
    return batch_id


def wants_image(post_row) -> bool:
    if not post_row["image_path"]:
        return False
    if post_row["platform"] == "instagram":
        return True
    return bool(json.loads(post_row["extra"] or "{}").get("attach_image"))


def typed_fallback(post_row) -> bool:
    """True when the source page couldn't be captured and the picture sets the quote in type."""
    return json.loads(post_row["extra"] or "{}").get("captured") is False


def alt_text(post_row) -> str:
    extra = json.loads(post_row["extra"] or "{}")
    return " ".join(x for x in (extra.get("headline", ""), extra.get("subline", "")) if x)[:300]


def x_thread(post_row) -> list[str]:
    """Split an X post body into thread parts. The body is the source of truth,
    since it may have been edited on the approval page; parts are separated by
    a line containing only ---."""
    return [part.strip() for part in post_row["body"].split("\n\n---\n\n") if part.strip()]
