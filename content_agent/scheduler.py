"""Background jobs: morning drafts, publishing approved posts, token refresh."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings
from .db import Store
from .pipeline import run_daily
from .publishers import publish_post
from .schedule import due_platforms

log = logging.getLogger(__name__)


def publish_due(settings: Settings, store: Store) -> int:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    count = 0
    for post in store.due_posts(now):
        publish_post(settings, store, post["id"])
        count += 1
    return count


def _safe_daily(settings: Settings, store: Store) -> None:
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    platforms = due_platforms(settings.schedule, today)
    if not platforms:
        log.info("no platforms scheduled for %s; skipping drafts", today)
        return
    try:
        batch = run_daily(settings, store, platforms=platforms)
        log.info("morning drafts ready for %s: batch %s", ", ".join(platforms), batch)
    except Exception:
        log.exception("morning draft run failed")


def _safe_refresh(settings: Settings, store: Store) -> None:
    if not (settings.instagram_access_token or store.get_kv("instagram_access_token")):
        return
    from .publishers.instagram import refresh_token
    try:
        log.info("instagram token refreshed; expires in %s s", refresh_token(settings, store))
    except Exception:
        log.exception("instagram token refresh failed")


def build_scheduler(settings: Settings, store: Store) -> BackgroundScheduler:
    hh, mm = (int(x) for x in settings.draft_time.split(":"))
    sched = BackgroundScheduler(timezone=settings.timezone, job_defaults={"coalesce": True, "max_instances": 1})
    # Runs every day; days with nothing scheduled are skipped inside the job.
    sched.add_job(_safe_daily, CronTrigger(hour=hh, minute=mm, timezone=settings.timezone),
                  args=[settings, store], id="morning_drafts", misfire_grace_time=3600)
    sched.add_job(publish_due, "interval", minutes=1, args=[settings, store], id="publish_due")
    sched.add_job(_safe_refresh, CronTrigger(day_of_week="sun", hour=3, timezone=settings.timezone),
                  args=[settings, store], id="instagram_token_refresh")
    return sched


def publish_soon(sched: BackgroundScheduler, settings: Settings, store: Store, post_id: int) -> None:
    """Publish right away (off the web request thread) when the post is already due.

    Posts waiting for a later slot are picked up by the every-minute publish_due job.
    """
    post = store.get_post(post_id)
    if post is None or not post["publish_at"]:
        return
    if post["publish_at"] <= datetime.now(timezone.utc).isoformat(timespec="seconds"):
        sched.add_job(publish_post, args=[settings, store, post_id], id=f"publish_{post_id}",
                      replace_existing=True)
