"""Approval page: review, edit, approve or skip each morning's posts from a phone.

Protected by HTTP Basic Auth over HTTPS. Every form carries an HMAC token so
another site cannot submit approvals using the browser's saved login.
Images under /media/ are public on purpose: Instagram's servers must fetch them.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Callable

from flask import Flask, Response, abort, redirect, render_template_string, request, send_from_directory, url_for

from .config import PLATFORMS, Settings
from .db import Store, utcnow
from .pipeline import typed_fallback, wants_image
from .timing import publish_time

log = logging.getLogger(__name__)

MEDIA_NAME = re.compile(r"^[0-9a-f]{32}\.jpg$")
LABELS = {"linkedin": "LinkedIn", "x": "X", "instagram": "Instagram"}

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Today's posts</title>
<style>
 body{font:16px/1.45 -apple-system,system-ui,sans-serif;margin:0;background:#f4f5f7;color:#111}
 header{padding:16px 18px;background:#0e1117;color:#fff}
 header a{color:#5eead4}
 main{padding:12px;max-width:760px;margin:auto}
 .card{background:#fff;border-radius:14px;padding:14px;margin:12px 0;box-shadow:0 1px 3px #0001}
 h2{font-size:18px;margin:0 0 8px;display:flex;justify-content:space-between;align-items:center}
 .badge{font-size:12px;padding:3px 8px;border-radius:99px;background:#e5e7eb}
 .published{background:#bbf7d0}.approved,.publishing{background:#fde68a}.failed{background:#fecaca}.skipped{background:#e5e7eb}
 textarea{width:100%;box-sizing:border-box;min-height:220px;font:15px/1.45 inherit;padding:10px;border:1px solid #ccc;border-radius:10px}
 pre{white-space:pre-wrap;font:15px/1.45 inherit;margin:0}
 img{width:100%;border-radius:10px;margin-bottom:8px}
 .row{display:flex;gap:10px;margin-top:10px}
 button{flex:1;font-size:17px;padding:14px;border:0;border-radius:12px}
 .ok{background:#0f766e;color:#fff}.no{background:#e5e7eb}
 .muted{color:#666;font-size:13px}.err{color:#b91c1c;font-size:13px}
</style></head><body>
<header><strong>Today's posts</strong>{% if dry_run %} &middot; DRY RUN (nothing is really posted){% endif %}<br>
{% if batch %}<span class="muted" style="color:#aaa">{{ batch['story_source'] }}:</span>
<a href="{{ batch['story_url'] }}" rel="noopener noreferrer">{{ batch['story_title'] }}</a>{% endif %}</header>
<main>
{% if not batch %}<p>No drafts yet. They appear here after the morning run.</p>{% endif %}
{% for p in posts %}
<div class="card">
 <h2>{{ labels[p['platform']] }} <span class="badge {{ p['status'] }}">{{ p['status'] }}</span></h2>
 {% if p['image_path'] and (p['status'] == 'draft' or wants_image(p)) %}<img src="{{ url_for('media', name=p['image_path']) }}" alt="Picture card">{% endif %}
 {% if typed_fallback(p) %}<div class="muted">The source page couldn't be captured, so the picture shows the quote typed out.</div>{% endif %}
 {% if p['status'] == 'draft' %}
 <form method="post" action="{{ url_for('decide', post_id=p['id']) }}">
  <input type="hidden" name="token" value="{{ token(p['id']) }}">
  {% if p['image_path'] and p['platform'] != 'instagram' %}
  <label class="muted" style="display:block;margin:0 0 8px"><input type="checkbox" name="attach_image" value="1"
   {% if wants_image(p) %}checked{% endif %}> Include the picture</label>
  {% endif %}
  <textarea name="body" data-platform="{{ p['platform'] }}">{{ p['body'] }}</textarea>
  {% if p['platform'] == 'x' %}<div class="muted counter">Separate thread posts with a line containing only ---. Each part: 280 characters max.</div>{% endif %}
  <div class="row">
   <button class="no" name="action" value="skip">Skip</button>
   <button class="ok" name="action" value="approve">Approve</button>
  </div>
 </form>
 {% else %}
  <pre>{{ p['body'] }}</pre>
  {% if p['publish_at'] and p['status'] == 'approved' %}<p class="muted">Goes out {{ local(p['publish_at']) }}</p>{% endif %}
  {% if p['remote_id'] %}<p class="muted">Posted: {{ p['remote_id'] }}</p>{% endif %}
  {% if p['error'] %}<p class="err">{{ p['error'] }}</p>{% endif %}
 {% endif %}
</div>
{% endfor %}
<p class="muted"><a href="{{ url_for('history') }}">Earlier days</a></p>
</main>
<script>
document.querySelectorAll('textarea[data-platform="x"]').forEach(function(t){
  var c=t.parentNode.querySelector('.counter');
  function upd(){var parts=t.value.split(/\\n\\s*---\\s*\\n/);
    c.textContent=parts.map(function(p,i){return 'Part '+(i+1)+': '+p.trim().length+'/280'}).join('  ');}
  t.addEventListener('input',upd);upd();
});
</script>
</body></html>"""

