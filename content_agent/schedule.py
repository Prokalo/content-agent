"""Per-platform posting schedule.

Each platform has its own days and times, written as a comma-separated list of
DAY@HH:MM entries in Central time (or TIMEZONE). DAY can be a single day or a
range, for example:

    SCHEDULE_X=mon-fri@09:00
    SCHEDULE_LINKEDIN=tue-thu@16:00
    SCHEDULE_INSTAGRAM=tue@19:00,thu@09:00

The morning job drafts only the platforms due that day.
"""

from __future__ import annotations

from datetime import date

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

DEFAULT_SCHEDULE = {
    "linkedin": "tue-thu@16:00",
    "x": "mon-fri@09:00",
    "instagram": "tue@19:00,thu@09:00",
}

Schedule = dict[str, dict[int, str]]  # platform -> {weekday (0=Mon): "HH:MM"}


def _days(spec: str) -> list[int]:
    spec = spec.strip().lower()
    if "-" in spec:
        start, end = (DAYS.index(s.strip()) for s in spec.split("-", 1))
        if end < start:
            raise ValueError(f"day range {spec!r} must go forward, like mon-fri")
        return list(range(start, end + 1))
    return [DAYS.index(spec)]


def _time(spec: str) -> str:
    hh, mm = spec.strip().split(":")
    h, m = int(hh), int(mm)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"bad time {spec!r}")
    return f"{h:02d}:{m:02d}"


def parse_platform(spec: str) -> dict[int, str]:
    """Parse 'tue@19:00,thu@09:00' into {1: '19:00', 3: '09:00'}. An empty spec means never."""
    out: dict[int, str] = {}
    for entry in filter(None, (e.strip() for e in spec.split(","))):
        try:
            day_part, time_part = entry.split("@")
            hhmm = _time(time_part)
            for d in _days(day_part):
                out[d] = hhmm
        except ValueError as exc:
            raise ValueError(f"bad schedule entry {entry!r}: use DAY@HH:MM, e.g. mon-fri@09:00") from exc
    return out


def due_platforms(schedule: Schedule, day: date) -> list[str]:
    return [p for p, days in schedule.items() if day.weekday() in days]


def weekly_counts(schedule: Schedule) -> dict[str, int]:
    return {p: len(days) for p, days in schedule.items()}
