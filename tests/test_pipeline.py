import json
from datetime import datetime
from zoneinfo import ZoneInfo

from igagent.config import Config
from igagent.pipeline import ingest, process, send_ready
from igagent.store import Store

NOON = datetime(2026, 11, 2, 12, 0, tzinfo=ZoneInfo("Europe/Lisbon"))


class FakeGraph:
    def __init__(self):
        self.replies = []

    def recent_media(self, limit):
        return [{"id": "m1", "caption": "Tinto do Douro"}]

    def comments(self, media_id, limit):
        return [
            {"id": "c1", "text": "👏👏", "username": "ana"},
            {"id": "c2", "text": "Que vinho recomendas para churrasco?", "username": "rui"},
            {"id": "c3", "text": "quero vinho30", "username": "eva"},
            {"id": "c4", "text": "Segue-me e ganha dinheiro", "username": "bot"},
            {"id": "c5", "text": "obrigado a todos", "username": "me"},
            {"id": "c6", "text": "👏", "username": "joe", "replies": {"data": [{"username": "me"}]}},
        ]

    def reply(self, comment_id, message):
        self.replies.append((comment_id, message))
        return {"id": "r"}


class FakeLLM:
    def complete(self, system, user, max_tokens=400):
        if "Return ONLY JSON" in system:
            return json.dumps({"category": "QUESTION", "reason": "fake"})
        return "Obrigado!"


def make(tmp_path, **kw):
    cfg = Config(
        ig_username="me", db_path=tmp_path / "t.db", keyword_triggers=("vinho30",),
        auto_categories=frozenset({"SUPPORT"}), **kw,
    )
    return cfg, Store(cfg.db_path), FakeGraph()


def test_flow_dry_run_sends_nothing(tmp_path):
    cfg, store, graph = make(tmp_path)  # dry_run=True por defeito
    ingest(graph, store, cfg)
    process(store, FakeLLM(), cfg, "voz", NOON)
    status = {r["id"]: r["status"] for r in store.db.execute("SELECT id, status FROM comments")}
    assert status == {"c1": "auto", "c2": "queued", "c3": "queued", "c4": "skipped", "c6": "skipped"}
    assert "c5" not in status  # o teu próprio comentário não entra
    assert send_ready(graph, store, cfg)["dry_run"] == 1
    assert graph.replies == []


def test_real_send_is_idempotent(tmp_path):
    cfg, store, graph = make(tmp_path, dry_run=False)
    ingest(graph, store, cfg)
    process(store, FakeLLM(), cfg, "voz", NOON)
    assert send_ready(graph, store, cfg)["sent"] == 1
    # segunda volta: nada de novo para enviar nem para ingerir
    assert ingest(graph, store, cfg) == 0
    process(store, FakeLLM(), cfg, "voz", NOON)
    send_ready(graph, store, cfg)
    assert graph.replies == [("c1", "Obrigado!")]


def test_approved_item_is_sent(tmp_path):
    cfg, store, graph = make(tmp_path, dry_run=False)
    ingest(graph, store, cfg)
    process(store, FakeLLM(), cfg, "voz", NOON)
    store.update("c2", draft="Um Douro tinto com pouca madeira.", status="approved")
    send_ready(graph, store, cfg)
    assert ("c2", "Um Douro tinto com pouca madeira.") in graph.replies


def test_rate_limit_at_send_time(tmp_path):
    cfg, store, graph = make(tmp_path, dry_run=False, max_replies_per_hour=1)
    ingest(graph, store, cfg)
    process(store, FakeLLM(), cfg, "voz", NOON)
    store.update("c2", status="approved")
    out = send_ready(graph, store, cfg)
    assert out["sent"] == 1 and out["rate_limited"] == 1
