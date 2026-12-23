"""Render the Instagram card: a 1080x1350 JPEG (Instagram publishing accepts JPEG only)."""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1080, 1350
BG = (14, 17, 23)
ACCENT = (94, 234, 212)
TEXT = (240, 242, 245)
MUTED = (150, 158, 170)

FONT_CANDIDATES = {
    "bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
    "regular": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf"],
}


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES[kind]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    for width in range(40, 8, -1):
        lines = textwrap.wrap(text, width=width)
        if all(draw.textlength(line, font=font) <= max_width for line in lines):
            return lines
    return textwrap.wrap(text, width=8)


def render_card(headline: str, subline: str, source: str, handle: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(img)
    margin = 96

    d.rectangle([margin, 150, margin + 120, 162], fill=ACCENT)
    d.text((margin, 190), "APPLIED AI", font=_font("bold", 34), fill=ACCENT)

    y = 330
    hfont = _font("bold", 86)
    for line in _wrap(d, headline, hfont, WIDTH - 2 * margin):
        d.text((margin, y), line, font=hfont, fill=TEXT)
        y += 104

    y += 40
    sfont = _font("regular", 44)
    for line in _wrap(d, subline, sfont, WIDTH - 2 * margin):
        d.text((margin, y), line, font=sfont, fill=MUTED)
        y += 60

    ffont = _font("regular", 32)
    d.line([margin, HEIGHT - 190, WIDTH - margin, HEIGHT - 190], fill=(40, 46, 56), width=2)
    d.text((margin, HEIGHT - 160), handle, font=_font("bold", 34), fill=TEXT)
    d.text((margin, HEIGHT - 112), f"Source: {source}", font=ffont, fill=MUTED)

    # Random file name: the media URL is public (Instagram must fetch it), so it must not be guessable.
    path = out_dir / f"{uuid.uuid4().hex}.jpg"
    img.save(path, "JPEG", quality=90)
    return path
