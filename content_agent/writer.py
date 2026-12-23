"""Pick the day's story and draft one post per platform with Claude.

One call picks the day's story; then one call per platform fills that platform's
schema (content_agent/platforms), checked and retried by generation.generate_validated.
"""

from __future__ import annotations

import logging
from pathlib import Path

import anthropic
import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from .generation import GenerationError, generate_validated, structured_call
from .sources import Story

log = logging.getLogger(__name__)

VOICE_PATH = Path(__file__).with_name("voice.md")


class Pick(BaseModel):
    story_index: int = Field(description="Index number of the chosen story")
    reason: str = Field(description="One sentence on why this story fits the audience today")


DraftError = GenerationError  # kept for callers that catch DraftError


def load_voice() -> str:
    return VOICE_PATH.read_text(encoding="utf-8")


def fetch_article_text(url: str, max_chars: int = 15000) -> str:
    """Best-effort plain text of the story page; empty string if unavailable."""
    try:
        r = requests.get(url, headers={"User-Agent": "content-agent/0.1"}, timeout=20)
        r.raise_for_status()
    except requests.RequestException as exc:
        log.warning("could not fetch %s: %s", url, exc)
        return ""
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "form", "aside"]):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    return " ".join(root.get_text(" ").split())[:max_chars]


class Writer:
    def __init__(self, model: str = "claude-opus-5-6", client: anthropic.Anthropic | None = None):
        self.model = model
        self.client = client or anthropic.Anthropic()

    def _parse(self, system: str, messages: list[dict], schema: type[BaseModel], effort: str):
        return structured_call(self.client, self.model, system, messages, schema, effort)

    def generate(self, schema, validators, user: str, task: str, effort: str = "medium"):
        """Fill `schema` for a platform module, with the voice guide plus `task` as the system prompt."""
        return generate_validated(self.client, model=self.model, system=load_voice() + "\n\n## Task\n" + task,
                                  user=user, schema=schema, validators=validators, effort=effort)

    def pick(self, stories: list[Story]) -> tuple[Story, str]:
        if not stories:
            raise DraftError("no candidate stories today")
        listing = "\n\n".join(s.as_prompt_block(i) for i, s in enumerate(stories))
        system = load_voice() + (
            "\n\n## Task\nPick the single best story for today's posts. Prefer official lab or project "
            "announcements, concrete numbers, and topics a builder of agents can explain with authority. "
            "Avoid funding gossip, lawsuits and celebrity drama."
        )
        resp = self._parse(system, [{"role": "user", "content": listing}], Pick, effort="low")
        pick: Pick = resp.parsed_output
        if not 0 <= pick.story_index < len(stories):
            raise DraftError(f"picked index {pick.story_index} is out of range")
        return stories[pick.story_index], pick.reason
