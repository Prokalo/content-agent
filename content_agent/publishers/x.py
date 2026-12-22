"""X: POST /2/tweets with OAuth 1.0a user context.

Docs: https://docs.x.com/x-api/posts/create-post
Pricing is pay per use: about $0.015 per post, $0.20 for a post that contains a
URL (https://docs.x.com/x-api/getting-started/pricing). The writer keeps URLs
out of X posts for that reason. A thread is sent as replies to the first post.
"""

from __future__ import annotations

import requests
from requests_oauthlib import OAuth1

from ..config import Settings
from ..pipeline import x_thread
from . import PublishError, PublishResult, register

ENDPOINT = "https://api.x.com/2/tweets"


def _auth(settings: Settings) -> OAuth1:
    return OAuth1(settings.x_api_key, settings.x_api_secret, settings.x_access_token, settings.x_access_token_secret)


def _create(auth: OAuth1, text: str, reply_to: str | None = None) -> str:
    payload: dict = {"text": text}
    if reply_to:
        payload["reply"] = {"in_reply_to_tweet_id": reply_to}
    r = requests.post(ENDPOINT, json=payload, auth=auth, timeout=30)
    if r.status_code != 201:
        raise PublishError(f"X returned {r.status_code}: {r.text[:300]}")
    return r.json()["data"]["id"]


@register("x")
def publish(settings: Settings, store, post) -> PublishResult:
    parts = x_thread(post)
    if not parts:
        raise PublishError("X post is empty")
    too_long = [i + 1 for i, p in enumerate(parts) if len(p) > 280]
    if too_long:
        raise PublishError(f"X thread part(s) {too_long} exceed 280 characters")
    auth = _auth(settings)
    first = _create(auth, parts[0])
    previous = first
    for part in parts[1:]:
        try:
            previous = _create(auth, part, reply_to=previous)
        except PublishError as exc:
            # The first post is already live; report what happened instead of hiding it.
            raise PublishError(f"first post {first} is live, but the thread stopped: {exc}") from exc
    return PublishResult(remote_id=first, url=f"https://x.com/i/status/{first}")
