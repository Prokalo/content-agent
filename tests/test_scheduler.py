from content_agent.config import Settings
from content_agent.db import Store
from content_agent.scheduler import build_scheduler, publish_due


def test_jobs_registered(tmp_path):
    s = Settings(data_dir=tmp_path)
    sched = build_scheduler(s, Store(s.db_path))
    assert {j.id for j in sched.get_jobs()} == {"morning_drafts", "publish_due", "instagram_token_refresh"}


def test_publish_due_dry_run(tmp_path):
    s = Settings(data_dir=tmp_path, dry_run=True)
    store = Store(s.db_path)
    b = store.create_batch("T", "u", "s")
    pid = store.add_post(b, "x", "hello")
    store.set_status(pid, "approved", publish_at="2020-01-01T00:00:00+00:00")
    assert publish_due(s, store) == 1
    assert store.get_post(pid)["status"] == "published"


def test_cli_check(capsys, monkeypatch):
    from content_agent.__main__ import main
    monkeypatch.setenv("DRY_RUN", "true")
    assert main(["check"]) == 0
    assert "linkedin" in capsys.readouterr().out


def test_daily_job_skips_weekend(tmp_path, monkeypatch):
    import content_agent.scheduler as sch
    calls = []
    monkeypatch.setattr(sch, "run_daily", lambda *a, **k: calls.append(k["platforms"]) or 1)
    monkeypatch.setattr(sch, "due_platforms", lambda schedule, day: [])
    s = Settings(data_dir=tmp_path)
    sch._safe_daily(s, Store(s.db_path))
    assert calls == []
    monkeypatch.setattr(sch, "due_platforms", lambda schedule, day: ["x"])
    sch._safe_daily(s, Store(s.db_path))
    assert calls == [["x"]]
