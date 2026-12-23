import pytest

from content_agent.config import load_settings


def test_defaults_are_safe(monkeypatch):
    for k in ("DRY_RUN", "PUBLISH_MODE"):
        monkeypatch.delenv(k, raising=False)
    s = load_settings()
    assert s.dry_run is True
    assert s.publish_mode == "immediate"
    assert s.missing_for("x") == ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]


def test_bad_publish_mode(monkeypatch):
    monkeypatch.setenv("PUBLISH_MODE", "whenever")
    with pytest.raises(ValueError):
        load_settings()
