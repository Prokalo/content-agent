"""BaseFrame: one HTML/CSS shell (templates/base_frame.html.j2) rendered to PNG by
headless Chromium through Playwright. Instagram puts the generated picture in it;
LinkedIn puts the code-drawn SVG diagram in it. Same mark, badge, footer and accent
rule on both, so every picture is recognisably the brand's.

Chromium comes from `python -m playwright install --with-deps chromium` (the
Dockerfile and CI do this). Building the HTML needs no browser, so it is tested
everywhere; the PNG step is tested where Chromium is installed.
"""

from __future__ import annotations

import base64
import mimetypes
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .brand import PACKAGE_DIR, asset_path, badge, tokens

FONT_DIR = PACKAGE_DIR / "fonts"
TEMPLATES = PACKAGE_DIR / "templates"
PLATFORMS = ("instagram", "linkedin")


class FrameRenderError(RuntimeError):
    """Chromium is missing or the page could not be rendered."""


def data_uri(path: Path, mime: str | None = None) -> str:
    mime = mime or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


@lru_cache(maxsize=1)
def _fonts() -> dict[str, str]:
    return {"syne": data_uri(FONT_DIR / "Syne-Variable.ttf", "font/ttf"),
            "plex_regular": data_uri(FONT_DIR / "IBMPlexMono-Regular.ttf", "font/ttf"),
            "plex_medium": data_uri(FONT_DIR / "IBMPlexMono-Medium.ttf", "font/ttf"),
            "caveat": data_uri(FONT_DIR / "Caveat-Variable.ttf", "font/ttf")}


@lru_cache(maxsize=1)
def _env() -> Environment:
    return Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html", "j2"]),
                       undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


def logo_uri() -> str | None:
    path = asset_path(tokens()["watermark"]["logo_svg_path"])
    return data_uri(path, "image/svg+xml") if path.is_file() else None


def build_html(platform: str, *, category: str, sequence: int, headline: str = "", image_data_uri: str = "",
               diagram_title: str = "", diagram_svg: str = "") -> str:
    """The frame's HTML for one picture. Text values are HTML-escaped; the SVG is
    inserted as markup because the diagram renderer builds it from escaped labels."""
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform!r}")
    t = tokens()
    return _env().get_template("base_frame.html.j2").render(
        tokens=t, layout=t["layout"][platform], platform=platform, fonts=_fonts(), logo_data_uri=logo_uri(),
        badge_text=badge(category, sequence), headline=headline, image_data_uri=image_data_uri,
        diagram_title=diagram_title, diagram_svg=diagram_svg)


def render_png(html: str, platform: str, out_path: Path) -> Path:
    """Render the HTML at the platform's exact size with headless Chromium."""
    layout = tokens()["layout"][platform]
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise FrameRenderError("playwright is not installed") from exc
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": layout["width_px"], "height": layout["height_px"]},
                                        device_scale_factor=1)
                page.set_content(html, wait_until="load")
                page.evaluate("document.fonts.ready")
                page.screenshot(path=str(out_path), type="png", full_page=False)
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise FrameRenderError(f"could not render the {platform} frame: {exc}") from exc
    return out_path


def chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            return Path(pw.chromium.executable_path).exists()
    except Exception:
        return False


def quote_markup(quote: str, circle: str = "") -> str:
    """The quote as HTML for the typed fallback: highlighted, with the circle phrase circled
    when it falls inside the quote. Everything is escaped first."""
    from markupsafe import escape
    q = str(escape(quote.strip()))
    c = str(escape(circle.strip())) if circle else ""
    if c and c.lower() in q.lower():
        i = q.lower().index(c.lower())
        q = q[:i] + '<span class="circled">' + q[i:i + len(c)] + "</span>" + q[i + len(c):]
    return f"<mark>{q}</mark>"


def build_source_html(platform: str, *, note: str, source_line: str, top_png: Path | None = None,
                      quote_png: Path | None = None, title: str = "", quote: str = "", circle: str = "") -> str:
    """The marked-up source picture. With screenshots it shows the real page; without them
    (the page couldn't be captured) it sets the quote in type with the same markup."""
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform!r}")
    t = tokens()
    sf = t["source_frame"]
    lines = [ln.strip() for ln in note.splitlines() if ln.strip()] or [note.strip()]
    return _env().get_template("source_frame.html.j2").render(
        tokens=t, sf=sf, size=sf[platform], layout=t["layout"][platform], platform=platform, fonts=_fonts(),
        logo_data_uri=logo_uri(), top_uri=data_uri(top_png, "image/png") if top_png else "",
        quote_uri=data_uri(quote_png, "image/png") if quote_png else "", title=title,
        quote_html=quote_markup(quote, circle), note_lines=lines, source_line=source_line)
