import xml.etree.ElementTree as ET

import pytest

from content_agent.graph_svg import HEIGHT, WIDTH, GEdge, GNode, LayoutError, layout, render_svg

NODES = [GNode("a", "Request", "input"), GNode("b", "Pause", "process"), GNode("c", "Token", "highlight"),
         GNode("d", "Resume", "process"), GNode("e", "Done", "output")]
EDGES = [GEdge("a", "b"), GEdge("b", "c"), GEdge("c", "d"), GEdge("d", "e"), GEdge("d", "b", "again")]


def test_layers_follow_the_flow_and_loops_are_back_edges():
    L = layout(NODES, EDGES)
    assert [L["layer"][n.id] for n in NODES] == [0, 1, 2, 3, 4]
    assert L["back"] == {4}
    for x, y, w, h in L["pos"].values():
        assert 0 <= x and x + w <= WIDTH and 0 <= y and y + h <= HEIGHT


def test_svg_is_valid_xml_with_brand_colors_and_escaped_labels():
    svg = render_svg([GNode("a", "Tools & <state>", "input")] + NODES[1:], EDGES)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and root.get("viewBox") == f"0 0 {WIDTH} {HEIGHT}"
    assert "Tools &amp; &lt;state&gt;" in svg
    assert "#5364FF" in svg and "#718CFF" in svg and "IBM Plex Mono" in svg
    assert 'stroke-dasharray="8 6"' in svg  # the loop is dashed
    assert svg.count("<rect") >= len(NODES)


def test_same_input_same_svg():
    assert render_svg(NODES, EDGES) == render_svg(NODES, EDGES)


def test_branches_sit_side_by_side_and_skips_use_a_lane():
    nodes = [GNode("in", "Input", "input"), GNode("x", "Retrieve", "process"), GNode("y", "Tool call", "process"),
             GNode("m", "Merge", "highlight"), GNode("out", "Answer", "output")]
    edges = [GEdge("in", "x"), GEdge("in", "y"), GEdge("x", "m"), GEdge("y", "m"), GEdge("m", "out"),
             GEdge("in", "out", "shortcut")]
    L = layout(nodes, edges)
    assert L["layer"]["x"] == L["layer"]["y"] == 1 and L["pos"]["x"][1] == L["pos"]["y"][1]
    assert L["skip"] == [GEdge("in", "out", "shortcut")]
    ET.fromstring(render_svg(nodes, edges))


def test_errors_for_bad_graphs():
    with pytest.raises(LayoutError):
        layout(NODES, [GEdge("a", "zzz")])
    with pytest.raises(LayoutError):
        layout(NODES, [GEdge("a", "a")])
    wide = [GNode(f"n{i}", "a long label here!!", "process") for i in range(6)]
    with pytest.raises(LayoutError, match="side by side"):
        layout([GNode("s", "Start", "input")] + wide, [GEdge("s", f"n{i}") for i in range(6)])
