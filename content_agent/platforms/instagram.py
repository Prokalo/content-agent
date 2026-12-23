"""Instagram, in two layers.

Layer 1: an image model draws one focal picture with no text, from the locked brand
style prefix plus the subject Claude names (image_gen.py).
Layer 2: that picture goes into the BaseFrame at 1080x1350 with the scrim and the
headline, which code sets in the brand font (frame.py). The image model never draws text.

The caption is assembled by code from four fields, always in the same order.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ..brand import tokens
from ..generation import banned_phrases, clean, empty, no_dashes, no_emoji, no_hashtags, no_urls, too_long, too_many_words


class InstagramPost(BaseModel):
    category: str = Field(description="topic tag for the badge, 1 or 2 words, e.g. Agents")
    headline: str = Field(description="3 to 6 big words set on the picture, at most 60 characters")
    what_it_is: str = Field(description="what it is, at most 2 sentences and 220 characters")
    how_to_implement: list[str] = Field(description="3 or 4 steps to try it, each at most 15 words")
    image_subject: str = Field(description="the one object or scene for the picture, as a short visual description "
                                           "with no words, letters, logos or screens with text, at most 200 characters")


LIMITS = {"category": 20, "headline": 60, "what_it_is": 220, "image_subject": 200}
WORDS_IN_PICTURE = re.compile(r"\b(text|words?|letters?|caption|logo|label|sign|says|reading|written)\b", re.I)


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


def validate(post: InstagramPost) -> list[str]:
    p: list[str] = []
    for name, limit in LIMITS.items():
        value = getattr(post, name)
        p += empty(name, value) + too_long(name, value, limit)
    if sentences(post.what_it_is) > 2:
        p.append(f"what_it_is has {sentences(post.what_it_is)} sentences; it allows 2")
    if not 3 <= len(post.how_to_implement) <= 4:
        p.append(f"how_to_implement has {len(post.how_to_implement)} steps; it needs 3 or 4")
    for i, step in enumerate(post.how_to_implement, 1):
        p += empty(f"step {i}", step) + too_many_words(f"step {i}", step, 15)
    if WORDS_IN_PICTURE.search(post.image_subject):
        p.append("image_subject asks for text in the picture; describe only objects, light and shapes")
    texts = [("headline", post.headline), ("what_it_is", post.what_it_is), ("image_subject", post.image_subject)]
    texts += [(f"step {i}", s) for i, s in enumerate(post.how_to_implement, 1)]
    for name, value in texts:
        for check in (no_hashtags, no_emoji, no_urls, no_dashes, banned_phrases):
            p += check(name, value)
    return p


STYLES = {"abstract": "instagram_style_prefix", "object": "instagram_style_prefix_object"}


def image_prompt(post: InstagramPost, style: str = "abstract") -> str:
    """Locked style prefix + subject + things to avoid. The Images API has no negative
    prompt parameter, so the negatives go at the end of the prompt.

    style "abstract": sleek abstract 3D render (the original spec).
    style "object": one recognizable real object, like a phone, robot or chip."""
    if style not in STYLES:
        raise ValueError(f"unknown image style {style!r}; use one of {sorted(STYLES)}")
    pr = tokens()["prompts"]
    return f"{pr[STYLES[style]]}\n\nSubject: {clean(post.image_subject)}\n\nAvoid: {pr['instagram_negative_prompt']}."


def assemble(post: InstagramPost, source_name: str = "") -> str:
    """The caption: headline, what it is, the steps, the source in words (captions can't link)."""
    lines = [clean(post.headline), "", clean(post.what_it_is), "", "How to try it:"]
    lines += [f"{i}. {clean(s)}" for i, s in enumerate(post.how_to_implement, 1)]
    if source_name:
        lines += ["", f"Source: {clean(source_name)}"]
    return "\n".join(lines)


SUBJECT_HINT = {
    "abstract": "image_subject: one striking object or scene that stands for the idea, described visually (materials, shape, light)",
    "object": "image_subject: one recognizable real-world object that stands for the idea, like a phone, a robot, a chip or a "
              "server, described visually (materials, shape, light)",
}


def instructions(style: str = "abstract") -> str:
    return (
        "Fill the Instagram fields for builders scrolling fast. headline: 3 to 6 plain, strong words set big on "
        "the picture. what_it_is: what the thing is, 1 or 2 sentences. how_to_implement: 3 or 4 short steps "
        f"someone can try this week. {SUBJECT_HINT[style]}; the picture has no words, letters, logos, screens or UI. "
        "No hashtags, emoji, links, or em or en dashes."
    )


INSTRUCTIONS = instructions("abstract")
