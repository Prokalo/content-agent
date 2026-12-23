"""Instagram: Instagram API with Instagram Login (professional account required).

Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing/
Flow: create a media container from a public JPEG URL, wait until it is
FINISHED, then publish it. The image is served by this app at
PUBLIC_BASE_URL/media/<random>.jpg.

Long-lived tokens last 60 days. refresh_token() extends one by another 60 days;
the scheduler calls it weekly and keeps the newest token in the database.
"""

from __future__ import annotations

import time

import requests

from ..config import Settings
from . import PublishError, PublishResult, register

GRAPH = "https://graph.instagram.com"
TOKEN_KEY = "instagram_access_token"


def current_token(settings: Settings, store) -> str:
    return (store.get_kv(TOKEN_KEY) if store is not None else None) or settings.instagram_access_token


def _check(r: requests.Response, what: str) -> dict:
    if r.status_code != 200:
        raise PublishError(f"Instagram {what} failed ({r.status_code}): {r.text[:300]}")
    return r.json()


def refresh_token(settings: Settings, store) -> int:
    """Refresh the long-lived token; returns seconds until the new one expires."""
    r = requests.get(f"{GRAPH}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": current_token(settings, store)},
                     timeout=30)
    data = _check(r, "token refresh")
    store.set_kv(TOKEN_KEY, data["access_token"])
    return int(data.get("expires_in", 0))


@register("instagram")
def publish(settings: Settings, store, post, sleep=time.sleep, poll_seconds: int = 300) -> PublishResult:
    if not post["image_path"]:
        raise PublishError("Instagram posts need an image")
    if not post["image_path"].endswith(".jpg"):
        raise PublishError("Instagram publishing takes JPEG images only")
    base = f"{GRAPH}/{settings.instagram_api_version}"
    headers = {"Authorization": f"Bearer {current_token(settings, store)}"}
    image_url = f"{settings.public_base_url}/media/{post['image_path']}"

    container = _check(requests.post(f"{base}/{settings.instagram_user_id}/media", headers=headers,
                                     data={"image_url": image_url, "caption": post["body"]}, timeout=60),
                       "container creation")["id"]

    waited, status = 0, ""
    while waited <= poll_seconds:
        status = _check(requests.get(f"{base}/{container}", headers=headers,
                                     params={"fields": "status_code"}, timeout=30), "status check").get("status_code", "")
        if status == "FINISHED":
            break
        if status in {"ERROR", "EXPIRED"}:
            raise PublishError(f"Instagram container {container} ended with status {status}")
        step = 5 if waited < 30 else 30
        sleep(step)
        waited += step
    else:
        raise PublishError(f"Instagram container {container} not ready after {poll_seconds}s (last status {status})")

    media_id = _check(requests.post(f"{base}/{settings.instagram_user_id}/media_publish", headers=headers,
                                    data={"creation_id": container}, timeout=60), "publish")["id"]
    try:
        link = _check(requests.get(f"{base}/{media_id}", headers=headers, params={"fields": "permalink"}, timeout=30),
                      "permalink").get("permalink", "")
    except PublishError:
        link = ""
    return PublishResult(remote_id=media_id, url=link)
