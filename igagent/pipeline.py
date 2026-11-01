"""ingest -> process -> send. Cada passo é idempotente."""
from __future__ import annotations

import time
from collections import Counter
from datetime import datetime

from .classify import classify
from .config import Config
from .draft import draft_reply
from .graph import GraphClient, GraphError
from .llm import LLM
from .policy import decide
from .store import Store

_STATUS = {"skip": "skipped", "queue": "queued", "auto": "auto", "defer": "deferred"}


def ingest(graph: GraphClient, store: Store, cfg: Config) -> int:
    """Traz comentários novos dos posts recentes. Ignora os teus e os já respondidos."""
    me = cfg.ig_username.lower()
    added = 0
    for media in graph.recent_media(cfg.media_limit):
        for c in graph.comments(media["id"], cfg.comments_limit):
            user = (c.get("username") or "").lower()
            if me and user == me:
                continue
            row = {
                "id": c["id"], "media_id": media["id"],
                "post_caption": media.get("caption") or "",
                "username": c.get("username") or "", "text": c.get("text") or "",
                "ts": c.get("timestamp") or "",
            }
            if not store.add_new(row):
                continue
            added += 1
            replies = (c.get("replies") or {}).get("data", [])
            if me and any((r.get("username") or "").lower() == me for r in replies):
                store.update(c["id"], status="skipped", note="já respondido")
    return added


def process(store: Store, llm: LLM, cfg: Config, voice: str, now: datetime) -> Counter:
    out: Counter = Counter()
    planned = store.sent_since(time.time() - 3600)
    for row in store.by_status("new", "deferred"):
        category, reason, draft = row["category"], row["reason"], row["draft"]
        if row["status"] == "new":
            category, reason = classify(row["text"], llm, cfg.keyword_triggers)
            draft = None
            if category != "NOISE":
                draft = draft_reply(
                    llm, username=row["username"], text=row["text"], category=category,
                    post_caption=row["post_caption"], voice=voice, handle=cfg.ig_username or "o autor",
                )
        d = decide(category, row["text"], draft, cfg, planned, now)
        if d.action == "auto":
            planned += 1
        status = _STATUS[d.action]
        store.update(row["id"], category=category, reason=reason, draft=draft, status=status, note=d.reason)
        out[status] += 1
    return out


def send_ready(graph: GraphClient, store: Store, cfg: Config) -> Counter:
    """Envia o que está 'auto' ou 'approved'. Com dry_run=True não envia nada."""
    out: Counter = Counter()
    sent = store.sent_since(time.time() - 3600)
    for row in store.by_status("auto", "approved"):
        if sent >= cfg.max_replies_per_hour:
            out["rate_limited"] += 1
            continue
        if cfg.dry_run:
            store.update(row["id"], status="dry_run", note="dry-run: não enviado")
            out["dry_run"] += 1
            continue
        try:
            graph.reply(row["id"], row["draft"])
        except GraphError as exc:
            store.update(row["id"], status="failed", note=str(exc)[:300])
            out["failed"] += 1
            continue
        store.update(row["id"], status="sent", sent_at=time.time())
        sent += 1
        out["sent"] += 1
    return out
