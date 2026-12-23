from types import SimpleNamespace

import pytest

from content_agent.sources import Story
from content_agent.platforms.x import XPost, validate as x_validate
from content_agent.writer import DraftError, Pick, Writer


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


def test_pick_then_generate_retries_with_the_problems():
    good = XPost(hook="Same model, better harness.", core_point="Identical weights went from 63.0% to 71.6% "
                 "when only the harness changed.", closer="Tune the loop first.")
    bad = good.model_copy(update={"hook": "Game-changer: " + good.hook})
    client, msgs = fake_client([
        ("end_turn", Pick(story_index=0, reason="fits")),
        ("end_turn", bad),
        ("end_turn", good),
    ])
    w = Writer(client=client)
    story, reason = w.pick([STORY])
    assert story is STORY and reason == "fits"
    assert w.generate(XPost, [x_validate], "story", "Write an X post.") == good
    retry = msgs.calls[2]["messages"]
    assert retry[-1]["role"] == "user" and "banned phrase" in retry[-1]["content"]
    assert "## Task\nWrite an X post." in msgs.calls[1]["system"]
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
