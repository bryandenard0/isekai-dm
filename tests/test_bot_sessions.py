import random

import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.parties import create_party, invite, join, leave
from isekai_dm.bot.pregens import PREGENS, take_pregen
from isekai_dm.bot.sessions import (
    active_session,
    check_pauses,
    end_session,
    here,
    present_count,
    quorum_needed,
    record_message,
    start_session,
)
from isekai_dm.bot.store import SqliteStore

MIN = 60.0


@pytest.fixture
def store(srd):
    s = SqliteStore()
    for i, name in enumerate(sorted(PREGENS)):          # u0 Goro, u1 Kaito, u2 Mei, u3 Mira, u4 Rin, u5 Sora
        take_pregen(srd, s, "s1", f"u{i}", name, random.Random(i))
    create_party(s, "s1", "u1", "Lanterns")
    for p in ("u2", "u3", "u4"):
        invite(s, "s1", "u1", p)
        join(s, "s1", p, "Lanterns")
    return s


def test_quorum_table():
    assert [quorum_needed(n) for n in range(1, 9)] == [1, 2, 2, 3, 3, 4, 5, 5]


def test_quorum_refusal_and_here(store):
    here(store, "s1", "u2", 0.0)
    with pytest.raises(BotError, match=r"2 of 4 here; a session needs 3. Others can type /here."):
        start_session(store, "s1", "u1", 1 * MIN)
    here(store, "s1", "u3", 2 * MIN)
    session = start_session(store, "s1", "u1", 3 * MIN)
    assert session["players"] == ["u1", "u2", "u3"]
    assert active_session(store, "s1", "Lanterns") == session


def test_here_expires_after_ten_minutes(store):
    here(store, "s1", "u2", 0.0)
    here(store, "s1", "u3", 0.0)
    assert present_count(store, "s1", store.load_party("s1", "Lanterns"), 10 * MIN) == 2
    with pytest.raises(BotError, match="1 of 4 here"):
        start_session(store, "s1", "u1", 10 * MIN + 1)


def test_only_the_leader_starts_and_one_at_a_time(store):
    here(store, "s1", "u2", 0.0)
    here(store, "s1", "u3", 0.0)
    with pytest.raises(BotError, match="Only the leader"):
        start_session(store, "s1", "u2", 0.0)
    with pytest.raises(BotError, match="not in a party"):
        start_session(store, "s1", "u0", 0.0)
    start_session(store, "s1", "u1", 0.0)
    with pytest.raises(BotError, match="already running"):
        start_session(store, "s1", "u1", 1.0)


def test_end_writes_the_summary(store):
    here(store, "s1", "u2", 0.0)
    here(store, "s1", "u3", 0.0)
    start_session(store, "s1", "u1", 0.0)
    record_message(store, "s1", "Lanterns", "u2", 60.0)
    record_message(store, "s1", "Lanterns", "u4", 120.0)          # a late arrival joins the session
    text = end_session(store, "s1", "u1", 45 * MIN)
    assert text == "Session ended after 45 minutes. Played: Kaito, Mei, Mira, Rin · 2 messages."
    assert active_session(store, "s1", "Lanterns") is None
    kinds = [(e.kind, e.text) for e in store.read_log("s1", "Lanterns")]
    assert kinds[0] == ("session", "Session started with Kaito, Mei, Mira.")
    assert kinds[-1] == ("session", text)
    with pytest.raises(BotError, match="no session"):
        end_session(store, "s1", "u1", 46 * MIN)


def test_pause_after_thirty_minutes(store):
    here(store, "s1", "u2", 0.0)
    here(store, "s1", "u3", 0.0)
    start_session(store, "s1", "u1", 0.0)
    record_message(store, "s1", "Lanterns", "u2", 10 * MIN)
    assert check_pauses(store, "s1", 39 * MIN, pause_minutes=30) == []
    paused = check_pauses(store, "s1", 40 * MIN, pause_minutes=30)
    assert paused[0][0]["name"] == "Lanterns"
    assert paused[0][1] == "Session paused after 30 minutes of silence (40 minutes in all). Played: Kaito, Mei, Mira · 1 message."
    assert active_session(store, "s1", "Lanterns") is None


def test_a_leaver_drops_out_of_the_quorum(store):
    here(store, "s1", "u2", 0.0)
    here(store, "s1", "u3", 0.0)
    leave(store, "s1", "u4")                       # 3 members now: 2 needed
    leave(store, "s1", "u3")                       # u3 was here, but no longer counts
    party = store.load_party("s1", "Lanterns")
    assert present_count(store, "s1", party, 0.0) == 1
    start_session(store, "s1", "u1", 0.0)          # leader + u2 = 2 of 2
