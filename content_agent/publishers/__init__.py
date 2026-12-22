"""Publishers send an approved post to its platform.

Every publisher honors DRY_RUN: while it is true, nothing leaves the machine
and the post is marked published with a "dry-run" id so the flow can be tested.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from ..config import Settings
from ..db import Store, utcnow

log = logging.getLogger(__name__)


@dataclass
class PublishResult:
    remote_id: str
    url: str = ""


class PublishError(RuntimeError):
    pass


PublishFn = Callable[[Settings, "Store", object], PublishResult]
REGISTRY: dict[str, PublishFn] = {}


def register(platform: str):
    def deco(fn: PublishFn) -> PublishFn:
        REGISTRY[platform] = fn
        return fn
    return deco


def publish_post(settings: Settings, store: Store, post_id: int) -> str:
    """Publish one approved post. Returns the final status."""
    if not store.claim_for_publishing(post_id):
        return store.get_post(post_id)["status"]  # already handled, or not approved
    post = store.get_post(post_id)
    platform = post["platform"]
    try:
        if settings.dry_run:
            log.info("[DRY RUN] would publish %s post %s:\n%s", platform, post_id, post["body"])
            result = PublishResult(remote_id="dry-run")
        else:
            missing = settings.missing_for(platform)
            if missing:
                raise PublishError("missing settings: " + ", ".join(missing))
            fn = REGISTRY.get(platform)
            if fn is None:
                raise PublishError(f"no publisher for {platform}")
            result = fn(settings, store, post)
    except Exception as exc:
        log.exception("publishing %s post %s failed", platform, post_id)
        store.set_status(post_id, "failed", error=str(exc)[:500])
        return "failed"
    store.set_status(post_id, "published", published_at=utcnow(), remote_id=result.url or result.remote_id,
                     error=None)
    return "published"


def load_all() -> None:
    """Import publisher modules so they register themselves."""
    from . import instagram, linkedin, x  # noqa: F401
