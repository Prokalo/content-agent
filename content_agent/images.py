"""Render the picture cards in the signature "frame" style.

Every card uses the same system so people recognise the posts before they read them:
- the prokalo.ai palette: near-black green background, ivory text, and the
  teal -> emerald -> lime gradient;
- a thin gradient frame with heavier corner ticks;
- one big number, a short headline, one line of proof, the name at the bottom.

Two sizes are rendered from the same card:
- "portrait" 1080x1350 for Instagram (4:5, the tallest feed size; JPEG only);
- "wide" 1200x675 for LinkedIn and X (16:9 shows uncropped on both).

Fonts ship with the package (content_agent/fonts, SIL Open Font License), so the
cards look the same on any machine.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).parent / "fonts"
FONTS = {
    "number": "InterDisplay-Light.otf",
    "headline": "InterDisplay-SemiBold.otf",
    "body": "Inter-Regular.otf",
    "label": "LiberationMono-Regular.ttf",
    "name": "LiberationMono-Bold.ttf",
}

SIZES = {"portrait": (1080, 1350), "wide": (1200, 675)}
PLATFORM_SIZE = {"instagram": "portrait", "linkedin": "wide", "x": "wide"}

# prokalo.ai palette (Prokalo/prokalo-web app/globals.css and prokalo-mark.svg)
BG = (8, 12, 11)          # #080C0B
TEXT = (243, 245, 242)    # #F3F5F2 ivory
MUTED = (165, 179, 173)   # #A5B3AD
GRADIENT = [(0.0, (0, 191, 165)),     # #00BFA5 teal
            (0.52, (54, 245, 162)),   # #36F5A2 emerald
            (1.0, (196, 255, 112))]   # #C4FF70 lime

NAME = "ELIAS ARELLANO"


@dataclass
class Card:
    headline: str
    subline: str
    source: str
    kicker: str = ""
    number: str = ""
    issue: int | None = None


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FONTS[kind]), size)


def _wrap(d: ImageDraw.ImageDraw, text: str, f, width: float) -> list[str]:
    if "\n" in text:
        return [ln for part in text.split("\n") for ln in _wrap(d, part, f, width)]
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if d.textlength(trial, font=f) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit(d, text: str, kind: str, max_size: int, width: float, max_lines: int, min_size: int = 24):
    """Largest font size (stepping down by 4) at which the text fits in max_lines."""
    size = max_size
    while True:
        f = font(kind, size)
        lines = _wrap(d, text, f, width)
        widest = max((d.textlength(ln, font=f) for ln in lines), default=0)
        if (len(lines) <= max_lines and widest <= width) or size <= min_size:
            return f, lines[:max_lines]
        size -= 4


def _mix(t: float) -> tuple[int, int, int]:
    for (a, ca), (b, cb) in zip(GRADIENT, GRADIENT[1:]):
        if a <= t <= b:
            u = (t - a) / (b - a)
            return tuple(round(ca[i] + (cb[i] - ca[i]) * u) for i in range(3))
    return GRADIENT[-1][1]


def gradient(w: int, h: int) -> Image.Image:
    """Diagonal gradient across the card: mostly left to right, a little top to bottom."""
    extra = w // 4
    strip = Image.new("RGB", (w + extra, 1))
    px = strip.load()
    for x in range(w + extra):
        px[x, 0] = _mix(min(1.0, 0.8 * x / w))
    out = Image.new("RGB", (w, h))
    for y in range(h):
        off = round(y / h * extra)
        out.paste(strip.crop((off, 0, off + w, 1)), (0, y))
    return out


def _paint(img: Image.Image, grad: Image.Image, draw) -> None:
    """Draw shapes or text onto a mask and fill the mask with the gradient."""
    mask = Image.new("L", img.size, 0)
    draw(ImageDraw.Draw(mask))
    img.paste(grad, (0, 0), mask)


def _block(d, x: float, y: float, lines: list[str], f, fill, leading: float) -> float:
    for ln in lines:
        d.text((x, y), ln, font=f, fill=fill)
        y += leading
    return y


def draw_card(card: Card, size: str) -> Image.Image:
    # Collapse whitespace so a blank or newline-only field counts as empty.
    card = Card(headline=card.headline.strip(), subline=" ".join(card.subline.split()),
                source=" ".join(card.source.split()), kicker=" ".join(card.kicker.split()),
                number=" ".join(card.number.split()), issue=card.issue)
    W, H = SIZES[size]
    wide = size == "wide"
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    grad = gradient(W, H)

    m = int(min(W, H) * 0.06)
    tick = 26

    def frame(k):
        k.rectangle([m, m, W - m, H - m], outline=255, width=2)
        for x, y, sx, sy in [(m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)]:
            k.line([x - sx * 14, y, x + sx * tick, y], fill=255, width=5)
            k.line([x, y - sy * 14, x, y + sy * tick], fill=255, width=5)

    _paint(img, grad, frame)

    p = m + int(min(W, H) * 0.06)          # inner padding
    label = font("label", 20)
    if card.kicker:
        kick = "// " + card.kicker.upper()
        _paint(img, grad, lambda k: k.text((p, p - 4), kick, font=label, fill=255))
    if card.issue:
        num = f"N.{card.issue:03d}"
        d.text((W - p - d.textlength(num, font=label), p - 4), num, font=label, fill=MUTED)

    top, bottom = p + 40, H - p - 40         # space between the label row and the name row
    body = font("body", 24 if wide else 30)
    body_lead = body.size * 1.45

    if wide and card.number:
        # number on the left, words on the right
        nf, nl = _fit(d, card.number, "number", int(H * 0.30), W * 0.45, 1, min_size=40)
        nbox = nf.getbbox(nl[0])
        tx, tw = int(W * 0.56), W - int(W * 0.56) - p
        hf, hl = _fit(d, card.headline, "headline", 52, tw, 3, min_size=32)
        sl = _wrap(d, card.subline, body, tw)[:4]
        text_h = len(hl) * hf.size * 1.15 + 16 + len(sl) * body_lead
        ty = (top + bottom) / 2 - text_h / 2
        ny = (top + bottom) / 2 - (nbox[1] + nbox[3]) / 2
        _paint(img, grad, lambda k: k.text((p, ny), nl[0], font=nf, fill=255))
    else:
        tx, tw = p, W - 2 * p
        if wide:
            hf, hl = _fit(d, card.headline, "headline", 64, tw, 2)
            tw = int(W * 0.72)  # keep the proof line to a comfortable reading width
        else:
            hf, hl = _fit(d, card.headline, "headline", 72 if card.number else 96, tw, 3)
        sl = _wrap(d, card.subline, body, tw)[:4]
        text_h = len(hl) * hf.size * 1.15 + 16 + len(sl) * body_lead
        if card.number:
            nf, nl = _fit(d, card.number, "number", int(H * 0.22), tw, 1, min_size=40)
            nbox = nf.getbbox(nl[0])
            gap = int(H * 0.05)
            block_h = nbox[3] + gap + text_h
            ny = (top + bottom) / 2 - block_h / 2
            _paint(img, grad, lambda k: k.text((p, ny), nl[0], font=nf, fill=255))
            ty = ny + nbox[3] + gap
        else:
            ty = (top + bottom) / 2 - text_h / 2

    ty = _block(d, tx, ty, hl, hf, TEXT, hf.size * 1.15) + 16
    _block(d, tx, ty, sl, body, MUTED, body_lead)

    fy = H - p
    d.text((p, fy - 24), NAME, font=font("name", 22), fill=TEXT)
    src = "src: " + card.source
    d.text((W - p - d.textlength(src, font=label), fy - 22), src, font=label, fill=MUTED)
    return img


def render_cards(card: Card, out_dir: Path) -> dict[str, Path]:
    """Render both sizes and return {"portrait": path, "wide": path}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for size in SIZES:
        # Random file name: the media URL is public (Instagram must fetch it), so it must not be guessable.
        path = out_dir / f"{uuid.uuid4().hex}.jpg"
        draw_card(card, size).save(path, "JPEG", quality=90)
        paths[size] = path
    return paths
