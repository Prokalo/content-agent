from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from content_agent import generation as g
from content_agent.brand import badge, tokens


class Item(BaseModel):
    text: str


class FakeMessages:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def parse(self, **kwargs):
        # copy the message list: the wrapper appends to the same list on each retry
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        stop, out = self.outputs.pop(0)
        return SimpleNamespace(stop_reason=stop, parsed_output=out, content=[{"type": "text", "text": "{}"}])


def client(outputs):
    m = FakeMessages(outputs)
    return SimpleNamespace(beta=SimpleNamespace(messages=m)), m


def short(item):
    return g.too_long("text", item.text, 5)


def test_passes_first_time_with_pinned_model_and_fallbacks():
    c, m = client([("end_turn", Item(text="ok"))])
    out = g.generate_validated(c, model="claude-opus-5-6", system="s", user="u", schema=Item, validators=[short])
    assert out.text == "ok" and len(m.calls) == 1
    call = m.calls[0]
    assert call["model"] == "claude-opus-5-6" and call["fallbacks"] == "default"
    assert "temperature" not in call  # Opus 5.6 rejects sampling settings


def test_retries_with_the_exact_problems_then_succeeds():
    c, m = client([("end_turn", Item(text="too long")), ("end_turn", Item(text="fine"))])
    out = g.generate_validated(c, model="m", system="s", user="u", schema=Item, validators=[short])
    assert out.text == "fine"
    feedback = m.calls[1]["messages"][-1]["content"]
    assert "text is 8 characters; the limit is 5" in feedback
    assert m.calls[1]["messages"][-2]["role"] == "assistant"


def test_gives_up_after_two_retries():
    c, m = client([("end_turn", Item(text="xxxxxxx"))] * 3)
    with pytest.raises(g.GenerationError, match="after 2 retries"):
        g.generate_validated(c, model="m", system="s", user="u", schema=Item, validators=[short])
    assert len(m.calls) == 3


def test_refusal_raises():
    c, _ = client([("refusal", None)])
    with pytest.raises(g.GenerationError):
        g.generate_validated(c, model="m", system="s", user="u", schema=Item, validators=[])


@pytest.mark.parametrize("check,text", [
    (g.no_emoji, "launch day \U0001F680"), (g.no_hashtags, "big news #AI"), (g.no_urls, "see https://x.co"),
    (g.no_dashes, "fast \u2014 cheap"), (g.banned_phrases, "Let's dive in to agents"),
    (g.banned_phrases, "This is a GAME-CHANGER for evals"),
])
def test_shared_checks_catch(check, text):
    assert check("field", text)


def test_shared_checks_pass_clean_text():
    text = "Same weights scored 63.0% and 71.6%. C# and F# are fine."
    for check in (g.no_emoji, g.no_hashtags, g.no_urls, g.no_dashes, g.banned_phrases):
        assert check("field", text) == []


def test_word_limit_and_clean():
    assert g.too_many_words("step", "one two three", 2)
    assert g.clean("  a   b \t c  ") == "a b c"


def test_brand_tokens_and_badge():
    t = tokens()
    assert t["colors"]["canvas"] == "#080A10" and t["colors"]["accent"]["primary"] == "#5364FF"
    assert t["layout"]["instagram"]["width_px"] == 1080 and t["layout"]["linkedin"]["height_px"] == 1200
    assert badge("agents", 1) == "AGENTS // 01" and badge("Claude API", 14) == "CLAUDE API // 14"
