"""Instagram focal pictures (layer 1).

OpenAIImages calls the OpenAI Images API (POST /v1/images/generations) with plain
HTTP. It needs OPENAI_API_KEY, which is billed by OpenAI separately from ChatGPT.
Without a key, MockImages draws a stand-in in the brand colors so the rest of the
pipeline and the frame can be checked end to end; the approval page shows it like
any other picture, so you can see when a post is using the stand-in.
"""

from __future__ import annotations

import base64
import io
import math

import requests
from PIL import Image, ImageDraw, ImageFilter

API = "https://api.openai.com/v1/images/generations"


class ImageGenError(RuntimeError):
    pass


class OpenAIImages:
    def __init__(self, api_key: str, model: str = "gpt-image-2.6-flare", quality: str = "medium",
                 size: str = "1024x1536", session: requests.Session | None = None):
        if not api_key:
            raise ImageGenError("OPENAI_API_KEY is not set")
        self.api_key, self.model, self.quality, self.size = api_key, model, quality, size
        self.http = session or requests.Session()

    def generate(self, prompt: str) -> bytes:
        """One PNG for the prompt."""
        r = self.http.post(API, timeout=180, headers={"Authorization": f"Bearer {self.api_key}"},
                           json={"model": self.model, "prompt": prompt, "size": self.size, "quality": self.quality,
                                 "output_format": "png", "n": 1})
        if r.status_code != 200:
            raise ImageGenError(f"OpenAI image request failed ({r.status_code}): {r.text[:300]}")
        try:
            return base64.b64decode(r.json()["data"][0]["b64_json"])
        except (KeyError, IndexError, ValueError) as exc:
            raise ImageGenError("OpenAI image response had no picture") from exc


class MockImages:
    """A stand-in focal picture: glowing teal, emerald and lime rings on the dark canvas, no text."""
    is_mock = True

    def __init__(self, size: tuple[int, int] = (1024, 1536)):
        self.size = size

    def generate(self, prompt: str) -> bytes:
        w, h = self.size
        img = Image.new("RGB", (w, h), (8, 12, 11))
        glow = Image.new("RGB", (w, h), (0, 0, 0))
        d = ImageDraw.Draw(glow)
        cx, cy = w // 2, int(h * 0.42)
        for r, color in ((300, (0, 191, 165)), (220, (54, 245, 162)), (140, (196, 255, 112))):
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=10)
        for k in range(12):
            a = k * math.pi / 6
            d.line([cx + 160 * math.cos(a), cy + 160 * math.sin(a), cx + 300 * math.cos(a), cy + 300 * math.sin(a)],
                   fill=(0, 120, 104), width=3)
        d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], fill=(243, 245, 242))
        img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(18)), 0.9)
        img.paste(glow, (0, 0), glow.convert("L").point(lambda v: 170 if v > 40 else 0))
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()


def from_settings(settings) -> OpenAIImages | MockImages:
    if settings.openai_api_key:
        return OpenAIImages(settings.openai_api_key, settings.openai_image_model, settings.openai_image_quality)
    return MockImages()


def data_uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()
