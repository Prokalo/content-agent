"""Diagram posts: a system, a workflow or a side-by-side comparison, drawn in the
same style as the picture cards (prokalo.ai palette, gradient frame, name at the bottom).

Claude never draws. It picks one of three fixed templates and fills in short labels
(the `Diagram` model below); this module lays the template out. If any label does
not fit, `render_diagram` raises `LayoutError` and the pipeline falls back to the
plain number card, so a bad layout never reaches the approval page.

Outputs:
- a 1080x1350 JPEG for every template (Instagram's API takes JPEG only);
- for workflows, also an 864x1080 animated GIF that lights up each step in turn
  (X allows GIFs up to 1280x1080; LinkedIn up to 250 frames).
"""

from __future__ import annotations

import math
import uuid
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel, Field

from .images import BG, MUTED, NAME, TEXT, font, gradient

SURF = (13, 19, 17)     # #0D1311
RAISED = (20, 30, 26)   # #141E1A
LINE = (38, 51, 46)     # #26332E
EMER = (54, 245, 162)   # #36F5A2
LIME = (196, 255, 112)  # #C4FF70
AMBER = (255, 202, 125)  # #FFCA7D, the site's warm accent, used for stops and pauses
W, H = 1080, 1350
GIF_SIZE = (864, 1080)
S = 2  # draw at 2x, then scale down for smooth edges

KINDS = ("architecture", "workflow", "comparison")


# --------------------------------------------------------------------- spec
class Node(BaseModel):
    title: str = Field(description="2 to 4 words, at most 28 characters")
    note: str = Field(default="", description="optional, at most 48 characters")


class Branch(BaseModel):
    answer: str = Field(description="the answer that leads to this side box, e.g. yes or no; at most 6 characters")
    title: str = Field(description="what happens on that answer, at most 24 characters")
    note: str = Field(default="", description="optional, at most 32 characters")
    tone: Literal["stop", "pause", "info"] = Field(description="stop or pause draw in the warm accent color")


class Step(BaseModel):
    title: str = Field(description="the step, at most 28 characters; a question if it has a branch")
    note: str = Field(default="", description="optional, at most 40 characters")
    branch: Branch | None = Field(default=None, description="set only when this step is a check with a side outcome")


class Workflow(BaseModel):
    steps: list[Step] = Field(description="3 to 6 steps in order")
    loop: bool = Field(description="true if the last step goes back to the first")
    aside: Node | None = Field(default=None, description="optional note that applies at any point")


class Side(BaseModel):
    label: str = Field(description="short tag above the column, at most 16 characters, e.g. BLOCKED")
    heading: str = Field(description="at most 30 characters")
    items: list[str] = Field(description="3 to 6 items, each at most 26 characters")
    tone: Literal["minus", "plus", "neutral"]


class Comparison(BaseModel):
    left: Side
    right: Side
    footnote: str = Field(default="", description="optional, at most 60 characters")
    flow_title: str = Field(default="", description="optional heading for a 2 or 3 step flow under the columns")
    flow: list[str] = Field(default_factory=list, description="0, 2 or 3 steps, each at most 26 characters")


class Architecture(BaseModel):
    input: Node = Field(description="what goes in, e.g. Task")
    core: Node = Field(description="the main component, e.g. the model")
    link_label: str = Field(description="label on the arrow from core to container, at most 20 characters")
    container_label: str = Field(description="name of the part around the core, at most 30 characters")
    parts: list[Node] = Field(description="2 or 3 parts inside the container")
    pills_label: str = Field(default="", description="optional caption for the pills, at most 26 characters")
    pills: list[str] = Field(default_factory=list, description="0 to 3 short tags, each at most 12 characters")
    loop_label: str = Field(default="", description="label on the arrow back to the core, at most 12 characters; empty for none")


