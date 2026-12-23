import pytest

from content_agent.config import load_settings


def test_defaults_are_safe(monkeypatch):
    for k in ("DRY_RUN", "PUBLISH_MODE"):
        monkeypatch.delenv(k, raising=False)
    s = load_settings()
    assert s.dry_run is True
    assert s.publish_mode == "slots"
    assert s.missing_for("x") == ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]


def test_bad_publish_mode(monkeypatch):
    monkeypatch.setenv("PUBLISH_MODE", "whenever")
    with pytest.raises(ValueError):
        load_settings()


def test_diagram_switches(monkeypatch):
    for k in ("DIAGRAMS", "ANIMATE"):
        monkeypatch.delenv(k, raising=False)
    s = load_settings()
    assert s.diagrams is True and s.animate is True
    monkeypatch.setenv("DIAGRAMS", "false")
    monkeypatch.setenv("ANIMATE", "0")
    s = load_settings()
    assert s.diagrams is False and s.animate is False
