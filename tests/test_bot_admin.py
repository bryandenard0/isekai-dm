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




# --- Task 3: admin checks and the Gift switch ---------------------------------------------------

@pytest.fixture
def core(srd):
    import random as _random

    from isekai_dm.bot.core import BotCore
    return BotCore(SqliteStore(), srd, Settings(), clock=lambda: ts(2027, 1, 10), rng=_random.Random(1))


ADMIN_COMMANDS = [("admin_gift_off", {"name": "Spark Bloom"}), ("admin_gift_on", {"name": "Spark Bloom"}),
                  ("admin_gifts", {}), ("admin_spend", {}), ("admin_claims", {})]


@pytest.mark.parametrize(("command", "args"), ADMIN_COMMANDS)
def test_non_admins_are_refused(core, command, args):
    [r] = core.command("g", "u1", command, **args)
    assert r.ephemeral and r.text == "Only members with the isekai-admin role can do that."


def test_switch_a_gift_off_and_on(core):
    core.command("g", "u1", "pregen", name="Kaito")                 # seed 1: Kaito takes Spark Bloom
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="spark bloom")
    assert r.ephemeral
    assert r.text == ("⛔ Spark Bloom (Rank S) is switched off: no new offers or sibling claims. "
                      "Its holders keep it for now: Kaito.")
    from isekai_dm.gifts.library import find
    assert find("Spark Bloom").id in core.store.load_pool("g").disabled
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="Spark Bloom")
    assert r.text == "Spark Bloom is already switched off."
    [r] = core.command("g", "a1", "admin_gifts", is_admin=True)
    assert r.text == "⛔ Switched off: Spark Bloom (Rank S, held by Kaito)"
    [r] = core.command("g", "a1", "admin_gift_on", is_admin=True, name="Spark Bloom")
    assert r.text == "✅ Spark Bloom is back in the pool."
    [r] = core.command("g", "a1", "admin_gifts", is_admin=True)
    assert r.text == "No Gifts are switched off."


def test_unknown_gift_name(core):
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="Banana Sword")
    assert r.ephemeral and "no Gift called 'Banana Sword'" in r.text


def test_switched_off_gifts_are_never_offered(core):
    import random as _random

    from isekai_dm.gifts.library import by_rank
    pool = core.store.load_pool("g")
    for g in by_rank("S"):
        pool.disable(g.id)
    core.store.save_pool("g", pool)
    for i in range(20):
        offers = core.store.load_pool("g").roll_offers(f"p{i}", _random.Random(i))
        assert all(o.rank != "S" for o in offers)


def test_spend_command(core):
    [r] = core.command("g", "a1", "admin_spend", is_admin=True)
    assert r.ephemeral and r.text == ("📅 January 2027 · 🤖 AI: $0.00 of $20.00 (0 calls) · "
                                      "🎨 Images: $0.00 of $5.00 (0 calls)")