class Diagram(BaseModel):
    kind: Literal["architecture", "workflow", "comparison", "none"] = Field(
        description="none when the story has no clear system, flow or comparison to draw")
    kicker: str = Field(default="", description="topic label, at most 24 characters")
    title: str = Field(default="", description="at most 48 characters; may contain one line break")
    subtitle: str = Field(default="", description="one sentence, at most 110 characters")
    stat_number: str = Field(default="", description="optional key figure from the story, at most 12 characters")
    stat_note: str = Field(default="", description="what the figure means, at most 110 characters")
    architecture: Architecture | None = None
    workflow: Workflow | None = None
    comparison: Comparison | None = None


LIMITS = {"kicker": 24, "title": 48, "subtitle": 110, "stat_number": 12, "stat_note": 110}


def validate_diagram(d: Diagram) -> list[str]:
    """Problems Claude should fix before the diagram is drawn (lengths and counts)."""
    if d.kind == "none":
        return []
    p: list[str] = []

    def check(name: str, value: str, limit: int, required: bool = True) -> None:
        if required and not value.strip():
            p.append(f"{name} is empty")
        elif len(value) > limit:
            p.append(f"{name} is {len(value)} characters; the limit is {limit}")

    for name, limit in LIMITS.items():
        check(name, getattr(d, name), limit, required=name in ("kicker", "title", "subtitle"))
    if d.stat_number.strip() and not d.stat_note.strip():
        p.append("stat_note is empty but stat_number is set")
    spec = getattr(d, d.kind)
    if spec is None:
        return p + [f"kind is {d.kind} but the {d.kind} section is missing"]
    if d.kind == "workflow":
        if not 3 <= len(spec.steps) <= 6:
            p.append("workflow needs 3 to 6 steps")
        for i, s in enumerate(spec.steps, 1):
            check(f"step {i} title", s.title, 28); check(f"step {i} note", s.note, 40, False)
            if s.branch:
                check(f"step {i} branch answer", s.branch.answer, 6); check(f"step {i} branch title", s.branch.title, 24)
                check(f"step {i} branch note", s.branch.note, 32, False)
        if spec.aside:
            check("aside title", spec.aside.title, 28); check("aside note", spec.aside.note, 60, False)
    elif d.kind == "comparison":
        for side in ("left", "right"):
            s = getattr(spec, side)
            check(f"{side} label", s.label, 16); check(f"{side} heading", s.heading, 30)
            if not 3 <= len(s.items) <= 6:
                p.append(f"{side} needs 3 to 6 items")
            for i, it in enumerate(s.items, 1):
                check(f"{side} item {i}", it, 26)
        check("footnote", spec.footnote, 60, False)
        if spec.flow and len(spec.flow) not in (2, 3):
            p.append("flow needs 0, 2 or 3 steps")
        for i, f in enumerate(spec.flow, 1):
            check(f"flow step {i}", f, 26)
    else:
        check("input title", spec.input.title, 28); check("core title", spec.core.title, 28)
        check("core note", spec.core.note, 70, False); check("link_label", spec.link_label, 20)
        check("container_label", spec.container_label, 30)
        if not 2 <= len(spec.parts) <= 3:
            p.append("architecture needs 2 or 3 parts")
        for i, part in enumerate(spec.parts, 1):
            check(f"part {i} title", part.title, 20); check(f"part {i} note", part.note, 48, False)
        if len(spec.pills) > 3:
            p.append("at most 3 pills")
        for i, pill in enumerate(spec.pills, 1):
            check(f"pill {i}", pill, 12)
        check("loop_label", spec.loop_label, 12, False)
    return p


class LayoutError(ValueError):
    """The diagram's text does not fit its template."""


