"""Morning notification. Telegram is optional; without it, open the approval page yourself."""

from __future__ import annotations

import logging

import requests

from .config import Settings

log = logging.getLogger(__name__)


def send_morning_ping(settings: Settings, text: str) -> bool:
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        log.info("telegram not configured; skipping notification")
        return False
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": settings.telegram_chat_id, "text": text,
                                     "disable_web_page_preview": True}, timeout=15)
        r.raise_for_status()
        return True
    except requests.RequestException as exc:
        # Never log the URL: it contains the bot token.
        log.warning("telegram notification failed: %s", type(exc).__name__)
        return False
