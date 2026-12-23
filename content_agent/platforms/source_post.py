"""The marked-up source post for LinkedIn and Instagram, in your own voice.

Claude reads the story and fills one schema: the sentence to highlight (copied exactly from
the article), a short phrase to circle, a handwritten note, and the post text for each
platform, written in the first person around one opinion. Code checks every field, confirms
the quote and the phrase are really in the article, and assembles the text from fixed
templates. The picture is the story's own page with that markup (capture.py, frame.py).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Callable
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from ..capture import contains
from ..generation import banned_phrases, clean, empty, no_dashes, no_emoji, no_hashtags, no_urls, too_long

FIRST_PERSON = re.compile(r"\b(I|I'm|I'd|I've|I'll|my|me|mine)\b")


class SourcePost(BaseModel):
    key_quote: str = Field(description="the one sentence (or part of one) to highlight, copied exactly from the article "
                                       "text, at most 220 characters")
    circle_phrase: str = Field(description="2 to 4 words to circle, copied exactly from the same paragraph as the quote, "
                                           "at most 40 characters")
    note: str = Field(description="your handwritten note beside it: what you'd scribble in the margin, at most 64 "
                                  "characters, one or two short lines separated by a newline")
    opinion: str = Field(description="your one opinion about this news, in the first person, one sentence, at most 160 "
                                     "characters")
    linkedin_hook: str = Field(description="LinkedIn first line: your take, at most 140 characters")
    linkedin_why: str = Field(description="1 to 3 sentences on why, in your own words, at most 400 characters")
    linkedin_wider: str = Field(description="1 or 2 sentences on what it means beyond this story, at most 280 characters")
    linkedin_close: str = Field(description="one closing sentence, at most 140 characters: what you'll watch or do")
    instagram_hook: str = Field(description="Instagram first line, at most 160 characters")
    instagram_why: str = Field(description="1 or 2 sentences, at most 220 characters")


LIMITS = {"key_quote": 220, "circle_phrase": 40, "note": 64, "opinion": 160, "linkedin_hook": 140,
          "linkedin_why": 400, "linkedin_wider": 280, "linkedin_close": 140, "instagram_hook": 160,
          "instagram_why": 220}
TEXT_FIELDS = ("note", "opinion", "linkedin_hook", "linkedin_why", "linkedin_wider", "linkedin_close",
               "instagram_hook", "instagram_why")


def validate(post: SourcePost) -> list[str]:
    p: list[str] = []
    for name, limit in LIMITS.items():
        value = getattr(post, name)
        p += empty(name, value) + too_long(name, value, limit)
    if len([ln for ln in post.note.splitlines() if ln.strip()]) > 2:
        p.append("note has more than 2 lines")
    if not 2 <= len(post.circle_phrase.split()) <= 4:
        p.append(f"circle_phrase has {len(post.circle_phrase.split())} words; it needs 2 to 4")
    for name in TEXT_FIELDS:
        value = getattr(post, name)
        for check in (no_hashtags, no_emoji, no_urls, no_dashes, banned_phrases):
            p += check(name, value)
    li = " ".join([post.opinion, post.linkedin_hook, post.linkedin_why, post.linkedin_wider, post.linkedin_close])
    if not FIRST_PERSON.search(li):
        p.append("the LinkedIn text never speaks in the first person; write it as your own take (I, my)")
    if not FIRST_PERSON.search(" ".join([post.instagram_hook, post.instagram_why])):
        p.append("the Instagram text never speaks in the first person; write it as your own take (I, my)")
    return p


def in_article(article_text: str) -> Callable[[SourcePost], list[str]]:
    """Checks that need the article: the quote and the circled phrase must be on the page."""
    def check(post: SourcePost) -> list[str]:
        p = []
        if article_text and not contains(article_text, post.key_quote):
            p.append("key_quote is not copied exactly from the article text; copy one sentence word for word")
        if article_text and not contains(article_text, post.circle_phrase):
            p.append("circle_phrase is not in the article text; copy 2 to 4 words exactly")
        return p
    return check


def linkedin_text(post: SourcePost, url: str) -> str:
    parts = [post.linkedin_hook, post.linkedin_why, post.linkedin_wider, post.linkedin_close]
    return "\n\n".join(clean(x) for x in parts if clean(x)) + f"\n\nSource: {url.strip()}"


def instagram_text(post: SourcePost, source_name: str, published: date | None = None) -> str:
    src = f"Source: {clean(source_name)}" + (f", {published.strftime('%b')} {published.day}" if published else "")
    return f"{clean(post.instagram_hook)}\n\n{clean(post.instagram_why)}\n\n{src}"


def source_line(url: str, published: date | None = None) -> str:
    host = urlparse(url).netloc.removeprefix("www.")
    return host + (f" · {published.strftime('%b')} {published.day}, {published.year}" if published else "")


INSTRUCTIONS = (
    "You write as the account owner, an AI engineer and founder, in the first person. Pick ONE opinion about "
    "this story and make every field serve it; don't summarize the news. key_quote: the single sentence from "
    "the article that best supports your opinion, copied word for word. circle_phrase: 2 to 4 words from the "
    "same paragraph that a reader's eye should land on, copied exactly. note: what you'd scribble in the "
    "margin, casual, lowercase is fine. LinkedIn: a first line with your take, why you think so, what it means "
    "beyond this story, and one closing line. Instagram: a shorter hook and why. Plain words, short sentences, "
    "no hashtags, emoji, links, or em or en dashes; the source link is added by code."
)
