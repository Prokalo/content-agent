from datetime import datetime, timezone
from pathlib import Path

import requests

from content_agent.sources import Source, collect, dedupe, parse_anthropic_news, parse_feed, Story

FIX = Path(__file__).parent / "fixtures"


def test_parse_feed_cleans_html():
    src = Source("Lab", "https://lab.example/rss", "rss", 1.0)
    stories = parse_feed(src, (FIX / "feed.xml").read_bytes())
    assert stories[0].title == "New agent harness released"
    assert stories[0].summary == "A harness for long-running agents."
    assert stories[0].published.year == 2026


def test_parse_anthropic_news_skips_index_link():
    src = Source("Anthropic News", "https://www.anthropic.com/news", "anthropic_news", 1.0)
    stories = parse_anthropic_news(src, (FIX / "anthropic_news.html").read_text())
    urls = [s.url for s in stories]
    assert "https://www.anthropic.com/news/expanding-safeguards-ai-research" in urls
    assert "https://www.anthropic.com/news" not in urls


class FakeResp:
    def __init__(self, body: bytes, status=200):
        self.content, self.text, self.status_code = body, body.decode(), status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_collect_filters_old_and_survives_failures():
    good = Source("Lab", "https://lab.example/rss", "rss", 1.0)
    bad = Source("Down", "https://down.example/rss", "rss", 1.0)

    def fetch(url):
        if "down" in url:
            return FakeResp(b"", 500)
        return FakeResp((FIX / "feed.xml").read_bytes())

    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    stories = collect([bad, good], max_age_hours=72, fetch=fetch, now=now)
    assert [s.url for s in stories] == ["https://lab.example/agent-harness"]


def test_dedupe_keeps_highest_weight():
    a = Story("t", "https://x.com/a?utm=1", "Newsletter", "", None, 0.5)
    b = Story("t", "https://x.com/a", "Lab", "", None, 1.0)
    assert [s.source for s in dedupe([a, b])] == ["Lab"]
