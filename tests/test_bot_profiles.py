import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.profiles import PREGEN_THREADS, change_profile, load_profile, set_threads, set_tips, tips_on
from isekai_dm.bot.store import SqliteStore


@pytest.fixture
def store():
    return SqliteStore()


def test_defaults(store):
    p = load_profile(store, "g", "Kaito")
    assert p["goal"] == "Become someone people tell stories about."
    assert p["unfinished"] == "He never called his younger brother back."
    assert p["tips"] is None and tips_on(p)
    assert (p["learned"], p["tipped"], p["spotlight_sessions"], p["spotlights"]) == ([], {}, 0, 0)
    stranger = load_profile(store, "g", "Yuki")
    assert (stranger["backstory"], stranger["goal"], stranger["unfinished"]) == ("", "", "")
    assert set(PREGEN_THREADS) == {"kaito", "mira", "rin", "sora", "mei", "goro"}
    assert all(len(t["backstory"].split()) <= 80 for t in PREGEN_THREADS.values())


def test_set_threads_keeps_what_is_not_given(store):
    p = set_threads(store, "g", "kaito", goal="  Find my brother's number.  ")
    assert p["goal"] == "Find my brother's number."
    assert p["unfinished"] == PREGEN_THREADS["kaito"]["unfinished"]
    assert load_profile(store, "g", "KAITO")["goal"] == "Find my brother's number."


@pytest.mark.parametrize(("field", "words", "message"), [
    ("backstory", 81, "Keep the backstory under 80 words."),
    ("goal", 26, "Keep the goal under 25 words."),
    ("unfinished", 26, "Keep the unfinished thing under 25 words."),
])
def test_thread_limits(store, field, words, message):
    with pytest.raises(BotError, match=message):
        set_threads(store, "g", "Kaito", **{field: "word " * words})


def test_tips_and_changes(store):
    assert not tips_on(set_tips(store, "g", "Mira", False))
    assert tips_on(set_tips(store, "g", "Mira", True))
    p = change_profile(store, "g", "Mira", lambda p: p["learned"].append("saving-throw"))
    assert p["learned"] == ["saving-throw"] and p["tips"] is True
    assert load_profile(store, "other", "Mira")["learned"] == []


def _sp(sessions, spotlights):
    from isekai_dm.bot.profiles import default_profile
    return {**default_profile("x"), "spotlight_sessions": sessions, "spotlights": spotlights}


def test_spotlight_nudge():
    from isekai_dm.bot.profiles import spotlight_nudge
    assert spotlight_nudge([("Kaito", _sp(0, 1)), ("Mira", _sp(2, 0))]) == (
        "Mira has gone 2 sessions without a story moment of their own. When it fits, give Mira one: a vision, an NPC "
        "who knows something about Mira, or a choice that tests Mira's goal.")
    assert spotlight_nudge([("Kaito", _sp(1, 1)), ("Mira", _sp(1, 0))]).startswith("Mira has gone 1 session without")
    assert spotlight_nudge([("Mira", _sp(0, 0)), ("Kaito", _sp(0, 0))]) == (
        "Kaito hasn't had a story moment of their own yet. When it fits, give Kaito one: a vision, an NPC who knows "
        "something about Kaito, or a choice that tests Kaito's goal.")
    assert spotlight_nudge([("Kaito", _sp(5, 0))]) is None


def test_pregen_threads_reach_the_rules():
    from isekai_dm.ai.primer import dm_rules
    rules = " ".join(dm_rules().split())
    assert "Pay them off over many sessions; don't resolve them quickly." in rules
    assert "never mention them to the players." in rules
