"""X: POST /2/tweets with OAuth 1.0a user context.

Docs: https://docs.x.com/x-api/posts/create-post
Pricing is pay per use: about $0.015 per post, $0.20 for a post that contains a
URL (https://docs.x.com/x-api/getting-started/pricing). The writer keeps URLs
out of X posts for that reason. A thread is sent as replies to the first post.
If the picture is ticked on the approval page, it is attached to the first post
only. A JPEG goes up in one POST /2/media/upload; an animated GIF uses the chunked
flow (initialize, append, finalize, then status until processed), as
https://docs.x.com/x-api/media/quickstart/media-upload-chunked describes.
"""

from __future__ import annotations

import base64
import time
from pathlib import Path

import requests
from requests_oauthlib import OAuth1

from ..config import Settings
from ..pipeline import wants_image, x_thread
from . import PublishError, PublishResult, register

ENDPOINT = "https://api.x.com/2/tweets"


def _auth(settings: Settings) -> OAuth1:
    return OAuth1(settings.x_api_key, settings.x_api_secret, settings.x_access_token, settings.x_access_token_secret)


MEDIA_ENDPOINT = "https://api.x.com/2/media/upload"


def upload_image(auth: OAuth1, path: Path) -> str:
    """One-shot image upload (JPEG under 5 MB). Returns the media id."""
    r = requests.post(MEDIA_ENDPOINT, auth=auth, timeout=60,
                      json={"media": base64.b64encode(path.read_bytes()).decode(), "media_category": "tweet_image"})
    if r.status_code not in (200, 201):
        raise PublishError(f"X media upload failed ({r.status_code}): {r.text[:300]}")
    return r.json()["data"]["id"]


CHUNK = 4 * 1024 * 1024


def upload_gif(auth: OAuth1, path: Path) -> str:
    """Chunked upload for an animated GIF (media_category tweet_gif). Returns the media id."""
    data = path.read_bytes()
    r = requests.post(f"{MEDIA_ENDPOINT}/initialize", auth=auth, timeout=30,
                      json={"media_type": "image/gif", "total_bytes": len(data), "media_category": "tweet_gif"})
    if r.status_code not in (200, 201, 202):
        raise PublishError(f"X GIF upload start failed ({r.status_code}): {r.text[:300]}")
    media_id = r.json()["data"]["id"]
    for i in range(0, len(data), CHUNK):
        r = requests.post(f"{MEDIA_ENDPOINT}/{media_id}/append", auth=auth, timeout=60,
                          data={"segment_index": str(i // CHUNK)}, files={"media": data[i:i + CHUNK]})
        if r.status_code not in (200, 201, 202, 204):
            raise PublishError(f"X GIF upload failed at part {i // CHUNK} ({r.status_code}): {r.text[:300]}")
    r = requests.post(f"{MEDIA_ENDPOINT}/{media_id}/finalize", auth=auth, timeout=30)
    if r.status_code not in (200, 201, 202):
        raise PublishError(f"X GIF upload finish failed ({r.status_code}): {r.text[:300]}")
    info = r.json()["data"].get("processing_info")
    for _ in range(20):
        if not info or info.get("state") == "succeeded":
            return media_id
        if info.get("state") == "failed":
            raise PublishError(f"X could not process the GIF: {info}")
        time.sleep(min(int(info.get("check_after_secs", 2)), 10))
        r = requests.get(MEDIA_ENDPOINT, auth=auth, timeout=30, params={"command": "STATUS", "media_id": media_id})
        if r.status_code != 200:
            raise PublishError(f"X GIF status check failed ({r.status_code}): {r.text[:300]}")
        info = r.json()["data"].get("processing_info")
    raise PublishError("X was still processing the GIF after 20 checks")


def upload_media(auth: OAuth1, path: Path) -> str:
    return upload_gif(auth, path) if path.suffix == ".gif" else upload_image(auth, path)


def _create(auth: OAuth1, text: str, reply_to: str | None = None, media_id: str | None = None) -> str:
    payload: dict = {"text": text}
    if reply_to:
        payload["reply"] = {"in_reply_to_tweet_id": reply_to}
    if media_id:
        payload["media"] = {"media_ids": [media_id]}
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
    media_id = upload_media(auth, settings.media_dir / post["image_path"]) if wants_image(post) else None
    first = _create(auth, parts[0], media_id=media_id)
    previous = first
    for part in parts[1:]:
        try:
            previous = _create(auth, part, reply_to=previous)
        except PublishError as exc:
            # The first post is already live; report what happened instead of hiding it.
            raise PublishError(f"first post {first} is live, but the thread stopped: {exc}") from exc
    return PublishResult(remote_id=first, url=f"https://x.com/i/status/{first}")
