from datetime import date, datetime, timezone

import pytest

from content_agent.config import Settings, load_settings
from content_agent.schedule import due_platforms, parse_platform, weekly_counts
from content_agent.timing import publish_time


def test_parse_ranges_and_lists():
    assert parse_platform("mon-fri@09:00") == {0: "09:00", 1: "09:00", 2: "09:00", 3: "09:00", 4: "09:00"}
    assert parse_platform("tue@19:00, thu@9:00") == {1: "19:00", 3: "09:00"}
    assert parse_platform("") == {}
    with pytest.raises(ValueError):
        parse_platform("someday@09:00")
    with pytest.raises(ValueError):
        parse_platform("fri-mon@09:00")


def test_default_week_matches_plan():
    s = Settings()
    assert weekly_counts(s.schedule) == {"linkedin": 3, "x": 5, "instagram": 2}
    # Dec 2026 / Jan 2027: Mon Jan 4 .. Sun Jan 10
    assert due_platforms(s.schedule, date(2027, 1, 4)) == ["x"]
    assert sorted(due_platforms(s.schedule, date(2027, 1, 5))) == ["instagram", "linkedin", "x"]
    assert sorted(due_platforms(s.schedule, date(2027, 1, 6))) == ["linkedin", "x"]
    assert sorted(due_platforms(s.schedule, date(2027, 1, 7))) == ["instagram", "linkedin", "x"]
    assert due_platforms(s.schedule, date(2027, 1, 8)) == ["x"]
    assert due_platforms(s.schedule, date(2027, 1, 9)) == []


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("SCHEDULE_INSTAGRAM", "")
    monkeypatch.setenv("SCHEDULE_X", "mon@10:30,wed@10:30")
    s = load_settings()
    assert s.schedule["instagram"] == {}
    assert s.schedule["x"] == {0: "10:30", 2: "10:30"}
    assert s.publish_mode == "slots"


# Tuesday Jan 5, 2027. Central = UTC-6.
def utc(h, m=0, day=5):
    return datetime(2027, 1, day, h, m, tzinfo=timezone.utc)


def test_slot_later_today():
    s = Settings()
    # 7:30 AM Central approval of today's Instagram post -> 7 PM Central = 01:00 UTC next day
    assert publish_time(s, "instagram", utc(13, 30)) == datetime(2027, 1, 6, 1, 0, tzinfo=timezone.utc)
    assert publish_time(s, "linkedin", utc(13, 30)) == utc(22)


def test_late_approval_goes_now():
    s = Settings()
    now = utc(16)  # 10 AM Central, X slot was 9 AM
    assert publish_time(s, "x", now) == now


def test_not_due_today_waits_for_next_day():
    s = Settings()
    now = datetime(2027, 1, 4, 14, 0, tzinfo=timezone.utc)  # Monday 8 AM Central
    assert publish_time(s, "linkedin", now) == utc(22)  # Tuesday 4 PM Central


def test_immediate_mode():
    s = Settings(publish_mode="immediate")
    assert publish_time(s, "linkedin", utc(13)) == utc(13)
