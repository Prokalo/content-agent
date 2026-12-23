"""When an approved post goes out."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import Settings


def publish_time(settings: Settings, platform: str, now: datetime | None = None) -> datetime:
    """Return the UTC time to publish an approved post.

    immediate: now.
    slots: today's slot for the platform if it is still ahead; now if today's
    slot has already passed (a late approval should not wait a week); otherwise
    the platform's next scheduled day and time.
    """
    now = now or datetime.now(timezone.utc)
    days = settings.schedule.get(platform, {})
    if settings.publish_mode == "immediate" or not days:
        return now
    tz = ZoneInfo(settings.timezone)
    local_now = now.astimezone(tz)
    for offset in range(8):
        day = local_now.date() + timedelta(days=offset)
        hhmm = days.get(day.weekday())
        if hhmm is None:
            continue
        hh, mm = (int(x) for x in hhmm.split(":"))
        slot = datetime.combine(day, time(hh, mm), tz)
        if slot > local_now:
            return slot.astimezone(timezone.utc)
        if offset == 0:
            return now  # due today, slot already passed
    return now
