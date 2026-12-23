"""Capture the story's own page, marked up like a person would: a highlighter stroke over
the key sentence and a hand-drawn circle around one short phrase.

Headless Chromium opens the page, hides cookie banners and pinned bars, finds the quote in
the page's text, draws the markup with plain DOM elements (js/mark_source.js), and takes two
screenshots: the top of the article (headline and hero) and the marked-up paragraph.
Nothing on the page is clicked and nothing is submitted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .brand import PACKAGE_DIR, tokens

JS = (PACKAGE_DIR / "js" / "mark_source.js").read_text(encoding="utf-8")
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36 content-agent")


class CaptureError(RuntimeError):
    """The page could not be opened, or the quote isn't on it."""


@dataclass
class SourceShots:
    top: Path | None      # headline and hero, or None if the page has no h1
    quote: Path           # the marked-up paragraph
    title: str
    circled: bool


QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'", "\u201c": '"', "\u201d": '"',
                        "\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u2013": "-", "\u2014": "-"})


def normalize(text: str) -> str:
    """The same normalization the page script uses, so a quote checked here is findable there."""
    return re.sub(r"\s+", " ", text.translate(QUOTES)).strip()


def contains(haystack: str, needle: str) -> bool:
    n = normalize(needle)
    return bool(n) and (n in normalize(haystack) or n.lower() in normalize(haystack).lower())


def capture_source(url: str, quote: str, circle: str, out_dir: Path, *, width: int = 1000,
                   top_height: int = 560, timeout_ms: int = 30000) -> SourceShots:
    colors = tokens()["colors"]
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise CaptureError("playwright is not installed") from exc
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": width, "height": 1200}, device_scale_factor=2,
                                        user_agent=USER_AGENT, locale="en-US")
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except PlaywrightError:
                    pass  # busy pages still render; carry on with what loaded
                page.evaluate("document.fonts.ready")
                found = page.evaluate(JS, {"quote": quote, "circle": circle or "",
                                           "highlight": "rgba(196,255,112,0.85)",
                                           "ink": colors["accent"]["deep"], "topHeight": top_height})
                if found.get("error"):
                    raise CaptureError(found["error"])
                page.wait_for_timeout(150)
                quote_png = out_dir / "source-quote.png"
                page.screenshot(path=str(quote_png), clip=found["quoteClip"], full_page=True)
                top_png = None
                if found.get("topClip"):
                    top_png = out_dir / "source-top.png"
                    page.screenshot(path=str(top_png), clip=found["topClip"], full_page=True)
                return SourceShots(top=top_png, quote=quote_png, title=found.get("title", ""),
                                   circled=bool(found.get("circled")))
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise CaptureError(f"could not capture {url}: {exc}") from exc
