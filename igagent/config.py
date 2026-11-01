from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("KEYWORD", "LEAD", "SUBSTANCE", "QUESTION", "SUPPORT", "NOISE")

# Só estas categorias podem ser respondidas sem aprovação humana.
# LEAD, SUBSTANCE e QUESTION precisam sempre de um humano.
AUTO_ALLOWED = frozenset({"KEYWORD", "SUPPORT"})


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "sim"}


def _csv(name: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in os.getenv(name, "").split(",") if p.strip())


@dataclass(frozen=True)
class Config:
    ig_user_id: str = ""
    ig_username: str = ""
    access_token: str = ""
    graph_base: str = "https://graph.facebook.com"
    graph_version: str = "v23.0"  # confirma a versão atual na documentação da Meta
    model: str = "claude-sonnet-5-5"
    voice_path: Path = Path("config/voice.md")
    db_path: Path = Path("data/agent.db")
    dry_run: bool = True
    auto_categories: frozenset = frozenset()
    keyword_triggers: tuple = ()
    max_replies_per_hour: int = 10
    quiet_start: int = 23
    quiet_end: int = 8
    timezone: str = "Europe/Lisbon"
    media_limit: int = 10
    comments_limit: int = 50

    def __post_init__(self) -> None:
        bad = set(self.auto_categories) - AUTO_ALLOWED
        if bad:
            raise ValueError(
                f"AUTO_CATEGORIES só aceita {sorted(AUTO_ALLOWED)}; recebido {sorted(bad)}"
            )

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            ig_user_id=os.getenv("IG_USER_ID", ""),
            ig_username=os.getenv("IG_USERNAME", ""),
            access_token=os.getenv("IG_ACCESS_TOKEN", ""),
            graph_base=os.getenv("GRAPH_BASE", cls.graph_base),
            graph_version=os.getenv("GRAPH_VERSION", cls.graph_version),
            model=os.getenv("ANTHROPIC_MODEL", cls.model),
            voice_path=Path(os.getenv("VOICE_PATH", "config/voice.md")),
            db_path=Path(os.getenv("DB_PATH", "data/agent.db")),
            dry_run=_flag("DRY_RUN", True),
            auto_categories=frozenset(c.upper() for c in _csv("AUTO_CATEGORIES")),
            keyword_triggers=_csv("KEYWORD_TRIGGERS"),
            max_replies_per_hour=int(os.getenv("MAX_REPLIES_PER_HOUR", "10")),
            quiet_start=int(os.getenv("QUIET_START", "23")),
            quiet_end=int(os.getenv("QUIET_END", "8")),
            timezone=os.getenv("TZ_NAME", "Europe/Lisbon"),
        )
