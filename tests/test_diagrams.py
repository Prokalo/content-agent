import re

import pytest
from PIL import Image

from content_agent.diagrams import (BG, GIF_SIZE, Diagram, LayoutError, Step, Workflow, draw, render_diagram,
                                    validate_diagram)
from diagram_specs import ARCHITECTURE, COMPARISON, WORKFLOW

SPECS = {"architecture": ARCHITECTURE, "workflow": WORKFLOW, "comparison": COMPARISON}


def test_samples_are_valid():
    for d in SPECS.values():
        assert validate_diagram(d) == []


@pytest.mark.parametrize("kind", list(SPECS))
def test_each_template_renders_a_still_jpeg(tmp_path, kind):
    out = render_diagram(SPECS[kind], "Lab", tmp_path, issue=5)
    still = Image.open(out["still"])
    assert still.format == "JPEG" and still.size == (1080, 1350)
    assert re.fullmatch(r"[0-9a-f]{32}\.jpg", out["still"].name)
    assert ("animated" in out) == (kind == "workflow")


def test_workflow_gif_fits_linkedin_and_x_limits(tmp_path):
    gif = render_diagram(WORKFLOW, "OpenAI", tmp_path)["animated"]
    im = Image.open(gif)
    assert im.format == "GIF" and im.size == GIF_SIZE
    w, h = im.size
    assert w <= 1280 and h <= 1080                      # X: at most 1280x1080
    assert 2 < im.n_frames <= 250                       # LinkedIn: at most 250 frames
    assert gif.stat().st_size < 15 * 1024 * 1024        # X: at most 15 MB
    assert re.fullmatch(r"[0-9a-f]{32}\.gif", gif.name)


def test_animation_can_be_turned_off(tmp_path):
    assert "animated" not in render_diagram(WORKFLOW, "OpenAI", tmp_path, animated=False)


def test_drawing_stays_inside_the_frame():
    for d in SPECS.values():
        img = draw(d, "A source").still()

        def empty(box):  # background only, allowing a level or two of resampling noise
            return all(abs(lo - c) <= 2 and abs(hi - c) <= 2
                       for (lo, hi), c in zip(img.crop(box).getextrema(), BG))
        assert empty((0, 0, 1080, 18)) and empty((1062, 0, 1080, 1350)) and empty((0, 1332, 1080, 1350))


def test_too_many_steps_or_long_labels_raise_layout_error():
    steps = [Step(title=f"Step {i}") for i in range(9)]
    crowded = WORKFLOW.model_copy(update={"workflow": Workflow(steps=steps, loop=False)})
    with pytest.raises(LayoutError):
        draw(crowded, "x")
    wordy = WORKFLOW.model_copy(update={"workflow": Workflow(loop=False, steps=[
        Step(title="A very long step title that cannot fit in its box at all"), Step(title="b"), Step(title="c")])})
    with pytest.raises(LayoutError):
        draw(wordy, "x")


def test_validate_reports_lengths_counts_and_missing_sections():
    assert validate_diagram(Diagram(kind="none")) == []
    missing = Diagram(kind="workflow", kicker="k", title="t", subtitle="s")
    assert any("section is missing" in p for p in validate_diagram(missing))
    long = WORKFLOW.model_copy(update={"title": "t" * 60, "stat_number": "1234567890123"})
    problems = " ".join(validate_diagram(long))
    assert "title is 60 characters" in problems and "stat_number" in problems
    two = WORKFLOW.model_copy(update={"workflow": Workflow(loop=False, steps=[Step(title="a"), Step(title="b")])})
    assert any("3 to 6 steps" in p for p in validate_diagram(two))


def test_nothing_to_draw_for_none():
    with pytest.raises(LayoutError):
        draw(Diagram(kind="none"), "x")
