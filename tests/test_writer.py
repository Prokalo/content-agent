from types import SimpleNamespace

import pytest

from content_agent.sources import Story
from content_agent.writer import DailyDraft, DraftError, Pick, Writer, validate_draft


def good_draft(**over):
    base = dict(
        angle="The harness matters as much as the model.",
        linkedin="Same weights, different harness.\n\nhttps://example.com/a",
        x_posts=["Same model weights scored 63.0% and 71.6% on one benchmark. The difference was the harness."],
        instagram_caption="The harness matters. #AIAgents #LLM #AIEngineering",
        image_kicker="Agent harnesses", image_number="+8.6 pts",
        image_headline="Same model. Better harness.",
        image_subline="63.0% to 71.6% on Terminal-Bench with identical weights",
    )
    base.update(over)
    return DailyDraft(**base)


def test_validate_catches_long_x_and_urls_and_dashes():
    d = good_draft(x_posts=["x" * 300, "see https://a.b"], instagram_caption="a \u2014 b")
    problems = validate_draft(d)
    assert any("300 characters" in p for p in problems)
    assert any("contains a URL" in p for p in problems)
    assert any("dash" in p for p in problems)
    assert validate_draft(good_draft()) == []


def test_validate_checks_card_text_lengths():
    d = good_draft(image_kicker="k" * 30, image_number="1" * 20, image_headline="h" * 60)
    problems = " ".join(validate_draft(d))
    assert "image_kicker" in problems and "image_number" in problems and "image_headline" in problems
    assert validate_draft(good_draft(image_number="")) == []
    assert any("whitespace" in p for p in validate_draft(good_draft(image_number=" ")))
    assert any("image_headline is empty" in p for p in validate_draft(good_draft(image_headline="  ")))


class FakeMessages:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        out = self.outputs.pop(0)
        return SimpleNamespace(stop_reason=out[0], parsed_output=out[1], content=[{"type": "text", "text": "{}"}])


def fake_client(outputs):
    msgs = FakeMessages(outputs)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


STORY = Story("T", "https://example.com/a", "Lab", "summary", None, 1.0)


def test_pick_and_retry_on_bad_draft():
    client, msgs = fake_client([
        ("end_turn", Pick(story_index=0, reason="fits")),
        ("end_turn", good_draft(x_posts=["y" * 400])),
        ("end_turn", good_draft()),
    ])
    w = Writer(client=client)
    story, reason = w.pick([STORY])
    assert story is STORY and reason == "fits"
    draft = w.write(STORY, "article")
    assert draft.x_posts[0].startswith("Same model")
    retry_messages = msgs.calls[2]["messages"]
    assert retry_messages[-1]["role"] == "user" and "Fix these problems" in retry_messages[-1]["content"]
    assert msgs.calls[1]["fallbacks"] == "default"


def test_refusal_raises():
    client, _ = fake_client([("refusal", None)])
    with pytest.raises(DraftError):
        Writer(client=client).pick([STORY])


def test_pick_out_of_range():
    client, _ = fake_client([("end_turn", Pick(story_index=5, reason="x"))])
    with pytest.raises(DraftError):
        Writer(client=client).pick([STORY])


def test_schema_enforcement_failure_is_resent():
    client, msgs = fake_client([
        ("schema_enforcement_failed", None),
        ("end_turn", Pick(story_index=0, reason="ok")),
    ])
    story, _ = Writer(client=client).pick([STORY])
    assert story is STORY and len(msgs.calls) == 2


def test_diagram_retries_on_dashes_and_bad_layout():
    from content_agent.diagrams import Step, Workflow
    from diagram_specs import WORKFLOW
    dashed = WORKFLOW.model_copy(update={"subtitle": "Fast \u2014 and safe"})
    from content_agent.diagrams import Branch
    check = Step(title="Check", branch=Branch(answer="no", title="Stop", tone="stop"))
    crowded = WORKFLOW.model_copy(update={"workflow": Workflow(loop=False, steps=[check] * 6)})
    client, msgs = fake_client([("end_turn", dashed), ("end_turn", crowded), ("end_turn", WORKFLOW)])
    d = Writer(client=client).diagram(STORY, "article", good_draft())
    assert d.kind == "workflow"
    history = msgs.calls[2]["messages"]  # the same list grows on each retry
    assert "dashes" in history[2]["content"] and "does not fit" in history[4]["content"]


def test_diagram_none_is_accepted():
    from content_agent.diagrams import Diagram
    client, _ = fake_client([("end_turn", Diagram(kind="none"))])
    assert Writer(client=client).diagram(STORY, "article", good_draft()).kind == "none"
