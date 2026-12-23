"""Command line: python -m content_agent <command>."""

from __future__ import annotations

import argparse
import logging
import sys

from .config import PLATFORMS, load_dotenv_file, load_settings
from .db import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="content_agent")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="show which settings each platform still needs")
    draft = sub.add_parser("draft", help="run the morning draft job once, now")
    draft.add_argument("--platforms", default="", help="comma list; default: the platforms due today")
    sub.add_parser("publish-due", help="publish approved posts whose time has come")
    sub.add_parser("linkedin-whoami", help="print LINKEDIN_AUTHOR_URN for your access token")
    sub.add_parser("refresh-instagram-token", help="extend the Instagram token by 60 days")
    serve = sub.add_parser("serve", help="run the approval page and scheduler locally")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    load_dotenv_file()
    settings = load_settings()

    if args.cmd == "check":
        print(f"DRY_RUN={settings.dry_run}  PUBLISH_MODE={settings.publish_mode}")
        from .schedule import DAYS
        for p in PLATFORMS:
            days = settings.schedule[p]
            print(f"  {p:10s} " + (", ".join(f"{DAYS[d]} {t}" for d, t in sorted(days.items())) or "never"))
        print("approval page:", "ready" if settings.review_password else "missing REVIEW_PASSWORD")
        for p in PLATFORMS:
            missing = settings.missing_for(p)
            print(f"{p:10s}", "ready" if not missing else "missing " + ", ".join(missing))
        return 0
    if args.cmd == "linkedin-whoami":
        from .publishers.linkedin import whoami
        print(whoami(settings.linkedin_access_token))
        return 0

    store = Store(settings.db_path)
    if args.cmd == "draft":
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from .pipeline import run_daily
        from .schedule import due_platforms
        platforms = [p.strip() for p in args.platforms.split(",") if p.strip()] or \
            due_platforms(settings.schedule, datetime.now(ZoneInfo(settings.timezone)).date())
        if not platforms:
            print("nothing scheduled today; pass --platforms linkedin,x,instagram to draft anyway")
            return 0
        print("batch", run_daily(settings, store, platforms=platforms), "ready at", settings.public_base_url)
    elif args.cmd == "publish-due":
        from .publishers import load_all
        from .scheduler import publish_due
        load_all()
        print("published", publish_due(settings, store))
    elif args.cmd == "refresh-instagram-token":
        from .publishers.instagram import refresh_token
        print("new token expires in", refresh_token(settings, store), "seconds")
    elif args.cmd == "serve":
        from .app import app
        app.run(host="127.0.0.1", port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