HISTORY = """<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Earlier days</title></head><body style="font:16px -apple-system,system-ui,sans-serif;padding:16px">
<h1>Earlier days</h1><ul>{% for b in batches %}
<li><a href="{{ url_for('index', batch=b['id']) }}">{{ b['created_at'][:10] }}: {{ b['story_title'] }}</a></li>
{% endfor %}</ul></body></html>"""


def create_app(settings: Settings, store: Store,
               on_approve: Callable[[int], None] | None = None) -> Flask:
    if not settings.review_password:
        raise RuntimeError("REVIEW_PASSWORD must be set before the approval page can run")

    app = Flask(__name__)
    secret = settings.review_password.encode()

    tz = ZoneInfo(settings.timezone)

    def local_time(iso: str) -> str:
        dt = datetime.fromisoformat(iso).astimezone(tz)
        return dt.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")

    def token(post_id: int) -> str:
        return hmac.new(secret, f"post:{post_id}".encode(), hashlib.sha256).hexdigest()

    def authorized() -> bool:
        auth = request.authorization
        return bool(auth and hmac.compare_digest(auth.username or "", settings.review_username)
                    and hmac.compare_digest(auth.password or "", settings.review_password))

    @app.before_request
    def require_login():
        if request.endpoint in {"media", "healthz"}:
            return None
        if not authorized():
            return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="content-agent"'})
        return None

    @app.after_request
    def security_headers(resp: Response):
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.get("/")
    def index():
        batch_id = request.args.get("batch", type=int)
        batch = store.get_batch(batch_id) if batch_id else store.latest_batch()
        posts = store.posts_for_batch(batch["id"]) if batch else []
        posts = sorted(posts, key=lambda p: PLATFORMS.index(p["platform"]))
        return render_template_string(PAGE, batch=batch, posts=posts, labels=LABELS, token=token,
                                      dry_run=settings.dry_run, local=local_time, wants_image=wants_image, typed_fallback=typed_fallback)

    @app.post("/posts/<int:post_id>")
    def decide(post_id: int):
        post = store.get_post(post_id)
        if post is None:
            abort(404)
        if not hmac.compare_digest(request.form.get("token", ""), token(post_id)):
            abort(403)
        if post["status"] != "draft":
            return redirect(url_for("index", batch=post["batch_id"]))
        action = request.form.get("action")
        if action == "skip":
            store.set_status(post_id, "skipped")
        elif action == "approve":
            body = (request.form.get("body") or "").replace("\r\n", "\n").strip()
            if not body:
                abort(400, "Post text is empty")
            store.update_body(post_id, body)
            if post["platform"] != "instagram":
                store.update_extra(post_id, attach_image=request.form.get("attach_image") == "1")
            when = publish_time(settings, post["platform"]).astimezone(timezone.utc).isoformat(timespec="seconds")
            store.set_status(post_id, "approved", publish_at=when)
            log.info("post %s approved for %s", post_id, when)
            if on_approve is not None:
                on_approve(post_id)
        else:
            abort(400)
        return redirect(url_for("index", batch=post["batch_id"]))

    @app.get("/history")
    def history():
        return render_template_string(HISTORY, batches=store.recent_batches(30))

    @app.get("/media/<name>")
    def media(name: str):
        if not MEDIA_NAME.match(name):
            abort(404)
        return send_from_directory(settings.media_dir.resolve(), name, mimetype="image/jpeg")

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "time": utcnow()}

    return app
