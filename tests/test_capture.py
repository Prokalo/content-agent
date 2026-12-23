import pytest
from PIL import Image

from content_agent import capture, frame

needs_chromium = pytest.mark.skipif(not frame.chromium_available(), reason="Chromium is not installed")
FIXTURE = "tests/fixtures/source_page.html"


def test_normalize_matches_curly_and_spacing():
    assert capture.normalize("it\u2019s  a\u00a0“test”\n– ok") == "it's a \"test\" - ok"
    assert capture.contains("Lets agents control\ndifferent devices", "agents control different devices")
    assert not capture.contains("something else", "agents control")
    assert not capture.contains("anything", "   ")


@needs_chromium
def test_capture_marks_up_the_quote(tmp_path):
    from pathlib import Path
    url = Path(FIXTURE).resolve().as_uri()
    shots = capture.capture_source(url, "with safety limits set for each device.", "single interface", tmp_path)
    assert shots.circled and shots.title.startswith("Advancing")
    q = Image.open(shots.quote).convert("RGB")
    assert q.width > 900  # 2x scale
    lime = sum(1 for p in q.getdata() if p[1] > 230 and p[0] > 160 and p[2] < 150)
    assert lime > 500, "the highlighter stroke should be visible"
    assert shots.top is not None and Image.open(shots.top).height == 560 * 2


@needs_chromium
def test_missing_quote_raises(tmp_path):
    from pathlib import Path
    with pytest.raises(capture.CaptureError, match="not found"):
        capture.capture_source(Path(FIXTURE).resolve().as_uri(), "a sentence that is not there", "", tmp_path)


@needs_chromium
def test_highlight_keeps_text_dark(tmp_path):
    """The highlighter must sit under the text (multiply), not wash it out."""
    from pathlib import Path
    shots = capture.capture_source(Path(FIXTURE).resolve().as_uri(), "with safety limits set for each device.", "", tmp_path)
    q = Image.open(shots.quote).convert("RGB")
    lime = [(x, y) for y in range(q.height) for x in range(0, q.width, 3)
            if (lambda p: p[1] > 230 and p[0] > 160 and p[2] < 150)(q.getpixel((x, y)))]
    ys = sorted({y for _, y in lime})
    xs = [x for x, _ in lime]
    band = q.crop((min(xs), ys[0], max(xs), ys[-1]))
    darkest = min(sum(p) for p in band.getdata())
    assert darkest < 200, "text inside the highlight should stay dark"
