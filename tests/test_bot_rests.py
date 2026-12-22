"""Rests in Discord (Plan 11, Task 1)."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.profiles import load_profile
from isekai_dm.bot.rests import LONG_REST, party_rest, rest_refusal
from isekai_dm.bot.sessions import start_session
from isekai_dm.bot.store import SqliteStore
from isekai_dm.rules.features import max_uses
from isekai_dm.srd import load_srd

SRD = load_srd()


@pytest.fixture
def store():
    s, rng = SqliteStore(), random.Random(1)
    for p, name in (("u1", "rin"), ("u2", "kaito"), ("u3", "mira")):
        take_pregen(SRD, s, "g", p, name, rng)
    create_party(s, "g", "u1", "Lanterns")
    for p in ("u2", "u3"):
        invite(s, "g", "u1", p)
        join(s, "g", p, "Lanterns")
    from isekai_dm.bot.sessions import here
    here(s, "g", "u2", 5.0)
    return s


def change(store, player, **kw):
    store.save_character("g", player, replace(store.character_of("g", player), **kw))


def core_of(store):
    return BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=None, primer="")


def learned(store, name):
    return "resting" in load_profile(store, "g", name)["learned"]


def test_a_new_session_brings_a_long_rest(store):
    change(store, "u1", slots_expended={1: 2}, current_hp=1)
    [r] = core_of(store).command("g", "u1", "session_start")
    rin = store.character_of("g", "u1")
    assert LONG_REST in r.text and rin.slots_expended == {} and rin.current_hp == rin.max_hp
    assert learned(store, "Rin") and not learned(store, "Kaito")


def test_a_fresh_party_hears_nothing_about_rest(store):
    [r] = core_of(store).command("g", "u1", "session_start")
    assert "Rest" not in r.text


def test_no_rest_while_a_fight_waits(store):
    from isekai_dm.bot.rests import rest_between_sessions
    change(store, "u1", slots_expended={1: 2})
    store.save_fight("g", "Lanterns", {"format": 0})
    assert rest_between_sessions(store, "g", "Lanterns") == []
    assert store.character_of("g", "u1").slots_expended == {1: 2}


def test_a_short_rest(store):
    start_session(store, "g", "u1", 5.0)
    kaito = store.character_of("g", "u2")
    change(store, "u2", current_hp=1)                       # Mira, away from the session, rests too
    change(store, "u3", resources_spent={"second-wind": 1})
    [line] = party_rest(SRD, store, "g", "Lanterns", "short", random.Random(3))
    after = store.character_of("g", "u2")
    assert after.hit_dice_spent == 1 and after.current_hp > 1
    assert line.startswith("🏕️ Short Rest: Rin is unhurt; ") and f"Kaito +{after.current_hp - 1} HP (1 die)" in line
    assert "Mira is unhurt [Second Wind: 1 use restored]." in line
    assert not store.character_of("g", "u3").resources_spent
    change(store, "u2", current_hp=1, hit_dice_spent=1)
    assert "Kaito has no Hit Point Dice left" in party_rest(SRD, store, "g", "Lanterns", "short", random.Random(3))[0]
    change(store, "u2", current_hp=kaito.max_hp - 1, hit_dice_spent=0)     # a scratch isn't worth a die
    assert "Kaito saves their Hit Point Dice" in party_rest(SRD, store, "g", "Lanterns", "short", random.Random(3))[0]
    assert learned(store, "Mira")


def test_arcane_recovery_comes_with_a_short_rest(store):
    start_session(store, "g", "u1", 5.0)
    change(store, "u1", slots_expended={1: 2})
    [line] = party_rest(SRD, store, "g", "Lanterns", "short", random.Random(3))
    rin = store.character_of("g", "u1")
    assert "[Arcane Recovery: 1 level 1 slot]" in line and rin.slots_expended == {1: 1}
    party_rest(SRD, store, "g", "Lanterns", "short", random.Random(3))
    assert store.character_of("g", "u1").slots_expended == {1: 1}          # once per Long Rest
    assert max_uses(SRD, rin)["arcane-recovery"] == 1


def test_the_limits(store):
    assert "during a session" in rest_refusal(store, "g", "Lanterns", "short")
    start_session(store, "g", "u1", 5.0)
    for kind, most in (("short", 2), ("long", 1)):
        for _ in range(most):
            assert rest_refusal(store, "g", "Lanterns", kind) is None
            party_rest(SRD, store, "g", "Lanterns", kind, random.Random(1))
        assert "already had" in rest_refusal(store, "g", "Lanterns", kind)
    assert "short or long" in rest_refusal(store, "g", "Lanterns", "nap")


def test_no_rest_in_a_fight(store):
    start_session(store, "g", "u1", 5.0)
    store.save_fight("g", "Lanterns", {"format": 0})
    assert rest_refusal(store, "g", "Lanterns", "short") == "Not during a fight."


def test_the_fallen_dont_rest(store):
    start_session(store, "g", "u1", 5.0)
    change(store, "u2", dead=True, current_hp=0)
    [line] = party_rest(SRD, store, "g", "Lanterns", "short", random.Random(1))
    assert "Kaito" not in line and store.character_of("g", "u2").dead
