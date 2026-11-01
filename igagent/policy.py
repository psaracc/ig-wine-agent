"""Decide o que acontece a cada rascunho: ignorar, fila, enviar já ou adiar."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import Config

_GUARDRAILS = json.loads((Path(__file__).parent / "guardrails.json").read_text(encoding="utf-8"))
_URL = re.compile(r"https?://|www\.", re.I)
MAX_AUTO_LEN = 220


@dataclass(frozen=True)
class Decision:
    action: str  # skip | queue | auto | defer
    reason: str


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def guardrail_hits(text: str) -> list[str]:
    n = _norm(text)
    hits = []
    for group, terms in _GUARDRAILS.items():
        for term in terms:
            if re.search(rf"(?<!\w){re.escape(_norm(term))}(?!\w)", n):
                hits.append(f"{group}:{term}")
    return hits


def in_quiet_hours(now: datetime, start: int, end: int) -> bool:
    if start == end:
        return False
    h = now.hour
    return (h >= start or h < end) if start > end else (start <= h < end)


def decide(
    category: str, comment_text: str, draft: str | None,
    cfg: Config, sent_last_hour: int, now: datetime,
) -> Decision:
    if category == "NOISE" or not draft:
        return Decision("skip", "ruído ou sem resposta")
    hits = guardrail_hits(comment_text) + guardrail_hits(draft)
    if hits:
        return Decision("queue", "guardrail: " + ", ".join(hits[:3]))
    if category not in cfg.auto_categories:
        return Decision("queue", f"{category} precisa de aprovação")
    if _URL.search(draft) or len(draft) > MAX_AUTO_LEN:
        return Decision("queue", "resposta longa ou com link")
    if in_quiet_hours(now, cfg.quiet_start, cfg.quiet_end):
        return Decision("defer", "horas de silêncio")
    if sent_last_hour >= cfg.max_replies_per_hour:
        return Decision("defer", "limite por hora")
    return Decision("auto", f"{category} permitido em automático")