# ------------------------------------------------------------------- canvas
class Canvas:
    def __init__(self) -> None:
        self.img = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.img)
        self.grad = gradient(W * S, H * S)
        self.anim: list[tuple[str, object]] = []  # geometry for the animated version

    def f(self, kind: str, size: float):
        return font({"disp": "headline", "light": "number", "body": "body", "mono": "label", "monob": "name"}[kind],
                    int(size * S))

    def sc(self, *v: float) -> list[float]:
        return [x * S for x in v]

    def paint(self, fn) -> None:
        mask = Image.new("L", self.img.size, 0)
        fn(ImageDraw.Draw(mask))
        self.img.paste(self.grad, (0, 0), mask)

    def tlen(self, s: str, kind: str, size: float) -> float:
        return self.d.textlength(s, font=self.f(kind, size)) / S

    def text(self, x, y, s, kind="body", size=24, fill=TEXT, anchor="la", grad=False) -> None:
        f = self.f(kind, size)
        if grad:
            self.paint(lambda k: k.text((x * S, y * S), s, font=f, fill=255, anchor=anchor))
        else:
            self.d.text((x * S, y * S), s, font=f, fill=fill, anchor=anchor)

    def wrap(self, s: str, kind: str, size: float, width: float) -> list[str]:
        out: list[str] = []
        for part in s.split("\n"):
            cur = ""
            for w in part.split():
                t = f"{cur} {w}".strip()
                if self.tlen(t, kind, size) <= width or not cur:
                    cur = t
                else:
                    out.append(cur)
                    cur = w
            if cur:
                out.append(cur)
        return out

    def fit_one(self, s: str, kind: str, size: float, width: float, min_size: float) -> float:
        """Largest size (down to min_size) at which s fits on one line, else LayoutError."""
        while size >= min_size:
            if self.tlen(s, kind, size) <= width:
                return size
            size -= 1
        raise LayoutError(f"'{s}' does not fit in {width:.0f}px")

    def lines(self, s: str, kind: str, size: float, width: float, max_lines: int) -> list[str]:
        ls = self.wrap(s, kind, size, width)
        if len(ls) > max_lines or any(self.tlen(x, kind, size) > width for x in ls):
            raise LayoutError(f"'{s}' needs more than {max_lines} lines")
        return ls

    def box(self, x, y, w, h, title=None, note="", border="line", fill=SURF, r=18, tsize=25, nsize=18,
            dashed=False) -> None:
        self.d.rounded_rectangle(self.sc(x, y, x + w, y + h), radius=r * S, fill=fill)
        if border == "grad":
            if dashed:
                self.paint(lambda k: self._dashrect(k, x, y, w, h))
            else:
                self.paint(lambda k: k.rounded_rectangle(self.sc(x, y, x + w, y + h), radius=r * S, outline=255,
                                                         width=2 * S))
        elif border == "amber":
            self.d.rounded_rectangle(self.sc(x, y, x + w, y + h), radius=r * S, outline=AMBER, width=2 * S)
        elif border:
            self.d.rounded_rectangle(self.sc(x, y, x + w, y + h), radius=r * S, outline=LINE, width=2 * S)
        if title:
            ts = self.fit_one(title, "disp", tsize, w - 28, 18)
            nl = self.lines(note, "body", nsize, w - 28, 2) if note else []
            th = ts * 1.2 + len(nl) * nsize * 1.3
            if th > h - 12:
                raise LayoutError(f"'{title}' does not fit its box")
            ty = y + h / 2 - th / 2
            self.text(x + w / 2, ty, title, "disp", ts, anchor="ma")
            ty += ts * 1.2
            for ln in nl:
                self.text(x + w / 2, ty, ln, "body", nsize, MUTED, anchor="ma")
                ty += nsize * 1.3

    def _dashline(self, k, a, b, dash=12, gap=9, width=2, fill=255) -> None:
        L = math.dist(a, b)
        n = 0.0
        while n < L:
            e = min(n + dash, L)
            p1 = (a[0] + (b[0] - a[0]) * n / L, a[1] + (b[1] - a[1]) * n / L)
            p2 = (a[0] + (b[0] - a[0]) * e / L, a[1] + (b[1] - a[1]) * e / L)
            k.line(self.sc(*p1, *p2), fill=fill, width=width * S)
            n += dash + gap

    def _dashrect(self, k, x, y, w, h) -> None:
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        for a, b in zip(pts, pts[1:]):
            self._dashline(k, a, b, 14, 10)

    def pill(self, cx, cy, s, fill=RAISED, color=TEXT, size=17) -> float:
        w = self.tlen(s, "monob", size) + 28
        h = size + 18
        self.d.rounded_rectangle(self.sc(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=h / 2 * S, fill=fill)
        self.text(cx, cy, s, "monob", size, color, anchor="mm")
        return w

    def diamond(self, cx, cy, w, h, title, note="") -> None:
        pts = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
        self.d.polygon([(px * S, py * S) for px, py in pts], fill=SURF, outline=LINE, width=2 * S)
        ts = self.fit_one(title, "disp", 22, w * 0.62, 16)
        if note:
            ns = self.fit_one(note, "body", 17, w * 0.82, 13)
            self.text(cx, cy - 12, title, "disp", ts, anchor="mm")
            self.text(cx, cy + 16, note, "body", ns, MUTED, anchor="mm")
        else:
            self.text(cx, cy, title, "disp", ts, anchor="mm")

    def arrow(self, pts, color=MUTED, dashed=False, grad=False, head=True) -> None:
        def draw(k, fill):
            for a, b in zip(pts, pts[1:]):
                if dashed:
                    self._dashline(k, a, b, 10, 8, 2, fill)
                else:
                    k.line(self.sc(*a, *b), fill=fill, width=2 * S)
            if head:
                (x1, y1), (x2, y2) = pts[-2], pts[-1]
                ang = math.atan2(y2 - y1, x2 - x1)
                L = 13
                tri = [(x2, y2), (x2 - L * math.cos(ang - .45), y2 - L * math.sin(ang - .45)),
                       (x2 - L * math.cos(ang + .45), y2 - L * math.sin(ang + .45))]
                k.polygon([(px * S, py * S) for px, py in tri], fill=fill)
        if grad:
            self.paint(lambda k: draw(k, 255))
        else:
            draw(self.d, color)

    def mark(self, x, y, tone: str, size=22) -> None:
        if tone == "plus":
            self.paint(lambda k: k.line(self.sc(x, y + size * .55, x + size * .38, y + size * .9, x + size,
                                                y + size * .15), fill=255, width=4 * S, joint="curve"))
        elif tone == "minus":
            self.d.line(self.sc(x + 2, y + 2, x + size - 2, y + size - 2), fill=AMBER, width=4 * S)
            self.d.line(self.sc(x + size - 2, y + 2, x + 2, y + size - 2), fill=AMBER, width=4 * S)
        else:
            self.d.ellipse(self.sc(x + 6, y + 6, x + size - 6, y + size - 6), fill=MUTED)

    # brand chrome, returns the y where the diagram may start
    def chrome(self, d: Diagram, source: str, issue: int | None) -> float:
        m, t = 34, 26

        def frame(k):
            k.rectangle(self.sc(m, m, W - m, H - m), outline=255, width=2 * S)
            for x, y, sx, sy in [(m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)]:
                k.line(self.sc(x - sx * 12, y, x + sx * t, y), fill=255, width=5 * S)
                k.line(self.sc(x, y - sy * 12, x, y + sy * t), fill=255, width=5 * S)
        self.paint(frame)
        p = 72
        self.text(p, p - 6, "// " + " ".join(d.kicker.split()).upper(), "mono", 19, grad=True)
        if issue:
            self.text(W - p, p - 6, f"N.{issue:03d}", "mono", 19, MUTED, anchor="ra")
        size = 54
        while True:
            try:
                tl = self.lines(d.title.strip(), "disp", size, W - 2 * p, 2)
                break
            except LayoutError:
                size -= 4
                if size < 40:
                    raise
        y = p + 34
        for ln in tl:
            self.text(p, y, ln, "disp", size)
            y += size * 1.12
        for ln in self.lines(d.subtitle, "body", 23, W - 2 * p, 2):
            self.text(p, y + 6, ln, "body", 23, MUTED)
            y += 31
        self.text(p, H - p + 6, NAME, "monob", 20, anchor="ls")
        src = "src: " + " ".join(source.split())
        self.text(W - p, H - p + 6, src, "mono", self.fit_one(src, "mono", 18, 560, 12), MUTED, anchor="rs")
        return y + 40

    def stat(self, number: str, note: str) -> float:
        """Draw the stat band at the bottom; return the y above it that the diagram may use."""
        if not number.strip():
            return 1220
        x, y, w, h = 100, 1050, 880, 150
        self.box(x, y, w, h, fill=RAISED)
        size = self.fit_one(number, "light", 58, 420, 34)
        self.text(x + 28, y + h / 2, number, "light", size, anchor="lm", grad=True)
        nx = x + 56 + self.tlen(number, "light", size)
        ls = self.lines(note, "body", 21, x + w - 28 - nx, 3)
        yy = y + h / 2 - len(ls) * 28 / 2 + 2
        for ln in ls:
            self.text(nx, yy, ln, "body", 21, MUTED)
            yy += 28
        return y - 34

    def still(self) -> Image.Image:
        return self.img.resize((W, H), Image.LANCZOS)


# ---------------------------------------------------------------- templates
def _workflow(c: Canvas, spec: Workflow, top: float, bottom: float) -> None:
    X, BW = 110, 420
    cx = X + BW / 2
    heights = [124 if s.branch else 80 for s in spec.steps]
    avail = bottom - top
    gap = (avail - sum(heights)) / max(1, len(heights) - 1)
    if gap < 26:
        raise LayoutError("too many steps for the space")
    gap = min(gap, 48)
    y = top + (avail - sum(heights) - gap * (len(heights) - 1)) / 2
    centers = []
    right_used = []
    for i, (s, h) in enumerate(zip(spec.steps, heights)):
        last = i == len(spec.steps) - 1
        cy = y + h / 2
        centers.append((y, h))
        if s.branch:
            c.diamond(cx, cy, BW - 20, h, s.title, s.note)
            c.anim.append(("dia", [(cx, y), (cx + (BW - 20) / 2, cy), (cx, y + h), (cx - (BW - 20) / 2, cy)]))
            tone = "amber" if s.branch.tone in ("stop", "pause") else "line"
            bh = 80
            c.box(650, cy - bh / 2, 320, bh, s.branch.title, s.branch.note, border=tone, tsize=23, nsize=17)
            right_used.append((cy - bh / 2, cy + bh / 2))
            c.arrow([(cx + (BW - 20) / 2, cy), (650, cy)], color=AMBER if tone == "amber" else MUTED)
            c.text(590, cy - 10, s.branch.answer.strip(), "mono", 16, MUTED, anchor="ms")
        else:
            c.box(X, y, BW, h, s.title, s.note, border="grad" if last else "line")
            c.anim.append(("box", (X, y, X + BW, y + h)))
        if not last:
            a, b = y + h, y + h + gap
            c.arrow([(cx, a), (cx, b)])
            c.anim.append(("seg", [(cx, a), (cx, b)]))
            if s.branch:
                cont = {"yes": "no", "no": "yes"}.get(s.branch.answer.strip().lower(), "")
                if cont:
                    c.text(cx + 12, (a + b) / 2, cont, "mono", 16, MUTED, anchor="lm")
        y += h + gap
    if spec.loop:
        (fy, fh), (ly, lh) = centers[0], centers[-1]
        pts = [(X, ly + lh / 2), (80, ly + lh / 2), (80, fy + fh / 2), (X, fy + fh / 2)]
        c.arrow(pts, dashed=True, grad=True)
        c.text(92, (fy + ly + lh) / 2, "loop", "mono", 16, MUTED, anchor="lm")
        c.anim.append(("seg", pts))
    if spec.aside:
        # the aside goes in the first free stretch of the right column
        need = 150
        free_from = top
        for a, b in sorted(right_used) + [(bottom, bottom)]:
            if a - free_from >= need + 20:
                c.box(650, free_from, 320, min(a - free_from - 20, 200), spec.aside.title, spec.aside.note,
                      fill=RAISED, tsize=23, nsize=18)
                break
            free_from = max(free_from, b + 20)
        else:
            raise LayoutError("no room for the aside")


def _comparison(c: Canvas, spec: Comparison, top: float, bottom: float) -> None:
    flow_h = 150 if spec.flow else 0
    col_bottom = bottom - flow_h
    h = col_bottom - top
    rows = max(len(spec.left.items), len(spec.right.items))
    row = min(72, (h - 110 - (30 if spec.footnote else 0)) / rows)
    if row < 44:
        raise LayoutError("too many items for the space")
    for side, x in (("left", 72), ("right", 560)):
        s: Side = getattr(spec, side)
        c.box(x, top, 448, h, border="amber" if s.tone == "minus" else ("grad" if s.tone == "plus" else "line"))
        c.pill(x + 224, top, s.label.strip().upper(), fill=BG,
               color=AMBER if s.tone == "minus" else (EMER if s.tone == "plus" else TEXT), size=18)
        c.text(x + 28, top + 40, s.heading, "disp", c.fit_one(s.heading, "disp", 25, 392, 18))
        for i, it in enumerate(s.items):
            yy = top + 100 + i * row
            c.mark(x + 30, yy, s.tone)
            c.text(x + 72, yy + 11, it, "body", c.fit_one(it, "body", 25, 350, 18), anchor="lm")
    if spec.footnote:
        c.text(560 + 28, col_bottom - 34, spec.footnote, "body", c.fit_one(spec.footnote, "body", 16, 392, 12), MUTED)
    vy = top + h / 2
    c.d.ellipse(c.sc(540 - 34, vy - 34, 540 + 34, vy + 34), fill=BG)
    c.paint(lambda k: k.ellipse(c.sc(540 - 34, vy - 34, 540 + 34, vy + 34), outline=255, width=2 * S))
    c.text(540, vy, "VS", "disp", 24, anchor="mm")
    if spec.flow:
        y = col_bottom + 28
        if spec.flow_title:
            c.text(72, y, spec.flow_title.strip().upper(), "monob", c.fit_one(spec.flow_title.upper(), "monob", 17, 936, 12), MUTED)
        n = len(spec.flow)
        gap = 18
        bw = (936 - gap * (n - 1)) / n
        for i, label in enumerate(spec.flow):
            x = 72 + i * (bw + gap)
            ls = c.lines(label, "disp", 22, bw - 24, 2)
            c.box(x, y + 32, bw, 88)
            ty = y + 32 + 44 - len(ls) * 26 / 2
            for ln in ls:
                c.text(x + bw / 2, ty, ln, "disp", 22, anchor="ma")
                ty += 26
            if i:
                c.arrow([(x - gap, y + 76), (x, y + 76)], grad=True)


def _architecture(c: Canvas, spec: Architecture, top: float, bottom: float) -> None:
    need = 76 + 48 + 130 + 92 + 280
    if bottom - top < need:
        raise LayoutError("not enough room for the architecture")
    y = top + (bottom - top - need) / 2
    c.box(390, y, 300, 76, spec.input.title, spec.input.note, tsize=25, nsize=17)
    c.arrow([(540, y + 76), (540, y + 124)])
    cy = y + 124
    c.box(230, cy, 620, 130, spec.core.title, spec.core.note, border="grad", tsize=32, nsize=19)
    ky = cy + 130 + 92
    c.arrow([(540, cy + 130), (540, ky)], grad=True)
    c.text(556, cy + 130 + 46, spec.link_label, "mono", c.fit_one(spec.link_label, "mono", 17, 300, 12), MUTED, anchor="lm")
    kh = bottom - ky
    c.box(100, ky, 880, kh, border="grad", dashed=True, fill=BG)
    lab = spec.container_label.strip().upper()
    c.pill(540, ky, lab, fill=BG, color=EMER, size=c.fit_one(lab, "monob", 17, 700, 12))
    n = len(spec.parts)
    gap = 26
    bw = (824 - gap * (n - 1)) / n
    ph = kh - (110 if spec.pills else 70)
    for i, part in enumerate(spec.parts):
        c.box(128 + i * (bw + gap), ky + 40, bw, ph, part.title, part.note, tsize=26, nsize=18)
    if spec.pills:
        py = ky + kh - 42
        widths = [c.tlen(p, "monob", 17) + 28 for p in spec.pills]
        total = sum(widths) + 12 * (len(widths) - 1)
        cap = spec.pills_label.strip()
        capw = c.tlen(cap, "body", 19) + 14 if cap else 0
        x = 540 - (total + capw) / 2
        if cap:
            c.text(x, py, cap, "body", 19, MUTED, anchor="lm")
            x += capw
        for p, w in zip(spec.pills, widths):
            c.pill(x + w / 2, py, p, color=EMER)
            x += w + 12
    if spec.loop_label.strip():
        pts = [(980, ky + kh / 2), (1014, ky + kh / 2), (1014, cy + 65), (850, cy + 65)]
        c.arrow(pts, dashed=True, grad=True)
        c.text(932, cy + 50, spec.loop_label, "mono", 16, MUTED, anchor="ms")


def draw(d: Diagram, source: str, issue: int | None = None) -> Canvas:
    if d.kind not in KINDS or getattr(d, d.kind) is None:
        raise LayoutError("nothing to draw")
    c = Canvas()
    top = c.chrome(d, source, issue)
    bottom = c.stat(d.stat_number, d.stat_note)
    {"workflow": _workflow, "comparison": _comparison, "architecture": _architecture}[d.kind](
        c, getattr(d, d.kind), top, bottom)
    return c


def animate(c: Canvas) -> list[Image.Image]:
    """Frames that light up each workflow step in turn and send a dot along each arrow."""
    base = c.img.resize(GIF_SIZE, Image.LANCZOS)
    k = GIF_SIZE[0] / W
    pal = base.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    frames = []

    def along(pts, t):
        L = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
        dist = t * sum(L)
        for (a, b), seg in zip(zip(pts, pts[1:]), L):
            if dist <= seg:
                return (a[0] + (b[0] - a[0]) * dist / seg, a[1] + (b[1] - a[1]) * dist / seg)
            dist -= seg
        return pts[-1]

    for kind, geo in c.anim:
        n = 7 if kind != "seg" else (12 if len(geo) > 2 else 4)
        for i in range(n):
            layer = Image.new("RGBA", GIF_SIZE, (0, 0, 0, 0))
            g = ImageDraw.Draw(layer)
            if kind == "box":
                x1, y1, x2, y2 = geo
                g.rounded_rectangle([x1 * k, y1 * k, x2 * k, y2 * k], radius=18 * k, outline=EMER + (255,), width=3)
            elif kind == "dia":
                g.polygon([(x * k, y * k) for x, y in geo], outline=EMER + (255,), width=3)
            else:
                pts = [(x * k, y * k) for x, y in geo]
                for j, (r, a) in enumerate([(7, 255), (5, 140), (4, 70)]):
                    x, y = along(pts, max(0.0, (i + 0.5) / n - j * 0.08))
                    g.ellipse([x - r, y - r, x + r, y + r], fill=(LIME if j == 0 else EMER) + (a,))
            halo = layer.filter(ImageFilter.GaussianBlur(7))
            fr = Image.alpha_composite(Image.alpha_composite(base.convert("RGBA"), halo), layer).convert("RGB")
            frames.append(fr.quantize(palette=pal, dither=Image.Dither.NONE))
    return frames


def render_diagram(d: Diagram, source: str, out_dir: Path, issue: int | None = None,
                   animated: bool = True) -> dict[str, Path]:
    """Render the diagram. Returns {"still": jpg} and, for workflows, {"animated": gif}.
    File names are random because /media/ is public."""
    c = draw(d, source, issue)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = {"still": out_dir / f"{uuid.uuid4().hex}.jpg"}
    c.still().save(out["still"], "JPEG", quality=92)
    if animated and d.kind == "workflow" and c.anim:
        frames = animate(c)
        out["animated"] = out_dir / f"{uuid.uuid4().hex}.gif"
        frames[0].save(out["animated"], save_all=True, append_images=frames[1:], duration=90, loop=0,
                       optimize=True, disposal=1)
    return out
