"""The daily run: collect -> pick -> write -> image -> store -> notify."""

from __future__ import annotations

import json
import logging

from .config import PLATFORMS, Settings
from .db import Store
from .images import render_card
from .notify import send_morning_ping
from .sources import collect
from .writer import Writer, fetch_article_text

log = logging.getLogger(__name__)

HANDLE = "Elias Arellano  |  AI engineering"

# Whether the picture card is attached by default. Instagram always needs it;
# LinkedIn posts with an image tend to stand out in the feed; X stays text-first,
# and you can tick the picture on for any X post on the approval page.
IMAGE_DEFAULTS = {"linkedin": True, "x": False, "instagram": True}


def run_daily(settings: Settings, store: Store, writer: Writer | None = None,
              stories=None, article_fetcher=fetch_article_text,
              platforms: list[str] | tuple[str, ...] = PLATFORMS) -> int:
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
    draft = writer.write(story, article_fetcher(story.url))

    image = render_card(draft.image_headline, draft.image_subline, story.source, HANDLE, settings.media_dir)

    batch_id = store.create_batch(story.title, story.url, story.source, draft.angle)
    picture = {"headline": draft.image_headline, "subline": draft.image_subline}
    if "linkedin" in platforms:
        store.add_post(batch_id, "linkedin", draft.linkedin,
                       {**picture, "attach_image": IMAGE_DEFAULTS["linkedin"]}, image_path=image.name)
    if "x" in platforms:
        store.add_post(batch_id, "x", "\n\n---\n\n".join(draft.x_posts),
                       {**picture, "thread": draft.x_posts, "attach_image": IMAGE_DEFAULTS["x"]}, image_path=image.name)
    if "instagram" in platforms:
        store.add_post(batch_id, "instagram", draft.instagram_caption,
                       {**picture, "attach_image": True}, image_path=image.name)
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


def alt_text(post_row) -> str:
    extra = json.loads(post_row["extra"] or "{}")
    return " ".join(x for x in (extra.get("headline", ""), extra.get("subline", "")) if x)[:300]


def x_thread(post_row) -> list[str]:
    """Split an X post body into thread parts. The body is the source of truth,
    since it may have been edited on the approval page; parts are separated by
    a line containing only ---."""
    return [part.strip() for part in post_row["body"].split("\n\n---\n\n") if part.strip()]
