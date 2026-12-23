import pytest
from PIL import Image

from content_agent import frame
from linkedin_sample import POST
from content_agent.platforms.linkedin import diagram_svg

needs_chromium = pytest.mark.skipif(not frame.chromium_available(), reason="Chromium is not installed")


def test_linkedin_html_has_brand_shell_and_escapes_text():
    html = frame.build_html("linkedin", category="claude api", sequence=3,
                            diagram_title="A <paused> turn & more", diagram_svg=diagram_svg(POST))
    assert "--canvas: #080C0B" in html and "--width: 1200px" in html and "--height: 1200px" in html
    assert "CLAUDE API // 03" in html and "PROKALO" in html and "prokalo.ai" in html
    assert "A &lt;paused&gt; turn &amp; more" in html
    assert "<svg" in html and "data:image/svg+xml;base64," in html  # diagram inline, logo embedded
    assert "fonts.googleapis.com" not in html and "data:font/ttf;base64," in html


def test_instagram_html_uses_its_layout_and_scrim():
    html = frame.build_html("instagram", category="agents", sequence=1, headline="AI that acts in code",
                            image_data_uri="data:image/png;base64,AAAA")
    assert "--width: 1080px" in html and "--height: 1350px" in html and "--pad: 56px" in html
    assert "linear-gradient(180deg, rgba(8,12,11,0) 45%" in html
    assert 'class="bg-art" src="data:image/png;base64,AAAA"' in html and "AGENTS // 01" in html


def test_unknown_platform():
    with pytest.raises(ValueError):
        frame.build_html("tiktok", category="a", sequence=1)


@needs_chromium
def test_renders_png_at_exact_size(tmp_path):
    html = frame.build_html("linkedin", category="agents", sequence=1, diagram_title=POST.diagram_title,
                            diagram_svg=diagram_svg(POST))
    png = frame.render_png(html, "linkedin", tmp_path / "li.png")
    im = Image.open(png)
    assert im.format == "PNG" and im.size == (1200, 1200)
    assert im.getpixel((600, 1198))[1] > 200  # bottom accent rule is the teal to lime gradient


def test_every_bundled_font_has_its_license():
    fonts = sorted(p.name for p in frame.FONT_DIR.iterdir() if p.suffix in (".ttf", ".otf"))
    assert fonts == ["Caveat-Variable.ttf", "IBMPlexMono-Medium.ttf", "IBMPlexMono-Regular.ttf", "Syne-Variable.ttf"]
    for lic in ("LICENSE-Syne.txt", "LICENSE-IBMPlexMono.txt", "LICENSE-Caveat.txt"):
        assert "SIL OPEN FONT LICENSE" in (frame.FONT_DIR / lic).read_text()


def test_frame_uses_only_the_prokalo_palette():
    html = frame.build_html("linkedin", category="agents", sequence=1, diagram_title="t", diagram_svg=diagram_svg(POST))
    for old in ("#5364FF", "#718CFF", "#4147E8", "#080A10", "83, 100, 255", "83,100,255"):
        assert old not in html
    assert "#00BFA5 0%, #36F5A2 50%, #C4FF70 100%" in html and "--text-primary: #F3F5F2" in html


def test_logo_is_the_palette_mark():
    import base64
    uri = frame.logo_uri()
    svg = base64.b64decode(uri.split(",", 1)[1]).decode()
    assert "#00BFA5" in svg and "#36F5A2" in svg and "#C4FF70" in svg
    assert "#00A7FF" not in svg and "#8B35FF" not in svg


def test_instagram_has_bigger_headline_and_logo():
    ig = frame.build_html("instagram", category="agents", sequence=1, headline="h", image_data_uri="data:image/png;base64,AAAA")
    li = frame.build_html("linkedin", category="agents", sequence=1, diagram_title="t", diagram_svg="<svg/>")
    assert "font-size: 88px" in ig and "height: 44px" in ig
    assert "height: 28px" in li and "height: 44px" not in li


def test_source_html_typed_fallback_escapes_and_circles():
    html = frame.build_source_html("instagram", note="limits live on the device,\nnot in the prompt.",
                                   source_line="anthropic.com · Dec 16, 2026", title="A <title>",
                                   quote="with safety limits set for each device & more", circle="safety limits")
    assert '<mark>with <span class="circled">safety limits</span> set for each device &amp; more</mark>' in html
    assert "A &lt;title&gt;" in html and "data:font/ttf;base64," in html and "Elias Arellano Campos" in html
    assert html.count('<span>limits live on the device,</span>') == 1 and "<span>not in the prompt.</span>" in html and "width: 1080px" in html


def test_source_html_with_screenshots(tmp_path):
    from PIL import Image
    top, quote = tmp_path / "t.png", tmp_path / "q.png"
    Image.new("RGB", (10, 10)).save(top); Image.new("RGB", (10, 10)).save(quote)
    html = frame.build_source_html("linkedin", note="n", source_line="s", top_png=top, quote_png=quote)
    assert html.count("data:image/png;base64,") == 2 and 'class="typed"' not in html and "height: 1200px" in html


@needs_chromium
def test_source_png_renders(tmp_path):
    html = frame.build_source_html("instagram", note="the limits live on the device", source_line="example.com",
                                   title="Title", quote="A quote to highlight.", circle="quote to")
    im = Image.open(frame.render_png(html, "instagram", tmp_path / "s.png"))
    assert im.size == (1080, 1350)
