from content_agent.platforms.x import XPost, assemble, validate

GOOD = XPost(hook="Same weights scored 63.0% and 71.6% on one benchmark.",
             core_point="Only the harness changed: tools, context and retries. INTELLECT-4 acts by writing Python.",
             closer="Test the harness first.")


def test_assembly_is_fixed_and_deterministic():
    text = assemble(GOOD)
    assert text == ("Same weights scored 63.0% and 71.6% on one benchmark.\n\n"
                    "Only the harness changed: tools, context and retries. INTELLECT-4 acts by writing Python.\n\n"
                    "Test the harness first.")
    assert assemble(GOOD) == text
    assert validate(GOOD) == []


def test_whitespace_is_normalised():
    messy = GOOD.model_copy(update={"hook": "  Same   weights  "})
    assert assemble(messy).startswith("Same weights\n\n")


def test_part_limits_and_total_limit():
    long = GOOD.model_copy(update={"hook": "h" * 86, "core_point": "c" * 151, "closer": "z" * 41})
    problems = " ".join(validate(long))
    assert "hook is 86" in problems and "core_point is 151" in problems and "closer is 41" in problems
    # parts within their own limits can still not exceed the post limit: 85 + 150 + 40 + 4 = 279
    edge = XPost(hook="h" * 85, core_point="c" * 150, closer="z" * 40)
    assert len(assemble(edge)) == 279 and validate(edge) == []


def test_rejects_hashtags_emoji_links_dashes_and_cliches():
    bad = XPost(hook="Let's dive in \U0001F680", core_point="See https://example.com #AI", closer="fast \u2014 cheap")
    problems = " ".join(validate(bad))
    for word in ("banned phrase", "emoji", "link", "hashtag", "dash"):
        assert word in problems


def test_empty_parts_rejected():
    assert any("is empty" in p for p in validate(GOOD.model_copy(update={"closer": "  "})))
