from datetime import date

from content_agent.platforms.source_post import in_article, instagram_text, linkedin_text, source_line, validate
from source_sample import ARTICLE, POST


def test_sample_passes_and_texts_are_fixed():
    assert validate(POST) == [] and in_article(ARTICLE)(POST) == []
    li = linkedin_text(POST, "https://www.anthropic.com/news/model-hardware-standard-arm")
    assert li.split("\n\n")[0] == POST.linkedin_hook
    assert li.endswith("Source: https://www.anthropic.com/news/model-hardware-standard-arm")
    ig = instagram_text(POST, "Anthropic", date(2026, 12, 16))
    assert ig.endswith("Source: Anthropic, Dec 16") and "#" not in ig
    assert source_line("https://www.anthropic.com/news/x", date(2026, 12, 16)) == "anthropic.com · Dec 16, 2026"


def test_quote_must_be_in_the_article():
    bad = POST.model_copy(update={"key_quote": "with strict limits for every device.", "circle_phrase": "one interface"})
    problems = " ".join(in_article(ARTICLE)(bad))
    assert "key_quote is not copied exactly" in problems and "circle_phrase is not in the article" in problems
    curly = POST.model_copy(update={"key_quote": "with safety limits set for each\u00a0device."})
    assert in_article(ARTICLE)(curly) == []


def test_voice_and_style_checks():
    bad = POST.model_copy(update={
        "linkedin_hook": "Anthropic announced a hardware standard.", "linkedin_why": "Devices have limits.",
        "linkedin_wider": "Tools should work this way.", "linkedin_close": "It is a preview.", "opinion": "Limits matter.",
        "instagram_hook": "Game-changer for robots \U0001F916", "instagram_why": "Limits matter #AI",
        "note": "one\ntwo\nthree", "circle_phrase": "interface",
    })
    problems = " ".join(validate(bad))
    for word in ("LinkedIn text never speaks in the first person", "Instagram text never speaks", "banned phrase",
                 "emoji", "hashtag", "more than 2 lines", "needs 2 to 4"):
        assert word in problems
