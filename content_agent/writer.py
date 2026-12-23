"""Pick the day's story and draft one post per platform with Claude.

Three calls per day:
1. pick: choose the best story from today's candidates.
2. write: draft LinkedIn, X and Instagram versions from the full article text.
3. diagram: fill one of the fixed diagram templates for the picture, or say none.

All use structured outputs so the result is validated JSON.
"""

from __future__ import annotations

import logging
from pathlib import Path

import anthropic
import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, ValidationError

from .diagrams import Diagram, LayoutError, draw, validate_diagram
from .sources import Story

log = logging.getLogger(__name__)

VOICE_PATH = Path(__file__).with_name("voice.md")
X_LIMIT = 280
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class Pick(BaseModel):
    story_index: int = Field(description="Index number of the chosen story")
    reason: str = Field(description="One sentence on why this story fits the audience today")


class DailyDraft(BaseModel):
    angle: str = Field(description="The one takeaway all three posts share, in one sentence")
    linkedin: str = Field(description="LinkedIn post, 120 to 220 words, ending with the source URL on its own line")
    x_posts: list[str] = Field(description="One X post, or a thread of 2 to 4 posts; each at most 270 characters; no URLs")
    instagram_caption: str = Field(description="Instagram caption, 60 to 120 words, 3 hashtags at the end, no URLs")
    image_kicker: str = Field(description="Topic label for the picture card, 1 to 3 words, at most 24 characters, e.g. Agent harnesses")
    image_number: str = Field(description="The one figure the card is built around, at most 12 characters, e.g. +8.6 pts or 11 → 2 min; "
                                          "copied from the story; empty string if the story has no clear number")
    image_headline: str = Field(description="Headline for the picture card: at most 50 characters, one point, plain words")
    image_subline: str = Field(description="Proof line for the picture card: at most 110 characters, a concrete fact from the story")


class DraftError(RuntimeError):
    pass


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


def validate_draft(d: DailyDraft) -> list[str]:
    problems = []
    if not 1 <= len(d.x_posts) <= 4:
        problems.append("x_posts must hold 1 to 4 posts")
    for i, p in enumerate(d.x_posts, 1):
        if len(p) > X_LIMIT:
            problems.append(f"X post {i} is {len(p)} characters; the limit is {X_LIMIT}")
        if "http://" in p or "https://" in p:
            problems.append(f"X post {i} contains a URL; remove it (links cost more on the X API)")
    for name in ("image_headline", "image_subline"):
        if not getattr(d, name).strip():
            problems.append(f"{name} is empty")
    if d.image_number and not d.image_number.strip():
        problems.append("image_number is only whitespace; use an empty string when there is no number")
    if len(d.image_kicker) > 24:
        problems.append("image_kicker is longer than 24 characters")
    if len(d.image_number) > 12:
        problems.append("image_number is longer than 12 characters")
    if len(d.image_headline) > 50:
        problems.append("image_headline is longer than 50 characters")
    if len(d.image_subline) > 110:
        problems.append("image_subline is longer than 110 characters")
    if "https://" in d.instagram_caption or "http://" in d.instagram_caption:
        problems.append("instagram_caption contains a URL; Instagram captions cannot link")
    for name, text in (("linkedin", d.linkedin), ("instagram_caption", d.instagram_caption), *(("x", p) for p in d.x_posts)):
        if "\u2014" in text or "\u2013" in text:
            problems.append(f"{name} contains a dash character; rewrite without em or en dashes")
    return problems


