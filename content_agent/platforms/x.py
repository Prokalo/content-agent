"""X: brief, direct text in three parts. No hashtags, emoji, links or picture."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..brand import x_max_chars
from ..generation import banned_phrases, clean, empty, no_dashes, no_emoji, no_hashtags, no_urls, too_long

LIMITS = {"hook": 85, "core_point": 150, "closer": 40}
TEMPLATE = "{hook}\n\n{core_point}\n\n{closer}"


class XPost(BaseModel):
    hook: str = Field(description="Opening line with the most concrete fact; at most 85 characters")
    core_point: str = Field(description="What happened and why it matters to people who build with AI; at most 150 characters")
    closer: str = Field(description="Short takeaway or question; at most 40 characters")


def assemble(post: XPost) -> str:
    return TEMPLATE.format(hook=clean(post.hook), core_point=clean(post.core_point), closer=clean(post.closer))


def validate(post: XPost) -> list[str]:
    p: list[str] = []
    for name, limit in LIMITS.items():
        value = getattr(post, name)
        p += empty(name, value) + too_long(name, value, limit)
        for check in (no_hashtags, no_emoji, no_urls, no_dashes, banned_phrases):
            p += check(name, value)
    text = assemble(post)
    if len(text) >= x_max_chars():
        p.append(f"the assembled post is {len(text)} characters; it must be under {x_max_chars()}")
    return p


INSTRUCTIONS = (
    "Fill the X post fields as the account owner, in the first person, around one opinion about the story "
    "(if the story brief gives today's opinion, use it). hook: your take, or the most concrete fact behind it. "
    "core_point: why you think so, for people who build with AI. closer: a short line of your own. "
    "Plain words, no hashtags, no emoji, no links, no em or en dashes."
)
