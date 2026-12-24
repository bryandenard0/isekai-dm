"""The tutorial for one player: the way in, what may be fought, and what the DM is told."""
import random
from types import SimpleNamespace

import pytest

from isekai_dm.ai.client import ScriptedClient, text_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import FightError, start_fight
from isekai_dm.bot.parties import party_of
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.store import SqliteStore

pytestmark = pytest.mark.real_party
G, P1, P2 = "7", "101", "102"


@pytest.fixture
def clock():
    c = SimpleNamespace(now=1000.0)
    return c


@pytest.fixture
def core(srd, clock):
    core = BotCore(SqliteStore(), srd, Settings(), clock=lambda: clock.now, rng=random.Random(7), primer="Aetheris.",
                   client=ScriptedClient([text_result("Rain on the road.")] * 5))
    core.command(G, P1, "pregen", name="Kaito")
    core.command(G, P2, "pregen", name="Mira")
    return core


def said(replies):
    return "\n".join(r.text for r in replies if r.text)


def begin(core, player=P1, thread="t1"):
    """/tutorial, and what the adapter does with the thread it asks for."""
    out = core.command(G, player, "tutorial")
    [r] = [r for r in out if r.thread]
    return core.thread_created(G, r.thread, thread)


def level(core, player, n):
    ch = core.store.character_of(G, player)
    core.store.update_character(G, player, lambda now: ch.__class__.from_dict({**now.to_dict(), "level": n}))


def spec(monster, count):
    squares = ["H4", "H5", "H6"][:count]
    return {"size": [10, 8], "terrain": [], "light": "bright", "surprise": "none", "reason": "Trouble!",
            "enemies": [{"monster": monster, "count": count, "squares": squares}], "party_start": ["B4", "B5"]}


def fight(core, monster, count, players=(P1,), name="Kaito's Tale"):
    return start_fight(core.srd, core.store, G, name, spec(monster, count), random.Random(1), core.clock(),
                       players=set(players))


# --- the way in --------------------------------------------------------------------------------------
def test_one_command_begins_it(core):
    out = begin(core)
    assert all(r.channel == "t1" for r in out)
    assert f"<@{P1}>" in out[0].text and "/party invite" in said(out) and "Session started" in said(out)
    assert "🌸" in said(out)                                     # their Senpai
    party = party_of(core.store, G, P1)
    assert party["name"] == "Kaito's Tale" and party["thread"] == "t1" and party["senpai"]
    assert "Rain on the road." in said(core.tick([G]))


def test_it_picks_up_where_it_was(core):
    begin(core)
    core.command(G, P1, "session_end")
    out = core.command(G, P1, "tutorial")
    assert "Session started" in said(out) and "<#t1>" in said(out) and not any(r.thread for r in out)


def test_already_running(core):
    begin(core)
    [r] = core.command(G, P1, "tutorial")
    assert r.ephemeral and "<#t1>" in r.text


def test_pressing_twice_makes_one_thread(core, clock):
    core.command(G, P1, "tutorial")
    [again] = core.command(G, P1, "tutorial")
    assert again.ephemeral and not again.thread
    clock.now += 60                                             # the thread never came: try again
    assert any(r.thread == "Kaito's Tale" for r in core.command(G, P1, "tutorial"))


def test_an_ordinary_party_thread_begins_nothing(core):
    core.command(G, P1, "party_create", name="Lanterns")
    assert core.thread_created(G, "Lanterns", "t1") == [] and core.store.load_session(G, "Lanterns") is None


def test_a_party_of_one_made_by_hand_is_used(core):
    core.command(G, P1, "party_create", name="Lanterns")
    core.thread_created(G, "Lanterns", "t9")
    assert "Session started for Lanterns" in said(core.command(G, P1, "tutorial"))


def test_a_name_that_is_taken(core):
    core.command(G, P2, "party_create", name="Kaito's Tale")
    [r] = [r for r in core.command(G, P1, "tutorial") if r.thread]
    assert r.thread == "Kaito's Tale 2"


