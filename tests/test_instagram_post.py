import base64
import io

from PIL import Image

from content_agent.image_gen import ImageGenError, MockImages, OpenAIImages, from_settings
from content_agent.config import Settings
from content_agent.platforms.instagram import assemble, image_prompt, validate
from instagram_sample import POST


def test_sample_is_valid_and_caption_is_fixed():
    assert validate(POST) == []
    cap = assemble(POST, "Claude docs")
    parts = cap.split("\n\n")
    assert parts[0] == POST.headline and parts[1] == POST.what_it_is
    assert parts[2].splitlines()[0] == "How to try it:" and parts[2].splitlines()[1].startswith("1. Add the")
    assert parts[3] == "Source: Claude docs" and "#" not in cap and "http" not in cap
    assert assemble(POST, "Claude docs") == cap


def test_prompt_is_style_prefix_subject_and_negatives():
    prompt = image_prompt(POST)
    assert prompt.startswith("Minimalist high-contrast 3D editorial render on a deep obsidian #080C0B")
    assert "Subject: A single glass hourglass" in prompt
    assert prompt.rstrip().endswith("stock photo look.") and "Avoid: text, typography" in prompt


def test_checks():
    bad = POST.model_copy(update={
        "headline": "h" * 61, "what_it_is": "One. Two. Three.", "how_to_implement": ["only one step"],
        "image_subject": "A neon sign that says AGENTS",
    })
    problems = " ".join(validate(bad))
    for word in ("headline is 61", "3 sentences", "has 1 steps", "text in the picture"):
        assert word in problems
    long_step = POST.model_copy(update={"how_to_implement": POST.how_to_implement[:2] + [" ".join(["w"] * 16)]})
    assert any("16 words" in p for p in validate(long_step))


def test_mock_image_is_a_png_with_no_key():
    gen = from_settings(Settings())
    assert isinstance(gen, MockImages)
    im = Image.open(io.BytesIO(gen.generate("anything")))
    assert im.format == "PNG" and im.size == (1024, 1536)


class FakeHTTP:
    def __init__(self, status, payload):
        self.status, self.payload, self.sent = status, payload, None

    def post(self, url, **kw):
        self.sent = (url, kw)
        return type("R", (), {"status_code": self.status, "json": lambda s: self.payload, "text": str(self.payload)})()


def test_openai_request_shape_and_errors():
    png = base64.b64encode(b"\x89PNG fake").decode()
    http = FakeHTTP(200, {"data": [{"b64_json": png}]})
    gen = OpenAIImages("sk-test", session=http)
    assert gen.generate("p") == b"\x89PNG fake"
    url, kw = http.sent
    assert url == "https://api.openai.com/v1/images/generations"
    assert kw["json"] == {"model": "gpt-image-2.6-flare", "prompt": "p", "size": "1024x1536", "quality": "medium",
                          "output_format": "png", "n": 1}
    assert kw["headers"]["Authorization"] == "Bearer sk-test"
    import pytest
    with pytest.raises(ImageGenError):
        OpenAIImages("sk-test", session=FakeHTTP(400, {"error": "bad"})).generate("p")
    with pytest.raises(ImageGenError):
        OpenAIImages("")


def test_object_style_prompt_and_unknown_style():
    import pytest
    prompt = image_prompt(POST, "object")
    assert prompt.startswith("Premium 3D product shot of one instantly recognizable real-world object")
    assert "#00BFA5" in prompt and "zero logos" in prompt and "Subject: A single glass hourglass" in prompt
    assert image_prompt(POST) == image_prompt(POST, "abstract") != prompt
    with pytest.raises(ValueError):
        image_prompt(POST, "cartoon")


def test_style_test_script_is_capped_at_six_and_all_posts_pass():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("ist", pathlib.Path(__file__).parents[1] / "scripts" / "image_style_test.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.MAX_IMAGES == 6 and len(mod.STORIES) * 2 == 6
    for _, _, post, subjects in mod.STORIES:
        for style in ("abstract", "object"):
            assert validate(post.model_copy(update={"image_subject": subjects[style]})) == []
