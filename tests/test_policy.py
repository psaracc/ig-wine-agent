from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from igagent.config import Config
from igagent.policy import decide, guardrail_hits, in_quiet_hours

TZ = ZoneInfo("Europe/Lisbon")
NOON = datetime(2026, 11, 2, 12, 0, tzinfo=TZ)


def cfg(**kw):
    return Config(auto_categories=frozenset({"SUPPORT", "KEYWORD"}), **kw)


def test_noise_is_skipped():
    assert decide("NOISE", "spam", "x", cfg(), 0, NOON).action == "skip"


def test_no_draft_is_skipped():
    assert decide("SUPPORT", "top", None, cfg(), 0, NOON).action == "skip"


def test_support_goes_auto():
    assert decide("SUPPORT", "👏", "Obrigado!", cfg(), 0, NOON).action == "auto"


def test_question_always_queued():
    assert decide("QUESTION", "qual compro?", "Este.", cfg(), 0, NOON).action == "queue"


def test_minor_mention_never_auto():
    d = decide("SUPPORT", "tenho 16 anos posso provar?", "Obrigado!", cfg(), 0, NOON)
    assert d.action == "queue" and "minors" in d.reason


def test_health_claim_in_draft_never_auto():
    d = decide("SUPPORT", "adoro", "Faz bem à saúde, é saudável.", cfg(), 0, NOON)
    assert d.action == "queue"


def test_word_boundary_avoids_false_positive():
    assert guardrail_hits("procura um tinto") == []  # "cura" dentro de "procura"
    assert guardrail_hits("isto cura tudo")


def test_link_or_long_draft_queued():
    assert decide("SUPPORT", "ok", "vê http://x.pt", cfg(), 0, NOON).action == "queue"
    assert decide("SUPPORT", "ok", "a" * 221, cfg(), 0, NOON).action == "queue"


@pytest.mark.parametrize("hour", [23, 0, 3, 7])
def test_quiet_hours_defer(hour):
    now = datetime(2026, 11, 2, hour, 30, tzinfo=TZ)
    assert decide("SUPPORT", "ok", "Obrigado!", cfg(), 0, now).action == "defer"


def test_rate_limit_defers():
    assert decide("SUPPORT", "ok", "Obrigado!", cfg(max_replies_per_hour=2), 2, NOON).action == "defer"


def test_quiet_hours_helper():
    assert in_quiet_hours(datetime(2026, 1, 1, 22, tzinfo=TZ), 22, 8)
    assert not in_quiet_hours(datetime(2026, 1, 1, 8, tzinfo=TZ), 22, 8)
    assert not in_quiet_hours(datetime(2026, 1, 1, 12, tzinfo=TZ), 5, 5)


def test_auto_categories_are_restricted():
    with pytest.raises(ValueError):
        Config(auto_categories=frozenset({"LEAD"}))