class Writer:
    def __init__(self, model: str = "claude-opus-5-6", client: anthropic.Anthropic | None = None):
        self.model = model
        self.client = client or anthropic.Anthropic()

    def _parse(self, system: str, messages: list[dict], schema: type[BaseModel], effort: str):
        # Fallbacks: if a safety classifier declines, the API retries on a fallback model.
        for _ in range(2):
            try:
                resp = self.client.beta.messages.parse(
                    model=self.model,
                    max_tokens=16000,
                    system=system,
                    messages=messages,
                    output_format=schema,
                    output_config={"effort": effort},
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                )
            except ValidationError as exc:  # cut-off or malformed JSON
                log.warning("structured output did not validate: %s", exc)
                continue
            if resp.stop_reason != "schema_enforcement_failed":
                break
            log.warning("schema enforcement failed; resending once")
        else:
            raise DraftError("structured output failed twice")
        if resp.stop_reason == "refusal":
            raise DraftError("Claude declined this story")
        if resp.stop_reason != "end_turn" or resp.parsed_output is None:
            raise DraftError(f"no usable output (stop_reason={resp.stop_reason})")
        return resp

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

    def write(self, story: Story, article_text: str) -> DailyDraft:
        system = load_voice() + (
            "\n\n## Task\nWrite today's three posts about the story below. All facts must come from the "
            "story text. LinkedIn ends with the source URL on its own line. X and Instagram contain no URLs; "
            "name the source in words instead."
        )
        body = (
            f"Title: {story.title}\nSource: {story.source}\nURL: {story.url}\n\n"
            f"Feed summary: {story.summary}\n\nArticle text:\n{article_text or '(article text unavailable; use only the summary)'}"
        )
        messages: list[dict] = [{"role": "user", "content": body}]
        for attempt in range(3):
            resp = self._parse(system, messages, DailyDraft, effort="medium")
            draft: DailyDraft = resp.parsed_output
            problems = validate_draft(draft)
            if not problems:
                return draft
            log.info("draft attempt %d had problems: %s", attempt + 1, problems)
            # Append-only history: keep the assistant turn as returned, then ask for fixes.
            messages.append({"role": "assistant", "content": resp.content})
            messages.append({"role": "user", "content": "Fix these problems and return the full draft again:\n- "
                             + "\n- ".join(problems)})
        raise DraftError("draft still had problems after 3 attempts: " + "; ".join(problems))

    def diagram(self, story: Story, article_text: str, draft: DailyDraft) -> Diagram:
        """Fill a diagram template for today's picture. kind="none" means use the number card."""
        system = load_voice() + (
            "\n\n## Task\nPlan the picture for today's posts as a diagram that explains the story at a glance. "
            "Pick one template: architecture (how a system is built: an input, a core component, and the parts "
            "around it), workflow (3 to 6 steps in order, with checks that branch off), or comparison (two columns "
            "side by side). Pick none if the story has no clear system, flow or comparison; a plain number card is "
            "used then. Every label must come from the story text, in plain words a recruiter could follow. "
            "Keep each label within its stated length. No em or en dashes. The posts already written are below "
            "so the picture matches their takeaway."
        )
        body = (
            f"Title: {story.title}\nSource: {story.source}\n\nTakeaway: {draft.angle}\n\n"
            f"LinkedIn post:\n{draft.linkedin}\n\nArticle text:\n{article_text or story.summary}"
        )
        messages: list[dict] = [{"role": "user", "content": body}]
        problems: list[str] = []
        for attempt in range(3):
            resp = self._parse(system, messages, Diagram, effort="medium")
            d: Diagram = resp.parsed_output
            problems = validate_diagram(d)
            if d.kind != "none":
                dashes = [k for k, v in _strings(d.model_dump()) if "\u2014" in v or "\u2013" in v]
                if dashes:
                    problems.append("remove em or en dashes from: " + ", ".join(dashes))
                if not problems:
                    try:
                        draw(d, story.source)
                    except LayoutError as exc:
                        problems.append(f"the drawing does not fit ({exc}); shorten labels or use fewer items")
            if not problems:
                return d
            log.info("diagram attempt %d had problems: %s", attempt + 1, problems)
            messages.append({"role": "assistant", "content": resp.content})
            messages.append({"role": "user", "content": "Fix these problems and return the full diagram again:\n- "
                             + "\n- ".join(problems)})
        raise DraftError("diagram still had problems after 3 attempts: " + "; ".join(problems))


def _strings(value, path: str = ""):
    """Every string in a nested dict or list, with its path."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f"{path}[{i}]")
