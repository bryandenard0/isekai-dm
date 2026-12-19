import random

import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.parties import (
    create_party,
    invite,
    join,
    leave,
    party_by_thread,
    party_of,
    roster_lines,
    set_thread,
)
from isekai_dm.bot.pregens import PREGENS, take_pregen
from isekai_dm.bot.store import SqliteStore


@pytest.fixture
def store(srd):
    s = SqliteStore()
    for i, name in enumerate(sorted(PREGENS)):          # u0 Goro, u1 Kaito, u2 Mei, u3 Mira, u4 Rin, u5 Sora
        take_pregen(srd, s, "s1", f"u{i}", name, random.Random(i))
    return s


def test_create(store):
    with pytest.raises(BotError, match="ready-made character"):
        create_party(store, "s1", "nobody", "Lanterns")
    party = create_party(store, "s1", "u1", "Lanterns")
    assert party["leader"] == "u1" and party["members"] == ["u1"]
    assert party_of(store, "s1", "u1")["name"] == "Lanterns"
    with pytest.raises(BotError, match="already in Lanterns"):
        create_party(store, "s1", "u1", "Ravens")
    with pytest.raises(BotError, match="already a party called Lanterns"):
        create_party(store, "s1", "u2", "lanterns")
    with pytest.raises(BotError, match="name"):
        create_party(store, "s1", "u2", "  ")


def test_invite_and_join(store):
    create_party(store, "s1", "u1", "Lanterns")
    with pytest.raises(BotError, match="Only the leader"):
        invite(store, "s1", "u2", "u3")
    with pytest.raises(BotError, match="aren't invited"):
        join(store, "s1", "u2", "Lanterns")
    invite(store, "s1", "u1", "u2")
    with pytest.raises(BotError, match="already invited"):
        invite(store, "s1", "u1", "u2")
    party = join(store, "s1", "u2", "lanterns")
    assert party["members"] == ["u1", "u2"] and party["invites"] == []
    invite(store, "s1", "u1", "u9")                      # may take a character before joining
    with pytest.raises(BotError, match="ready-made character"):
        join(store, "s1", "u9", "Lanterns")


def test_cap_of_eight_counts_invites(store):
    create_party(store, "s1", "u1", "Lanterns")
    for i in range(7):
        invite(store, "s1", "u1", f"x{i}")
    with pytest.raises(BotError, match="8"):
        invite(store, "s1", "u1", "x7")


def test_leave(store):
    create_party(store, "s1", "u1", "Lanterns")
    for p in ("u2", "u3"):
        invite(store, "s1", "u1", p)
        join(store, "s1", p, "Lanterns")
    party, note = leave(store, "s1", "u1")
    assert party["leader"] == "u2" and party["members"] == ["u2", "u3"]
    assert "Mei now leads Lanterns" in note
    leave(store, "s1", "u3")
    party, note = leave(store, "s1", "u2")
    assert party is None and "disbanded" in note
    assert store.load_party("s1", "Lanterns") is None
    with pytest.raises(BotError, match="not in a party"):
        leave(store, "s1", "u2")


def test_thread_and_roster(store):
    create_party(store, "s1", "u1", "Lanterns")
    invite(store, "s1", "u1", "u4")
    join(store, "s1", "u4", "Lanterns")
    invite(store, "s1", "u1", "u5")
    set_thread(store, "s1", "Lanterns", "t42")
    assert party_by_thread(store, "s1", "t42")["name"] == "Lanterns"
    assert party_by_thread(store, "s1", "t43") is None
    assert roster_lines(store, "s1", store.load_party("s1", "Lanterns")) == [
        "🏮 Lanterns (2 of 8)",
        "👑 Kaito · Lv 1 Rogue",
        "· Rin · Lv 1 Wizard",
        "✉️ 1 invite pending",
    ]
