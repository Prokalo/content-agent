"""When an approved post goes out."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import Settings


def publish_time(settings: Settings, platform: str, now: datetime | None = None) -> datetime:
    """Return the UTC time to publish: now, or the platform's next slot."""
    now = now or datetime.now(timezone.utc)
    if settings.publish_mode == "immediate":
        return now
    tz = ZoneInfo(settings.timezone)
    hh, mm = (int(x) for x in settings.slots[platform].split(":"))
    local_now = now.astimezone(tz)
    slot = datetime.combine(local_now.date(), time(hh, mm), tz)
    if slot <= local_now:
        slot += timedelta(days=1)
    return slot.astimezone(timezone.utc)
