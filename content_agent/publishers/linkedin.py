"""LinkedIn: Posts API with the Share on LinkedIn product (w_member_social).

Docs: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
Commentary uses LinkedIn's "little text format", where reserved characters
must be escaped or the post can be cut off.
"""

from __future__ import annotations

import re
from pathlib import Path

import requests

from ..config import Settings
from ..pipeline import alt_text, wants_image
from . import PublishError, PublishResult, register

API = "https://api.linkedin.com"
RESERVED = set("|{}@[]()<>#\\*_~")
HASHTAG = re.compile(r"(?<![\w#])#([A-Za-z][A-Za-z0-9]*)")


def _escape(text: str) -> str:
    return "".join("\\" + ch if ch in RESERVED else ch for ch in text)


def to_little_text(text: str) -> str:
    """Escape reserved characters but keep #hashtags as real hashtags."""
    out, last = [], 0
    for m in HASHTAG.finditer(text):
        out.append(_escape(text[last:m.start()]))
        out.append("#" + m.group(1))
        last = m.end()
    out.append(_escape(text[last:]))
    return "".join(out)


def _headers(settings: Settings) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.linkedin_access_token}",
        "Linkedin-Version": settings.linkedin_version,
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


def whoami(access_token: str) -> str:
    """Return the author URN for the token's member (OpenID Connect userinfo)."""
    r = requests.get(f"{API}/v2/userinfo", headers={"Authorization": f"Bearer {access_token}"}, timeout=20)
    if r.status_code != 200:
        raise PublishError(f"userinfo failed ({r.status_code}): {r.text[:200]}")
    return f"urn:li:person:{r.json()['sub']}"


def upload_image(settings: Settings, path: Path) -> str:
    """Images API: initializeUpload, then PUT the bytes. Returns the image URN."""
    init = requests.post(f"{API}/rest/images?action=initializeUpload", headers=_headers(settings),
                         json={"initializeUploadRequest": {"owner": settings.linkedin_author_urn}}, timeout=30)
    if init.status_code != 200:
        raise PublishError(f"LinkedIn image upload start failed ({init.status_code}): {init.text[:300]}")
    value = init.json()["value"]
    put = requests.put(value["uploadUrl"], data=path.read_bytes(), timeout=60,
                       headers={"Authorization": f"Bearer {settings.linkedin_access_token}"})
    if put.status_code not in (200, 201):
        raise PublishError(f"LinkedIn image upload failed ({put.status_code}): {put.text[:300]}")
    return value["image"]


@register("linkedin")
def publish(settings: Settings, store, post) -> PublishResult:
    body = {
        "author": settings.linkedin_author_urn,
        "commentary": to_little_text(post["body"]),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if wants_image(post):
        image_urn = upload_image(settings, settings.media_dir / post["image_path"])
        body["content"] = {"media": {"id": image_urn, "altText": alt_text(post)}}
    r = requests.post(f"{API}/rest/posts", headers=_headers(settings), json=body, timeout=30)
    if r.status_code != 201:
        raise PublishError(f"LinkedIn returned {r.status_code}: {r.text[:300]}")
    urn = r.headers.get("x-restli-id", "")
    return PublishResult(remote_id=urn, url=f"https://www.linkedin.com/feed/update/{urn}/" if urn else "")
