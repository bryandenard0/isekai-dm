from datetime import UTC, datetime

import pytest

from isekai_dm.bot.admin import month_start, month_totals, over_cap, record_spend, spend_text
from isekai_dm.bot.config import Settings
from isekai_dm.bot.store import SqliteStore


def ts(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=UTC).timestamp()


@pytest.fixture
def store():
    return SqliteStore()


def test_month_start_is_utc():
    assert month_start(ts(2027, 1, 31, 23)) == ts(2027, 1, 1)
    assert month_start(ts(2027, 2, 1, 0)) == ts(2027, 2, 1)


def test_month_totals_and_copy(store):
    s = Settings()
    assert spend_text(store, "g", s, ts(2027, 1, 15)) == "🤖 AI: $0.00 of $20.00 (0 calls) · 🎨 Images: $0.00 of $5.00 (0 calls)"
    record_spend(store, "g", "ai", 250, "narration", ts(2027, 1, 31, 23))      # last month
    record_spend(store, "g", "ai", 1234, "narration", ts(2027, 2, 1, 1))
    record_spend(store, "g", "ai", 1, "tip", ts(2027, 2, 2))
    record_spend(store, "g", "image", 39, "portrait", ts(2027, 2, 3))
    record_spend(store, "other", "image", 500, "portrait", ts(2027, 2, 3))
    now = ts(2027, 2, 10)
    assert month_totals(store, "g", now) == {"ai": (1235, 2), "image": (39, 1)}
    assert spend_text(store, "g", s, now) == "🤖 AI: $12.35 of $20.00 (2 calls) · 🎨 Images: $0.39 of $5.00 (1 call)"


def test_over_cap(store):
    s = Settings(ai_cap_usd=1)
    now = ts(2027, 3, 5)
    record_spend(store, "g", "ai", 99, "x", now)
    assert not over_cap(store, "g", "ai", s, now)
    record_spend(store, "g", "ai", 1, "x", now)
    assert over_cap(store, "g", "ai", s, now)
    assert not over_cap(store, "g", "image", s, now)
    with pytest.raises(ValueError):
        record_spend(store, "g", "coffee", 1, "x", now)
    with pytest.raises(ValueError):
        record_spend(store, "g", "ai", -5, "x", now)


