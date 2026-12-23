"""Settings read from environment variables.

Secrets never live in code or in the repository. Locally they come from a
`.env` file (loaded by `load_dotenv_file`); in production from the host's
environment variable settings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .schedule import DEFAULT_SCHEDULE, parse_platform

PLATFORMS = ("linkedin", "x", "instagram")


def load_dotenv_file(path: str | os.PathLike = ".env") -> None:
    """Load KEY=VALUE lines into os.environ without overriding real env vars."""
    p = Path(path)
    if not p.exists():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    dry_run: bool = True
    claude_model: str = "claude-opus-5-6"
    public_base_url: str = "http://localhost:8000"
    review_username: str = "elias"
    review_password: str = ""
    timezone: str = "America/Chicago"
    draft_time: str = "06:45"
    publish_mode: str = "slots"
    schedule: dict[str, dict[int, str]] = field(
        default_factory=lambda: {p: parse_platform(s) for p, s in DEFAULT_SCHEDULE.items()})
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    linkedin_access_token: str = ""
    linkedin_author_urn: str = ""
    linkedin_version: str = "202611"
    x_api_key: str = ""
    x_api_secret: str = ""
    x_access_token: str = ""
    x_access_token_secret: str = ""
    instagram_user_id: str = ""
    instagram_access_token: str = ""
    instagram_api_version: str = "v24.0"
    openai_api_key: str = ""
    openai_image_model: str = "gpt-image-2.6-flare"
    openai_image_quality: str = "medium"
    image_style: str = "abstract"
    data_dir: Path = Path("./data")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "content_agent.sqlite3"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    def missing_for(self, platform: str) -> list[str]:
        """Names of env vars a publisher still needs."""
        needed = {
            "linkedin": {
                "LINKEDIN_ACCESS_TOKEN": self.linkedin_access_token,
                "LINKEDIN_AUTHOR_URN": self.linkedin_author_urn,
            },
            "x": {
                "X_API_KEY": self.x_api_key,
                "X_API_SECRET": self.x_api_secret,
                "X_ACCESS_TOKEN": self.x_access_token,
                "X_ACCESS_TOKEN_SECRET": self.x_access_token_secret,
            },
            "instagram": {
                "INSTAGRAM_USER_ID": self.instagram_user_id,
                "INSTAGRAM_ACCESS_TOKEN": self.instagram_access_token,
                "PUBLIC_BASE_URL": self.public_base_url,
            },
        }[platform]
        return [k for k, v in needed.items() if not v]


def load_settings() -> Settings:
    publish_mode = _str("PUBLISH_MODE", "slots").lower()
    if publish_mode not in {"immediate", "slots"}:
        raise ValueError("PUBLISH_MODE must be 'immediate' or 'slots'")
    image_style = _str("IMAGE_STYLE", "abstract").lower()
    if image_style not in {"abstract", "object"}:
        raise ValueError("IMAGE_STYLE must be 'abstract' or 'object'")
    return Settings(
        dry_run=_bool("DRY_RUN", True),
        claude_model=_str("CLAUDE_MODEL", "claude-opus-5-6"),
        public_base_url=_str("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
        review_username=_str("REVIEW_USERNAME", "elias"),
        review_password=_str("REVIEW_PASSWORD"),
        timezone=_str("TIMEZONE", "America/Chicago"),
        draft_time=_str("DRAFT_TIME", "06:45"),
        publish_mode=publish_mode,
        schedule={p: parse_platform(os.environ.get(f"SCHEDULE_{p.upper()}", DEFAULT_SCHEDULE[p]))
                  for p in PLATFORMS},
        telegram_bot_token=_str("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=_str("TELEGRAM_CHAT_ID"),
        linkedin_access_token=_str("LINKEDIN_ACCESS_TOKEN"),
        linkedin_author_urn=_str("LINKEDIN_AUTHOR_URN"),
        linkedin_version=_str("LINKEDIN_VERSION", "202611"),
        x_api_key=_str("X_API_KEY"),
        x_api_secret=_str("X_API_SECRET"),
        x_access_token=_str("X_ACCESS_TOKEN"),
        x_access_token_secret=_str("X_ACCESS_TOKEN_SECRET"),
        instagram_user_id=_str("INSTAGRAM_USER_ID"),
        instagram_access_token=_str("INSTAGRAM_ACCESS_TOKEN"),
        instagram_api_version=_str("INSTAGRAM_API_VERSION", "v24.0"),
        openai_api_key=_str("OPENAI_API_KEY"),
        openai_image_model=_str("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare"),
        openai_image_quality=_str("OPENAI_IMAGE_QUALITY", "medium"),
        image_style=image_style,
        data_dir=Path(_str("DATA_DIR", "./data")),
    )
