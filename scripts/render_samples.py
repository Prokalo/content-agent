"""Dry run with fixed sample posts: no Claude call, no OpenAI call, nothing published.

Writes outputs/sample/{x.txt, instagram.png, instagram.txt, linkedin.png, linkedin.txt}.
The Instagram focal picture is the stand-in from image_gen.MockImages unless
OPENAI_API_KEY is set, in which case one real picture is generated (billed by OpenAI).

    python scripts/render_samples.py [out_dir]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from content_agent import frame  # noqa: E402
from content_agent.image_gen import MockImages, OpenAIImages, data_uri  # noqa: E402
from content_agent.platforms import instagram as ig, linkedin as li, x as xp  # noqa: E402
from instagram_sample import POST as IG  # noqa: E402
from linkedin_sample import POST as LI  # noqa: E402

X = xp.XPost(hook="Long agent turns can now resume.",
             core_point="A cut-off turn returns its finished blocks and a token. Send both back within 24 hours "
                        "and Claude continues the same turn.",
             closer="Cap your resumes.")
SOURCE_URL = "https://platform.claude.com/docs/en/build-with-claude/resumption"


def main(out: Path) -> None:
    for name, post, check in (("X", X, xp.validate), ("LinkedIn", LI, li.validate), ("Instagram", IG, ig.validate)):
        problems = check(post)
        if problems:
            raise SystemExit(f"{name} sample fails its checks: {problems}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "x.txt").write_text(xp.assemble(X) + "\n", encoding="utf-8")
    (out / "linkedin.txt").write_text(li.assemble(LI, SOURCE_URL) + "\n", encoding="utf-8")
    (out / "instagram.txt").write_text(ig.assemble(IG, "Claude docs") + "\n", encoding="utf-8")
    html = frame.build_html("linkedin", category=LI.category, sequence=1, diagram_title=LI.diagram_title,
                            diagram_svg=li.diagram_svg(LI))
    frame.render_png(html, "linkedin", out / "linkedin.png")
    key = os.environ.get("OPENAI_API_KEY", "")
    gen = OpenAIImages(key) if key else MockImages()
    html = frame.build_html("instagram", category=IG.category, sequence=1, headline=IG.headline,
                            image_data_uri=data_uri(gen.generate(ig.image_prompt(IG))))
    frame.render_png(html, "instagram", out / "instagram.png")
    print(f"wrote 5 files to {out} (Instagram picture: {'OpenAI' if key else 'stand-in'})")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "outputs" / "sample")
