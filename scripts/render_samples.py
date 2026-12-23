"""Dry run with fixed sample posts: no Claude call, nothing published.

Writes outputs/sample/{x.txt, linkedin.png, linkedin.txt, instagram.png, instagram.txt}.
The pictures capture the real story page and mark it up; if the page can't be reached,
they fall back to the typed quote, exactly as the daily run does.

    python scripts/render_samples.py [out_dir]
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from content_agent import frame  # noqa: E402
from content_agent.capture import CaptureError, capture_source  # noqa: E402
from content_agent.platforms import source_post as sp, x as xp  # noqa: E402
from source_sample import ARTICLE, POST  # noqa: E402

URL = "https://www.anthropic.com/news/model-hardware-standard-arm"
TITLE = "Advancing the Model Hardware Standard with Arm"
PUBLISHED = date(2026, 12, 16)
X = xp.XPost(hook="I think agent limits belong on the device, not in the prompt.",
             core_point="Anthropic's hardware standard gives every device its own safety limits, and the agent "
                        "works inside them.",
             closer="Every agent tool should.")


def main(out: Path) -> None:
    for name, problems in (("X", xp.validate(X)), ("source post", sp.validate(POST) + sp.in_article(ARTICLE)(POST))):
        if problems:
            raise SystemExit(f"{name} sample fails its checks: {problems}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "x.txt").write_text(xp.assemble(X) + "\n", encoding="utf-8")
    (out / "linkedin.txt").write_text(sp.linkedin_text(POST, URL) + "\n", encoding="utf-8")
    (out / "instagram.txt").write_text(sp.instagram_text(POST, "Anthropic", PUBLISHED) + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            shots = capture_source(URL, POST.key_quote, POST.circle_phrase, Path(tmp))
            how = "captured page"
        except CaptureError as exc:
            shots, how = None, f"typed quote ({exc})"
        for platform in ("linkedin", "instagram"):
            html = frame.build_source_html(platform, note=POST.note, source_line=sp.source_line(URL, PUBLISHED),
                                           top_png=shots.top if shots else None,
                                           quote_png=shots.quote if shots else None,
                                           title=TITLE, quote=POST.key_quote, circle=POST.circle_phrase)
            frame.render_png(html, platform, out / f"{platform}.png")
    print(f"wrote 5 files to {out} using the {how}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "outputs" / "sample")
