"""The daily run: collect -> pick -> write -> image -> store -> notify."""

from __future__ import annotations

import json
import logging

from .config import PLATFORMS, Settings
from .db import Store
from .diagrams import LayoutError, render_diagram
from .images import PLATFORM_SIZE, Card, render_cards
from .notify import send_morning_ping
from .sources import collect
from .writer import DraftError, Writer, fetch_article_text

log = logging.getLogger(__name__)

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
    article_text = article_fetcher(story.url)
    draft = writer.write(story, article_text)
    issue = store.next_issue_number()

    picture = {"headline": draft.image_headline, "subline": draft.image_subline}
    chosen = make_diagram(settings, writer, story, article_text, draft, issue)
    if chosen:
        diagram, images = chosen
        # Instagram takes JPEG only; LinkedIn and X get the moving version when there is one.
        files = {"instagram": images["still"], "linkedin": images.get("animated", images["still"]),
                 "x": images.get("animated", images["still"])}
        picture = {"headline": " ".join(diagram.title.split()), "subline": diagram.subtitle,
                   "diagram": diagram.kind}
    else:
        # One card, two sizes: portrait for Instagram, wide for LinkedIn and X.
        card = Card(headline=draft.image_headline, subline=draft.image_subline, source=story.source,
                    kicker=draft.image_kicker, number=draft.image_number, issue=issue)
        cards = render_cards(card, settings.media_dir)
        files = {p: cards[PLATFORM_SIZE[p]] for p in PLATFORMS}

    def image_for(platform: str) -> str:
        return files[platform].name

    batch_id = store.create_batch(story.title, story.url, story.source, draft.angle)
    if "linkedin" in platforms:
        store.add_post(batch_id, "linkedin", draft.linkedin,
                       {**picture, "attach_image": IMAGE_DEFAULTS["linkedin"]}, image_path=image_for("linkedin"))
    if "x" in platforms:
        store.add_post(batch_id, "x", "\n\n---\n\n".join(draft.x_posts),
                       {**picture, "thread": draft.x_posts, "attach_image": IMAGE_DEFAULTS["x"]},
                       image_path=image_for("x"))
    if "instagram" in platforms:
        store.add_post(batch_id, "instagram", draft.instagram_caption,
                       {**picture, "attach_image": True}, image_path=image_for("instagram"))
    store.mark_seen(story.url)

    names = ", ".join({"linkedin": "LinkedIn", "x": "X", "instagram": "Instagram"}[p] for p in platforms)
    send_morning_ping(settings, f"Today's drafts ({names}) are ready: {story.title}\n{settings.public_base_url}/")
    return batch_id


def make_diagram(settings: Settings, writer, story, article_text: str, draft, issue: int):
    """(diagram, images) when today's story gets a diagram, else None (use the number card).
    Any failure here falls back to the card, so the morning drafts still arrive."""
    if not settings.diagrams or not hasattr(writer, "diagram"):
        return None
    try:
        diagram = writer.diagram(story, article_text, draft)
        if diagram.kind == "none":
            return None
        return diagram, render_diagram(diagram, story.source, settings.media_dir, issue=issue,
                                       animated=settings.animate)
    except (DraftError, LayoutError) as exc:
        log.warning("no diagram today, using the number card: %s", exc)
        return None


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
