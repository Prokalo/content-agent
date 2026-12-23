"""Validated generation: Claude fills a strict schema, code checks it, and any
problems go back to Claude word for word, up to 2 retries.

The model only ever returns data. Every word that gets posted is assembled by
code from that data (see content_agent/platforms/), so output is as repeatable
as a language model allows.

On determinism: the model ID is pinned (CLAUDE_MODEL). Claude Opus 5.6 does not
accept sampling settings such as temperature=0 (the API returns an error), so
repeatability comes from the schema, the checks and code-side assembly instead.
"""

from __future__ import annotations

import logging
import re
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from .brand import banned_openers

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_RETRIES = 2

T = TypeVar("T", bound=BaseModel)
Validator = Callable[[T], list[str]]


class GenerationError(RuntimeError):
    """Claude declined, returned nothing usable, or kept failing the checks."""


def structured_call(client, model: str, system: str, messages: list[dict], schema: type[T], effort: str):
    """One structured-output request. Resends once on a malformed or cut-off result.
    Server-side fallbacks retry on another model if a safety classifier declines."""
    for _ in range(2):
        try:
            resp = client.beta.messages.parse(
                model=model,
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
        raise GenerationError("structured output failed twice")
    if resp.stop_reason == "refusal":
        raise GenerationError("Claude declined this story")
    if resp.stop_reason != "end_turn" or resp.parsed_output is None:
        raise GenerationError(f"no usable output (stop_reason={resp.stop_reason})")
    return resp


def generate_validated(client, *, model: str, system: str, user: str, schema: type[T],
                       validators: list[Validator], effort: str = "medium",
                       max_retries: int = MAX_RETRIES) -> T:
    """Ask for `schema`, run every validator, and retry with the exact problems."""
    messages: list[dict] = [{"role": "user", "content": user}]
    problems: list[str] = []
    for attempt in range(max_retries + 1):
        resp = structured_call(client, model, system, messages, schema, effort)
        result = resp.parsed_output
        problems = [p for check in validators for p in check(result)]
        if not problems:
            return result
        log.info("%s attempt %d failed checks: %s", schema.__name__, attempt + 1, problems)
        # Append-only history: keep the assistant turn exactly as returned.
        messages.append({"role": "assistant", "content": resp.content})
        messages.append({"role": "user", "content": "These checks failed. Fix every one and return the full "
                         "object again:\n- " + "\n- ".join(problems)})
    raise GenerationError(f"{schema.__name__} still failed checks after {max_retries} retries: " + "; ".join(problems))


# ------------------------------------------------------------ shared checks
EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF\uFE0F\u200D]")
HASHTAG = re.compile(r"(?:^|\s)#\w")
URL = re.compile(r"https?://|www\.", re.I)
DASHES = ("\u2014", "\u2013")


def too_long(name: str, value: str, limit: int) -> list[str]:
    n = len(value)
    return [f"{name} is {n} characters; the limit is {limit}"] if n > limit else []


def empty(name: str, value: str) -> list[str]:
    return [f"{name} is empty"] if not value.strip() else []


def too_many_words(name: str, value: str, limit: int) -> list[str]:
    n = len(value.split())
    return [f"{name} is {n} words; the limit is {limit}"] if n > limit else []


def banned_phrases(name: str, value: str) -> list[str]:
    low = value.lower()
    hits = [p for p in banned_openers() if p.lower() in low]
    return [f"{name} uses a banned phrase: {', '.join(repr(h) for h in hits)}"] if hits else []


def no_emoji(name: str, value: str) -> list[str]:
    return [f"{name} contains an emoji; remove it"] if EMOJI.search(value) else []


def no_hashtags(name: str, value: str) -> list[str]:
    return [f"{name} contains a hashtag; remove it"] if HASHTAG.search(value) else []


def no_urls(name: str, value: str) -> list[str]:
    return [f"{name} contains a link; name the source in words instead"] if URL.search(value) else []


def no_dashes(name: str, value: str) -> list[str]:
    return [f"{name} contains an em or en dash; rewrite without it"] if any(d in value for d in DASHES) else []


def clean(value: str) -> str:
    """Collapse runs of spaces and trim, so assembly never depends on stray whitespace."""
    return re.sub(r"[ \t]+", " ", value).strip()
