"""Unique Gifts that answer hits, misses, falls and allies in trouble (Plan 11d, Task 5)."""
from dataclasses import replace

import pytest
from helpers import next_turn_of
from trickkit import holder, no_board, on_board

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import apply_damage, heal
from isekai_dm.gifts.library import find
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.gift_uses import gift_uses_left

pytestmark = pytest.mark.usefixtures("no_feats")
KATANA, SCIMITAR = "Katana", "Scimitar"


def rolls(enc, *n):
    enc.rng = FixedRng([*n, *[3] * 60])


def struck_by(enc, target, *n, who="goblin-1", weapon=SCIMITAR):
    """`who`'s next turn: one attack on `target` with these rolls."""
    next_turn_of(enc, who)
    rolls(enc, *n)
    return enc.attack(enc._srd, target, weapon)


@pytest.fixture(autouse=True)
def _srd_on_encounter(srd, monkeypatch):
    from isekai_dm.combat.encounter import Encounter
    monkeypatch.setattr(Encounter, "_srd", srd, raising=False)


# --- the holder's attacks --------------------------------------------------------------------------------------
def test_old_grudge(srd, mira):
    enc, me, _ = on_board(srd, mira, "Old Grudge")
    me.hp = me.max_hp = 90
    struck_by(enc, me.id, 19)
    next_turn_of(enc, me.id)
    rolls(enc, 15)
    a = enc.attack(srd, "goblin-1", KATANA)
    assert ("Old Grudge", 3, "slashing") in a.extra and enc._trick_left(me, find("Old Grudge")) == 0
    enc.turns[me.id].action = True
    rolls(enc, 15)
    assert not enc.attack(srd, "goblin-1", KATANA).extra


def test_knuckle_rhyme(srd, mira):
    enc, me, _ = on_board(srd, mira, "Knuckle Rhyme")
    for n in (1, 2, 3, 3):
        enc.turns[me.id].action = True
        rolls(enc, 1)
        enc.attack(srd, "goblin-1", KATANA)
        assert enc.rhymes[me.id] == n
    enc.turns[me.id].action = True
    rolls(enc, 15)
    assert ("Knuckle Rhyme", 3, "slashing") in enc.attack(srd, "goblin-1", KATANA).extra and not enc.rhymes[me.id]


