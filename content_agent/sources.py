"""Collect recent AI stories from lab blogs, newsletters and news feeds.

Lab blogs are the source of truth. Newsletters and news sites help find
stories, but the writer is told to state only facts present in the item it
is given, and every post links back to the original page.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

USER_AGENT = "content-agent/0.1 (+rss reader)"


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    kind: str  # "rss" or "anthropic_news"
    weight: float  # higher = more authoritative / more on-topic


SOURCES: tuple[Source, ...] = (
    Source("Anthropic News", "https://www.anthropic.com/news", "anthropic_news", 1.0),
    Source("OpenAI News", "https://openai.com/news/rss.xml", "rss", 1.0),
    Source("Google DeepMind", "https://deepmind.google/blog/rss.xml", "rss", 1.0),
    Source("Hugging Face", "https://huggingface.co/blog/feed.xml", "rss", 0.9),
    Source("Simon Willison", "https://simonwillison.net/atom/everything/", "rss", 0.8),
    Source("Latent Space", "https://www.latent.space/feed", "rss", 0.8),
    Source("Import AI", "https://importai.substack.com/feed", "rss", 0.7),
    Source("Interconnects", "https://www.interconnects.ai/feed", "rss", 0.7),
    Source("MarkTechPost", "https://www.marktechpost.com/feed/", "rss", 0.5),
)


@dataclass
class Story:
    title: str
    url: str
    source: str
    summary: str
    published: datetime | None
    weight: float

    def as_prompt_block(self, index: int) -> str:
        when = self.published.date().isoformat() if self.published else "unknown date"
        return (
            f"[{index}] {self.title}\n"
            f"Source: {self.source} ({when})\n"
            f"URL: {self.url}\n"
            f"Summary: {self.summary[:1200]}"
        )


def _clean(html: str) -> str:
    return " ".join(BeautifulSoup(html or "", "html.parser").get_text(" ").split())


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def parse_feed(source: Source, content: bytes) -> list[Story]:
    feed = feedparser.parse(content)
    stories = []
    for e in feed.entries:
        link = e.get("link")
        title = _clean(e.get("title", ""))
        if not link or not title:
            continue
        summary = _clean(e.get("summary", "") or e.get("description", ""))
        stories.append(Story(title, link, source.name, summary, _entry_time(e), source.weight))
    return stories


def parse_anthropic_news(source: Source, html: str) -> list[Story]:
    """Anthropic has no official RSS feed, so read article links off the news page."""
    soup = BeautifulSoup(html, "html.parser")
    stories, seen = [], set()
    for a in soup.select("a[href*='/news/']"):
        href = urljoin(source.url, a.get("href", ""))
        if href.rstrip("/") == source.url.rstrip("/") or href in seen:
            continue
        heading = a.find(["h2", "h3", "h4"])
        title = _clean(heading.get_text() if heading else a.get_text())
        if len(title) < 8:
            continue
        seen.add(href)
        stories.append(Story(title[:200], href, source.name, title, None, source.weight))
    return stories[:15]


Fetcher = Callable[[str], requests.Response]


def _default_fetch(url: str) -> requests.Response:
    return requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)


def collect(
    sources: Iterable[Source] = SOURCES,
    max_age_hours: int = 72,
    fetch: Fetcher = _default_fetch,
    now: datetime | None = None,
) -> list[Story]:
    """Fetch every source; one failing source never stops the run."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)
    out: list[Story] = []
    for src in sources:
        try:
            resp = fetch(src.url)
            resp.raise_for_status()
            items = (parse_anthropic_news(src, resp.text) if src.kind == "anthropic_news"
                     else parse_feed(src, resp.content))
        except Exception as exc:  # network errors, bad XML, layout changes
            log.warning("source %s failed: %s", src.name, exc)
            continue
        # Pages without dates (Anthropic) are kept; seen-story tracking drops repeats.
        out.extend(s for s in items if s.published is None or s.published >= cutoff)
    return dedupe(out)


def dedupe(stories: list[Story]) -> list[Story]:
    best: dict[str, Story] = {}
    for s in stories:
        key = s.url.split("?")[0].rstrip("/")
        if key not in best or s.weight > best[key].weight:
            best[key] = s
    return sorted(best.values(), key=lambda s: (s.weight, s.published or datetime.min.replace(tzinfo=timezone.utc)),
                  reverse=True)
