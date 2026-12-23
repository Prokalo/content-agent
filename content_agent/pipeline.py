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
from .image_gen import data_uri, from_settings
from .notify import send_morning_ping
from .platforms import instagram as ig, linkedin as li, x as xp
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
              images=None, render: Render = frame.render_png) -> int:
    """Create today's batch of drafts for the given platforms and return its id."""
    if not platforms:
        raise ValueError("no platforms to draft for")
    writer = writer or Writer(model=settings.claude_model)
    candidates = stories if stories is not None else collect()
    fresh = [s for s in candidates if not store.seen(s.url)][:25]
    if not fresh:
        raise RuntimeError("no new stories found today")

    story, reason = writer.pick(fresh)
    log.info("picked %s (%s): %s", story.title, story.source, reason)
    brief = story_brief(story, article_fetcher(story.url))
    seq = store.next_issue_number()
    posts: list[tuple[str, str, dict, str | None]] = []  # platform, body, extra, image

    if "linkedin" in platforms:
        post = writer.generate(li.LinkedInPost, [li.validate], brief, li.INSTRUCTIONS)
        html = frame.build_html("linkedin", category=post.category, sequence=seq,
                                diagram_title=post.diagram_title, diagram_svg=li.diagram_svg(post))
        posts.append(("linkedin", li.assemble(post, story.url),
                      {"headline": post.diagram_title, "subline": post.thesis, "attach_image": True,
                       "fields": post.model_dump(by_alias=True)},
                      render_frame(html, "linkedin", settings.media_dir, render)))
    if "x" in platforms:
        post = writer.generate(xp.XPost, [xp.validate], brief, xp.INSTRUCTIONS)
        posts.append(("x", xp.assemble(post), {"attach_image": False, "fields": post.model_dump()}, None))
    if "instagram" in platforms:
        post = writer.generate(ig.InstagramPost, [ig.validate], brief, ig.instructions(settings.image_style))
        gen = images or from_settings(settings)
        png = gen.generate(ig.image_prompt(post, settings.image_style))
        html = frame.build_html("instagram", category=post.category, sequence=seq, headline=post.headline,
                                image_data_uri=data_uri(png))
        posts.append(("instagram", ig.assemble(post, story.source),
                      {"headline": post.headline, "subline": post.what_it_is, "attach_image": True,
                       "mock_image": bool(getattr(gen, "is_mock", False)), "image_style": settings.image_style, "fields": post.model_dump()},
                      render_frame(html, "instagram", settings.media_dir, render)))

    angle = next((e.get("subline", "") for _, _, e, _ in posts if e.get("subline")), "")
    batch_id = store.create_batch(story.title, story.url, story.source, angle)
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


def is_mock(post_row) -> bool:
    return bool(json.loads(post_row["extra"] or "{}").get("mock_image"))


def alt_text(post_row) -> str:
    extra = json.loads(post_row["extra"] or "{}")
    return " ".join(x for x in (extra.get("headline", ""), extra.get("subline", "")) if x)[:300]


def x_thread(post_row) -> list[str]:
    """Split an X post body into thread parts. The body is the source of truth,
    since it may have been edited on the approval page; parts are separated by
    a line containing only ---."""
    return [part.strip() for part in post_row["body"].split("\n\n---\n\n") if part.strip()]
