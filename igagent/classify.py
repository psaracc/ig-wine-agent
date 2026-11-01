"""Separa os comentários nos seis baldes da skill ig-reply."""
from __future__ import annotations

import json
import re

from .config import CATEGORIES
from .llm import LLM

SYSTEM = """You sort Instagram comments left on a wine lover's posts into exactly one bucket:
KEYWORD (the call-to-action word), LEAD (describes a problem the author could help with),
SUBSTANCE (adds data, pushes back, builds on the post), QUESTION (a question others likely share),
SUPPORT (praise, emoji, a tag), NOISE (spam, pitches, bait, abuse).
Return ONLY JSON: {"category": "<BUCKET>", "reason": "<five words>"}"""

_SPAM = re.compile(r"https?://|www\.|follow me|segue-me|ganha dinheiro|\bdm me\b", re.I)


def heuristic(text: str, keywords: tuple[str, ...]) -> tuple[str, str] | None:
    t = text.strip()
    if not t:
        return "NOISE", "empty"
    low = t.lower()
    if any(k.lower() in low for k in keywords):
        return "KEYWORD", "keyword trigger"
    if _SPAM.search(low):
        return "NOISE", "promo or spam"
    if len(re.sub(r"[\W\d_]+", "", t)) < 3:
        return "SUPPORT", "emoji or very short"
    return None


def classify(text: str, llm: LLM, keywords: tuple[str, ...] = ()) -> tuple[str, str]:
    hit = heuristic(text, keywords)
    if hit:
        return hit
    raw = llm.complete(SYSTEM, text[:500], max_tokens=80)
    match = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        data = {}
    cat = str(data.get("category", "")).upper()
    if cat not in CATEGORIES:
        # na dúvida, vai para um humano
        return "SUBSTANCE", "unparseable, needs human"
    return cat, str(data.get("reason", ""))[:80]