def test_lucky_thirteen(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Lucky Thirteen", level=3)
    gobs[0].ac = 40
    for n, lands in ((13, True), (12, True), (11, False), (19, False)):
        enc.turns[me.id].action = True
        rolls(enc, n)
        a = enc.attack(srd, "goblin-1", KATANA)
        assert a.hit is lands and not a.critical


def test_short_fuse(srd, mira):
    enc, me, _ = on_board(srd, mira, "Short Fuse", level=3)
    me.hp = me.max_hp = 90
    struck_by(enc, me.id, 20)
    next_turn_of(enc, me.id)
    rolls(enc, 15, 15)
    a = enc.attack(srd, "goblin-1", KATANA)
    assert a.roll.mode is RollMode.ADVANTAGE and ("Short Fuse", 2, "slashing") in a.extra and not enc.fuses


def test_borrowed_shade(srd, mira):
    enc, me, _ = on_board(srd, mira, "Borrowed Shade", g1="F5", g2="H5")
    a = struck_by(enc, me.id, 15, 4, who="goblin-2", weapon="Shortbow")
    assert a.roll.mode is RollMode.DISADVANTAGE and enc._trick_left(me, find("Borrowed Shade")) == 0


def test_bitter_aftertaste(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Bitter Aftertaste")
    me.hp = 1
    struck_by(enc, me.id, 19)
    assert me.down and "poisoned" in gobs[0].conditions
    enc.end_turn()
    assert "poisoned" in gobs[0].conditions
    next_turn_of(enc, "goblin-1")
    enc.end_turn()
    assert "poisoned" not in gobs[0].conditions


def test_grave_dirt(srd, mira):
    enc, _, gobs = on_board(srd, mira, "Grave Dirt")
    gobs[0].hp = 1
    rolls(enc, 15, 3, 2)
    a = enc.attack(srd, "goblin-1", KATANA)
    assert gobs[0].dead and "frightened" in gobs[1].conditions and any("Grave Dirt" in n for n in a.notes)


def test_second_glance(srd, mira):
    enc, me, _ = on_board(srd, mira, "Second Glance")
    rolls(enc, 2, 15)
    a = enc.attack(srd, "goblin-1", KATANA, gift=True)
    assert a.hit and a.roll.natural == 15 and gift_uses_left(me.character) == 1
    enc.turns[me.id].action = True
    rolls(enc, 15)
    a = enc.attack(srd, "goblin-1", KATANA, gift=True)
    assert a.hit and gift_uses_left(me.character) == 1 and any("wasn't needed" in n for n in a.notes)


def test_long_eye(srd, fen):
    enc, me, _ = on_board(srd, fen, "Long Eye", start=["A1"], g1="F1", g2="L12")
    enc._attack_shape = lambda *a: (True, 5, (10, 100))
    rolls(enc, 15)
    a = enc.attack(srd, "goblin-1", me.character.weapons[0], gift=True)
    assert a.roll.mode is RollMode.NORMAL and gift_uses_left(me.character) == 1


def test_hollow_point(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Hollow Point")
    gobs[0].resistances = frozenset({"slashing"})
    rolls(enc, 15, 5)
    a = enc.attack(srd, "goblin-1", KATANA, gift=True)
    assert a.damage.taken == a.damage.raw and gift_uses_left(me.character) == 1


def test_delayed_thunder(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Delayed Thunder")
    rolls(enc, 15, 5)
    a = enc.attack(srd, "goblin-1", KATANA, gift=True)
    assert a.hit and gobs[0].hp == 60 and gift_uses_left(me.character) == 0
    next_turn_of(enc, "goblin-1")
    enc.end_turn()
    assert gobs[0].hp == 60 - (5 + 3) - 6 and any("Delayed Thunder" in n for n in enc.end_turn_notes)


def test_after_a_hit(srd, mira, kaito):
    enc, _, gobs = on_board(srd, mira, "Ricochet", g1="F5", g2="G5")
    with pytest.raises(ActionError, match="needs a hit"):
        enc.use_gift(srd)
    rolls(enc, 15, 5)
    a = enc.attack(srd, "goblin-1", KATANA)
    enc.use_gift(srd)
    assert gobs[1].hp == 60 - a.damage.taken // 2
    enc, _, gobs = on_board(srd, mira, "Butterfingers")
    rolls(enc, 15, 5, 2)
    enc.attack(srd, "goblin-1", KATANA)
    enc.use_gift(srd)
    assert struck_by(enc, "Mira", 12, 12).roll.mode is RollMode.DISADVANTAGE
    enc.turns["goblin-1"].action = True
    assert enc.attack(srd, "Mira", SCIMITAR).roll.mode is RollMode.NORMAL
    enc, _, _ = on_board(srd, mira, "Hunter's Echo", allies=[kaito], g1="F6")
    rolls(enc, 15, 5)
    enc.attack(srd, "goblin-1", KATANA)
    enc.use_gift(srd)
    next_turn_of(enc, "Kaito")
    rolls(enc, 12, 12)
    assert enc.attack(srd, "goblin-1", KATANA).roll.mode is RollMode.ADVANTAGE
    assert not enc.lasting_gifts


def test_a_foe_that_fell_or_was_never_there_costs_nothing(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Butterfingers")
    gobs[0].hp = 1
    rolls(enc, 15, 5)
    enc.attack(srd, "goblin-1", KATANA)
    with pytest.raises(ActionError, match="already down"):
        enc.use_gift(srd)
    assert gift_uses_left(me.character) == 2


# --- the holder is hurt -------------------------------------------------------------------------------------------
def test_cowards_door(srd, mira):
    enc, me, _ = on_board(srd, mira, "Coward's Door")
    me.hp = me.max_hp = 90
    a = struck_by(enc, me.id, 19)
    assert enc.board.distance_between(me.id, "goblin-1") >= 15 and any("Coward's Door" in n for n in a.notes)


def test_mirror_wound(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Mirror Wound")
    me.hp = me.max_hp = 90
    a = struck_by(enc, me.id, 20, 4, 5)
    assert a.hit and not a.critical and gobs[0].hp == 55
    assert not enc.turns[me.id].reaction and gift_uses_left(me.character) == 0


def test_mirror_wound_against_mirror_wound_ends(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Mirror Wound", allies=[holder(kaito, "Mirror Wound")])
    foe = enc.combatants["Kaito"]
    foe.side = "enemy"
    foe.hp = foe.max_hp = me.hp = me.max_hp = 90
    rolls(enc, 20)
    a = enc.attack(srd, "Kaito", KATANA)
    assert not a.critical and me.hp < 90 and gift_uses_left(me.character) == 1


def test_last_word(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Last Word")
    me.hp = 1
    struck_by(enc, me.id, 19, 3, 15, 5)
    assert me.down and me.hp == 0 and "unconscious" in me.conditions and gobs[0].hp < 60
    assert gift_uses_left(me.character) == 0


def test_not_yet(srd, mira):
    enc, me, _ = on_board(srd, mira, "Not Yet")
    me.hp = 1
    struck_by(enc, me.id, 19)
    assert me.conscious and me.exhaustion == 1
    enc.turns["goblin-1"].action = True
    rolls(enc, 19)
    enc.attack(srd, me.id, SCIMITAR)
    assert me.conscious and me.hp == 1                       # nothing drops them before their time
    next_turn_of(enc, me.id)
    enc.end_turn()
    assert me.down and me.hp == 0


def test_not_yet_healed_in_time(srd, mira):
    enc, me, _ = on_board(srd, mira, "Not Yet")
    apply_damage(me, me.hp, "slashing")
    enc._on_the_brink(me)
    heal(me, 4)
    enc.end_turn()
    enc.end_turn()
    next_turn_of(enc, me.id)
    enc.end_turn()
    assert me.conscious and me.hp == 5


def test_not_yet_with_a_nonlethal_knockout(srd, mira):
    enc, me, _ = no_board(srd, mira, "Not Yet")
    enc.nonlethal = True
    me.hp = 1
    enc.after_damage(me.id, apply_damage(me, 5, "slashing", nonlethal=True))
    assert me.conscious and not me.knocked_out


# --- allies ----------------------------------------------------------------------------------------------------------
def test_loaned_courage(srd, kaito, mira):
    enc, me, _ = on_board(srd, mira, "Loaned Courage", allies=[kaito])
    ally = enc.combatants["Kaito"]
    ally.save_bonuses["str"], me.save_bonuses["str"] = 0, 5
    assert combatant_save(ally, "str", 15, FixedRng([12])).success
    assert gift_uses_left(me.character) == 1 and not enc.turns[me.id].reaction
    enc.turns[me.id].reaction = True
    assert not combatant_save(ally, "str", 15, FixedRng([2])).success          # it wouldn't have helped
    assert gift_uses_left(me.character) == 1


def test_debt_of_ash(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Debt of Ash", allies=[kaito], g1="F6")
    ally = enc.combatants["Kaito"]
    me.hp = me.max_hp = 50
    ally.hp, ally.max_hp = 5, 50
    apply_damage(ally, 8, "slashing")
    assert ally.hp == 1 and me.hp == 46 and enc.ash[me.id] == 4
    rolls(enc, 15)
    enc.move(srd, "F5", confirm=True)
    a = enc.attack(srd, "goblin-1", KATANA)
    assert ("Debt of Ash", 4, "slashing") in a.extra and me.id not in enc.ash


def test_debt_of_ash_waits_until_it_matters(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Debt of Ash", allies=[kaito])
    ally = enc.combatants["Kaito"]
    ally.hp = ally.max_hp = 50
    apply_damage(ally, 8, "slashing")
    assert ally.hp == 42 and gift_uses_left(me.character) == 1


def test_traded_fate(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Traded Fate", allies=[kaito], g1="F6")
    me.last_d20 = 2
    hp = enc.combatants["Kaito"].hp
    a = struck_by(enc, "Kaito", 20)
    assert not a.hit and enc.combatants["Kaito"].hp == hp and gift_uses_left(me.character) == 1
    assert not enc.turns[me.id].reaction
    enc.turns[me.id].reaction, me.last_d20 = True, 19
    enc.turns["goblin-1"].action = True
    rolls(enc, 18)
    assert enc.attack(srd, "Kaito", SCIMITAR).hit and gift_uses_left(me.character) == 1


def test_returning_tide_never_helps_its_holder(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Returning Tide", allies=[kaito])
    ally = enc.combatants["Kaito"]
    lines = enc.after_damage("Kaito", apply_damage(ally, ally.hp, "slashing"))
    assert ally.conscious and ally.hp == min(ally.max_hp, 3 + 3 + 2) and any("Returning Tide" in n for n in lines)
    assert me.exhaustion >= 1
    enc, me, _ = on_board(srd, mira, "Returning Tide", allies=[kaito])
    enc.after_damage(me.id, apply_damage(me, me.hp, "slashing"))
    assert me.down and gift_uses_left(me.character) == 1


# --- one answer each, and the switch ------------------------------------------------------------------------------------
def test_one_reaction_answers_an_attack_and_the_gift_goes_first(srd, kaito):
    enc, me, _ = on_board(srd, replace(kaito, level=5), "Mirror Wound")
    me.hp = me.max_hp = 90
    next_turn_of(enc, "goblin-1")
    rolls(enc, 20)
    a = enc.attack(srd, me.id, SCIMITAR, uncanny_dodge=True)
    assert not a.critical and not any("Uncanny" in n for n in a.notes)


def test_switched_off(srd, mira):
    enc, me, _ = on_board(srd, mira, "Not Yet")
    enc.auto_reactions = {me.id: ["gift"]}
    enc.after_damage(me.id, apply_damage(me, me.hp, "slashing"))
    assert me.down and gift_uses_left(me.character) == 1


def test_a_second_holder_answers_the_next_one(srd, mira, kaito, goro):
    enc, me, _ = on_board(srd, mira, "Returning Tide", allies=[holder(kaito, "Returning Tide"), goro])
    third = enc.combatants[goro.name]
    for used in (me, enc.combatants["Kaito"]):
        enc.after_damage(third.id, apply_damage(third, third.hp, "slashing"))
        assert third.conscious and gift_uses_left(used.character) == 0
    enc.after_damage(third.id, apply_damage(third, third.hp, "slashing"))
    assert third.down


def test_frightened_by_two_things_stays_simple(srd, mira):
    enc, _, gobs = on_board(srd, mira, "Grave Dirt")
    add_condition(gobs[1], "frightened")
    gobs[0].hp = 1
    rolls(enc, 15)
    enc.attack(srd, "goblin-1", KATANA)
    assert enc._trick_left(enc.combatants["Mira"], find("Grave Dirt")) == 1


def test_what_follows_a_fall_reads_after_it(srd, mira, kaito):
    from isekai_dm.combat.tactics import attack_text
    enc, _, _ = on_board(srd, mira, "Returning Tide", allies=[kaito], g1="F6")
    enc.combatants["Kaito"].hp = 1
    lines = "\n".join(attack_text(enc, struck_by(enc, "Kaito", 19)))
    assert lines.index("falls unconscious") < lines.index("🌀 Returning Tide")


def test_mirror_wounds_price_is_never_what_fells_you(srd, goro):
    enc, me, _ = on_board(srd, goro, "Mirror Wound")
    me.hp = 8                                               # a blow of 6 leaves 2; then the price, never below 1
    a = struck_by(enc, me.id, 20, 4, 5)
    assert me.conscious and me.hp == 1 and not a.critical
    text = "\n".join(a.notes)
    assert text.index("becomes an ordinary one") < text.index("loses")
