import re

from PIL import Image

from content_agent.images import BG, FONT_DIR, FONTS, GRADIENT, SIZES, Card, draw_card, font, render_cards

CARD = Card(headline="Same model.\nBetter harness.",
            subline="Identical weights scored 63.0% and 71.6% on Terminal-Bench. Only the harness changed.",
            source="Prime Intellect", kicker="Agent harnesses", number="+8.6 pts", issue=14)


def test_fonts_ship_with_the_package_and_have_licenses():
    for name in FONTS.values():
        assert (FONT_DIR / name).is_file()
        font(next(k for k, v in FONTS.items() if v == name), 20)  # loads without falling back
    licenses = {p.name for p in FONT_DIR.glob("LICENSE-*.txt")}
    assert {"LICENSE-Inter.txt", "LICENSE-LiberationMono.txt"} <= licenses
    for lic in licenses:
        assert "SIL OPEN FONT LICENSE Version 1.1" in (FONT_DIR / lic).read_text()


def test_render_cards_writes_both_sizes_with_unguessable_names(tmp_path):
    paths = render_cards(CARD, tmp_path)
    assert set(paths) == {"portrait", "wide"}
    for size, path in paths.items():
        assert re.fullmatch(r"[0-9a-f]{32}\.jpg", path.name)
        img = Image.open(path)
        assert img.format == "JPEG" and img.size == SIZES[size]


def _close(a, b, tol=40):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_card_uses_brand_background_and_gradient_frame():
    for size, (w, h) in SIZES.items():
        img = draw_card(CARD, size)
        assert img.getpixel((5, 5)) == BG                       # outside the frame
        assert img.getpixel((w // 2, h // 2 + 300 if size == "portrait" else h - 5)) == BG
        m = int(min(w, h) * 0.06)
        left = img.getpixel((m, h // 2))                         # frame, left edge: teal end
        right = img.getpixel((w - m, h // 2))                    # frame, right edge: lime end
        assert _close(left, GRADIENT[0][1], 60) and right[0] > left[0] + 60


def test_card_without_number_or_kicker_still_renders():
    plain = Card(headline="Open weights are catching up on agent benchmarks this quarter",
                 subline="Three open models now score within five points of the best closed model.",
                 source="Hugging Face")
    for size in SIZES:
        img = draw_card(plain, size)
        assert img.size == SIZES[size]


def test_long_text_stays_inside_the_frame():
    long = Card(headline="A " * 40, subline="word " * 80, source="Somewhere", kicker="Very long topic",
                number="1,234,567x", issue=999)
    for size, (w, h) in SIZES.items():
        img = draw_card(long, size)
        m = int(min(w, h) * 0.06)
        p = m + int(min(w, h) * 0.06)
        empty = tuple((c, c) for c in BG)
        # the band between the right edge of the text area and the frame stays empty,
        # and so does everything outside the frame and its corner ticks
        assert img.crop((w - p + 4, m + 30, w - m - 4, h - m - 30)).getextrema() == empty
        assert img.crop((w - m + 16, 0, w, h)).getextrema() == empty
        assert img.crop((0, h - m + 16, w, h)).getextrema() == empty


def test_blank_number_counts_as_no_number():
    for blank in (" ", "\n", " \t "):
        for size in SIZES:
            img = draw_card(Card(headline="Headline", subline="Proof.", source="Lab", number=blank), size)
            assert img.size == SIZES[size]


def test_every_bundled_font_has_a_license_file():
    from content_agent.images import FONT_DIR as D
    fonts = {p.name for p in D.iterdir() if p.suffix in (".otf", ".ttf")}
    families = {"Inter": "LICENSE-Inter.txt", "Liberation": "LICENSE-LiberationMono.txt",
                "Syne": "LICENSE-Syne.txt", "IBMPlex": "LICENSE-IBMPlexMono.txt"}
    for f in fonts:
        lic = next(v for k, v in families.items() if f.startswith(k))
        assert (D / lic).is_file()
