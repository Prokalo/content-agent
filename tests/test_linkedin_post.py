from linkedin_sample import POST

from content_agent.platforms.linkedin import Edge, LinkedInPost, Node, assemble, diagram_svg, validate


def test_sample_is_valid_and_assembles_in_a_fixed_order():
    assert validate(POST) == []
    text = assemble(POST, "https://platform.claude.com/docs/en/build-with-claude/resumption")
    parts = text.split("\n\n")
    assert parts[0] == POST.thesis and parts[1] == POST.mechanism
    assert parts[2].startswith("How it fits together:\n→ Complete blocks: Only whole blocks")
    assert parts[3] == POST.result_or_tradeoff
    assert parts[4] == "Source: https://platform.claude.com/docs/en/build-with-claude/resumption"
    assert "#" not in text and assemble(POST) == assemble(POST)


def test_edge_uses_from_in_the_schema():
    schema = LinkedInPost.model_json_schema()
    assert "from" in schema["$defs"]["Edge"]["properties"]
    assert Edge.model_validate({"from": "a", "to": "b"}).from_ == "a"


def test_checks_catch_limits_counts_and_style():
    bad = POST.model_copy(update={
        "thesis": "t" * 141, "mechanism": "Only one sentence here.",
        "components": POST.components[:2],
        "nodes": POST.nodes[:3], "result_or_tradeoff": "A game-changer #AI \U0001F680",
    })
    problems = " ".join(validate(bad))
    for word in ("thesis is 141", "2 or 3", "components has 2", "nodes has 3", "banned phrase", "hashtag", "emoji"):
        assert word in problems


def test_long_node_label_and_long_function_rejected():
    nodes = list(POST.nodes)
    nodes[0] = Node(id="req", label="A request that is far too long", type="input")
    comps = list(POST.components)
    comps[0] = comps[0].model_copy(update={"function": " ".join(["word"] * 19)})
    problems = " ".join(validate(POST.model_copy(update={"nodes": nodes, "components": comps})))
    assert "node req label" in problems and "19 words" in problems


def test_unknown_edge_target_is_a_diagram_problem():
    edges = list(POST.edges) + [Edge(**{"from": "req", "to": "nowhere"})]
    assert any("diagram does not fit" in p for p in validate(POST.model_copy(update={"edges": edges})))


def test_svg_renders():
    assert diagram_svg(POST).startswith("<svg")


def test_whitespace_only_fields_are_rejected():
    comps = list(POST.components)
    comps[1] = comps[1].model_copy(update={"function": " \n "})
    bad = POST.model_copy(update={"thesis": "  ", "category": "\t", "components": comps})
    problems = " ".join(validate(bad))
    assert "thesis is empty" in problems and "category is empty" in problems
    assert "component 2 function is empty" in problems
