"""Brand tokens: the single source of truth for colors, fonts, layout, watermark and
guardrails. Text templates and renderers both read from here, so a brand change is
an edit to content_agent/brand_tokens.json and nothing else."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

TOKENS_PATH = Path(__file__).with_name("brand_tokens.json")
PACKAGE_DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def tokens() -> dict:
    return json.loads(TOKENS_PATH.read_text(encoding="utf-8"))


def badge(category: str, sequence: int) -> str:
    """Render watermark.badge_format, "{{ category | upper }} // {{ sequence | pad_zero(2) }}",
    without a template engine: "agents", 1 -> "AGENTS // 01"."""
    return f"{' '.join(category.split()).upper()} // {int(sequence):02d}"


def asset_path(relative: str) -> Path:
    """Resolve a path from the tokens (like ./assets/prokalo-mark.svg) inside the package."""
    return (PACKAGE_DIR / relative).resolve()


def banned_openers() -> list[str]:
    return list(tokens()["guardrails"]["banned_openers"])


def x_max_chars() -> int:
    return int(tokens()["guardrails"]["x_max_chars"])