def test_who_cant(core):
    assert "/reincarnate" in said(core.command(G, "999", "tutorial"))
    change_profile(core.store, G, "Kaito", lambda p: p.update(graduated=True))
    assert "/quest board" in said(core.command(G, P1, "tutorial")) and party_of(core.store, G, P1) is None
    core.command(G, P2, "party_create", name="Lanterns")
    core.command(G, P2, "party_invite", invitee=P1)
    core.command(G, P1, "party_join", name="Lanterns")
    assert "Lanterns" in said(core.command(G, P2, "tutorial"))
    assert core.store.load_session(G, "Lanterns") is None


def test_a_graduate_needs_company(core):
    begin(core)
    core.command(G, P1, "session_end")
    change_profile(core.store, G, "Kaito", lambda p: p.update(graduated=True))
    assert "2 or more" in said(core.command(G, P1, "session_start"))


def test_a_friend_joins_and_leaves(core):
    begin(core)
    core.command(G, P1, "session_end")
    core.command(G, P1, "party_invite", invitee=P2)
    core.command(G, P2, "party_join", name="Kaito's Tale")
    assert "1 of 2 here" in said(core.command(G, P1, "session_start"))
    core.command(G, P2, "party_leave")
    assert "Session started" in said(core.command(G, P1, "tutorial"))


# --- the choice in the White Void ---------------------------------------------------------------------
def _press(core, choice, player=P1, by=None):
    return core.button(G, by or player, f"isekai:solo:{G}:{player}:{choice}:v1")


def test_the_buttons(core):
    out = _press(core, "alone")
    assert out[0].edit and not out[0].buttons and not any(r.archive for r in out)
    [r] = [r for r in out if r.thread]
    *there, bye = core.thread_created(G, r.thread, "t1")
    assert all(x.channel == "t1" for x in there)
    assert bye.channel == "v1" and bye.archive and "<#t1>" in bye.text


def test_find_a_party(core):
    edit, bye = _press(core, "party")
    assert edit.edit and bye.channel == "v1" and bye.archive
    assert "#party-finder" in bye.text and "/tutorial" in bye.text and party_of(core.store, G, P1) is None


def test_someone_elses_button(core):
    [r] = _press(core, "alone", by=P2)
    assert r.ephemeral and party_of(core.store, G, P2) is None
    [r] = core.button(G, P1, "isekai:solo:7:oops")
    assert r.ephemeral


def test_a_press_that_cant_be_done_keeps_the_buttons(core):
    core.command(G, P1, "party_create", name="Lanterns")
    core.command(G, P1, "party_invite", invitee=P2)
    core.command(G, P2, "party_join", name="Lanterns")
    [r] = _press(core, "alone")
    assert r.ephemeral and not r.edit


# --- fights -------------------------------------------------------------------------------------------
def test_level_1_faces_one(core):
    begin(core)
    with pytest.raises(FightError, match="one enemy"):
        fight(core, "Goblin Minion", 2)
    assert fight(core, "Goblin Warrior", 1).kind == "tutorial"


def test_two_weak_ones_from_level_2(core):
    begin(core)
    level(core, P1, 2)
    with pytest.raises(FightError, match="50 XP"):
        fight(core, "Goblin Warrior", 2)
    with pytest.raises(FightError, match="two"):
        fight(core, "Rat", 3)
    assert fight(core, "Goblin Minion", 2)


def test_two_players_are_no_longer_alone(core):
    begin(core)
    core.command(G, P1, "party_invite", invitee=P2)
    core.command(G, P2, "party_join", name="Kaito's Tale")
    assert fight(core, "Goblin Minion", 3, players=(P1, P2))


# --- what the DM is told ------------------------------------------------------------------------------
def test_the_dm_knows(core):
    begin(core)
    core.tick([G])
    told = core.dm.client.requests[-1].messages[0]["content"]
    assert "## One player" in told and "one enemy at a time" in told and "two characters" in told
    core.command(G, P1, "party_invite", invitee=P2)
    core.command(G, P2, "party_join", name="Kaito's Tale")
    core.dm.opening(G, "Kaito's Tale")
    assert "## One player" not in core.dm.client.requests[-1].messages[0]["content"]


def test_a_graduate_isnt_in_the_tutorial(core):
    begin(core)
    change_profile(core.store, G, "Kaito", lambda p: p.update(graduated=True))
    core.tick([G])
    assert "## One player" not in core.dm.client.requests[-1].messages[0]["content"]
