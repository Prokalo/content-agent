"""Production entry point: `gunicorn -w 1 --threads 4 content_agent.app:app`.

Run exactly one worker process: the scheduler lives inside it.
"""

from __future__ import annotations

import logging

from .config import load_dotenv_file, load_settings
from .db import Store
from .publishers import load_all
from .scheduler import build_scheduler, publish_soon
from .web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def build():
    load_dotenv_file()
    settings = load_settings()
    load_all()
    store = Store(settings.db_path)
    sched = build_scheduler(settings, store)
    flask_app = create_app(settings, store, on_approve=lambda pid: publish_soon(sched, settings, store, pid))
    sched.start()
    logging.getLogger(__name__).info("content-agent started (dry_run=%s, publish_mode=%s)",
                                     settings.dry_run, settings.publish_mode)
    return flask_app


app = build()
