"""Gifts in fights (Tasks 7 and 8). `[3] * n` fits any die, for rolls a test doesn't care about."""
import random
from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save, from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.gifts.library import find, load_library
from isekai_dm.gifts.parts import THEMES, TRIGGERS
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.gift_uses import gift_uses_left

pytestmark = pytest.mark.usefixtures("no_feats")


def _gift(test=lambda g: True, **parts):
    return next(g for g in load_library().gifts if all(getattr(g, k) == v for k, v in parts.items()) and test(g))


def _with(ch, g):
    return replace(ch, gift_id=(find(g) if isinstance(g, str) else g).id)


# --- Task 7: standing drawbacks --------------------------------------------------------------

def test_weak_type_save_has_disadvantage(srd, wizard1, mira):
    frosty = _gift(lambda g: THEMES[g.theme].opposite == "fire", drawback="weak-type")
    enc, _, _ = fight(srd, wizard1, [3] * 20, allies=[_with(mira, frosty)])
    result = enc.cast(srd, "burning-hands", targets=["Mira"])
    save = result.outcomes[0].save
    assert save.roll.mode is RollMode.DISADVANTAGE
    assert any("Gift" in r for r in save.reasons)
    plain, _, _ = fight(srd, wizard1, [3] * 20, allies=[mira])
    assert plain.cast(srd, "burning-hands", targets=["Mira"]).outcomes[0].save.roll.mode is RollMode.NORMAL


def test_other_b_drawbacks_standing(srd, mira):
    base = from_character(srd, mira)
    weak = _gift(drawback="weak-ability", theme="wind")             # Strength saves
    c = from_character(srd, _with(mira, weak))
    assert combatant_save(c, "str", 10, FixedRng([18, 4])).roll.mode is RollMode.DISADVANTAGE
    assert combatant_save(c, "dex", 10, FixedRng([4])).roll.mode is RollMode.NORMAL
    assert from_character(srd, _with(mira, _gift(drawback="slow"))).speed == base.speed - 5
    assert from_character(srd, _with(mira, _gift(drawback="thin-guard"))).ac == base.ac - 1
    slow = from_character(srd, _with(mira, _gift(drawback="slow-start")))
    gob = from_monster(srd, "goblin-warrior", combatant_id="goblin-1")
    enc = Encounter([slow, gob], FixedRng([18, 4, 10]))
    assert enc.initiative["Mira"] == 4 + slow.initiative_bonus


# --- Task 7: on-hit and Bonus Action Gifts -------------------------------------------------------

def test_on_hit_gift(srd, mira):
    enc, hero, gobs = fight(srd, _with(mira, "Ember Veins"), [15, 5, 3, 4])
    gobs[0].max_hp = gobs[0].hp = 50
    with pytest.raises(ActionError, match="needs a hit"):
        enc.use_gift(srd)
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)        # 5 + 3 = 8
    note = enc.use_gift(srd)                                                   # 2d6 = 3 + 4
    assert note.startswith("🌀 Ember Veins: +7 fire damage to Goblin Warrior.")
    assert "💡 Gifts are this world's house rules" in note
    assert gobs[0].hp == 50 - 8 - 7
    assert gift_uses_left(hero.character) == 1
    with pytest.raises(ActionError, match="once per turn"):
        enc.use_gift(srd)
    next_turn_of(enc, "Mira")
    enc.rng = FixedRng([15, 5, 3, 4, 15, 5])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert "💡" not in enc.use_gift(srd)                                        # the tip comes once a fight
    assert gift_uses_left(hero.character) == 0
    next_turn_of(enc, "Mira")
    enc.rng = FixedRng([15, 5])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    with pytest.raises(ActionError, match="no uses left until a Long Rest"):
        enc.use_gift(srd)


def test_bonus_action_gift(srd, mira):
    healer = _gift(effect="heal", trigger="bonus-pb", rank="B")
    enc, hero, _ = fight(srd, _with(mira, healer), [3] * 10, hp=2)
    note = enc.use_gift(srd)
    assert note.startswith(f"🌀 {healer.name}: Mira regains ")
    assert hero.hp > 2 and not enc.turns["Mira"].bonus_action
    left = gift_uses_left(hero.character)
    with pytest.raises(ActionError, match="bonus action"):
        enc.use_gift(srd)
    assert gift_uses_left(hero.character) == left
    mover = _gift(effect="move", magnitude=3)
    enc, hero, _ = fight(srd, _with(mira, mover), [3] * 10)
    before = enc.turns["Mira"].movement
    enc.use_gift(srd)
    assert enc.turns["Mira"].movement == before + hero.speed and enc.turns["Mira"].disengaged


def test_wrong_kind_of_gift_refused(srd, mira):
    enc, _hero, _ = fight(srd, _with(mira, "Second Heartbeat"), [3] * 4)
    with pytest.raises(ActionError, match="fires by itself"):
        enc.use_gift(srd)
    enc, _hero, _ = fight(srd, mira, [3] * 4)
    with pytest.raises(ActionError, match="has no Gift"):
        enc.use_gift(srd)


# --- Task 7: C drawbacks and senses -----------------------------------------------------------

def test_c_drawback_next_check(srd, mira):
    quirk = _gift(rank="C", drawback="next-check", effect="temp-hp")
    enc, hero, _ = fight(srd, _with(mira, quirk), [3] * 30)
    note = enc.use_gift(srd)
    assert "Drawback: Mira's next ability check has Disadvantage." in note
    first = enc._skill_check(srd, hero, "wis", "perception", 10)
    assert first.roll.mode is RollMode.DISADVANTAGE
    assert enc._skill_check(srd, hero, "wis", "perception", 10).roll.mode is RollMode.NORMAL


def test_c_drawback_next_attack(srd, mira):
    quirk = _gift(rank="C", drawback="next-attack", effect="temp-hp")
    enc, _hero, _ = fight(srd, _with(mira, quirk), [3] * 30)
    enc.use_gift(srd)
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.context.mode is RollMode.DISADVANTAGE
    assert any("Gift" in r for r in a.context.reasons)


def test_c_drawback_no_hide_and_slowed(srd, kaito):
    glow = _gift(rank="C", drawback="no-hide", trigger="bonus-long")
    enc, hero, _ = fight(srd, _with(kaito, glow), [3] * 30)
    enc.use_gift(srd)
    with pytest.raises(ActionError, match="glows"):
        enc.hide(srd, concealed=True)
    slow = _gift(lambda g: g.effect in ("heal", "temp-hp"), rank="C", drawback="slowed")
    enc, hero, _ = fight(srd, _with(kaito, slow), [3] * 60)
    before = enc.turns["Kaito"].movement
    enc.use_gift(srd)
    assert enc.turns["Kaito"].movement == max(0, before - 10)
    next_turn_of(enc, "Kaito")
    assert enc.turns["Kaito"].movement == hero.speed - 10
    next_turn_of(enc, "Kaito")
    assert enc.turns["Kaito"].movement == hero.speed


def test_sense_gift_in_checks(srd, mira):
    enc, hero, _ = fight(srd, _with(mira, "Hound's Nose"), [3] * 30)
    tracked = enc._skill_check(srd, hero, "wis", "survival", 10)
    assert tracked.roll.mode is RollMode.ADVANTAGE
    assert any("Hound's Nose" in n for n in tracked.notes)
    assert enc._skill_check(srd, hero, "wis", "perception", 10).roll.mode is RollMode.DISADVANTAGE
    assert enc._skill_check(srd, hero, "wis", "perception", 10).roll.mode is RollMode.NORMAL


def test_giftless_fight_unchanged(srd, mira):
    enc, _hero, _ = fight(srd, mira, [15, 5])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.hit and not any("Gift" in n for n in a.notes)
    assert random  # keep the import for Task 8 tests


# --- Task 8: reactions ------------------------------------------------------------------------

def _goblin_turn(enc):
    next_turn_of(enc, "goblin-1")


def test_stillwater_eye_makes_hit_miss(srd, mira):
    enc, hero, _ = fight(srd, _with(mira, "Stillwater Eye"), [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([15, 3])                         # 15 + 4 = 19 vs AC 18: would hit; drawback d20 = 3
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert not a.hit and a.damage is None
    text = "\n".join(a.notes)
    assert "🌀 Stillwater Eye: the attack misses Mira." in text
    assert "Mira is Blinded until the start of their next turn" in text
    assert "blinded" in hero.conditions and not enc.turns["Mira"].reaction
    assert gift_uses_left(hero.character) == 1
    next_turn_of(enc, "Mira")
    assert "blinded" not in hero.conditions


def test_reaction_gift_spends_nothing_unless_it_fires(srd, mira):
    enc, hero, _ = fight(srd, _with(mira, "Stillwater Eye"), [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([2])                              # a miss anyway
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert not a.hit and enc.turns["Mira"].reaction and gift_uses_left(hero.character) == 2
    enc.turns["goblin-1"].action = True
    enc.rng = FixedRng([20, 3, 3])                       # a natural 20 still hits
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert a.hit and enc.turns["Mira"].reaction and gift_uses_left(hero.character) == 2
    enc.turns["goblin-1"].action = True
    enc.turns["Mira"].reaction = False
    with pytest.raises(ActionError, match="reaction"):
        enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    enc2, _, _ = fight(srd, _with(mira, "Ember Veins"), [3] * 40)
    _goblin_turn(enc2)
    with pytest.raises(ActionError, match="isn't a Reaction"):
        enc2.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)


def test_ac_ward_can_still_be_beaten(srd, mira):
    ward = _gift(effect="ward", magnitude=1, trigger="attacked-long")      # +2 AC
    enc, hero, _ = fight(srd, _with(mira, ward), [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([19, 3, 3, 3])                    # 19 + 4 = 23: still hits AC 20
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert a.hit and not enc.turns["Mira"].reaction and gift_uses_left(hero.character) == 0


def test_when_hit_reduction_and_riposte(srd, mira):
    skin = _gift(effect="reduce", magnitude=1, trigger="hurt-long")       # reduce by 1d10
    enc, hero, _ = fight(srd, _with(mira, skin), [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([18, 5, 4] + [3] * 5)              # hit, 1d6 + 2 = 7, reduced by 4
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert a.damage.taken == 3 and hero.hp == hero.max_hp - 3
    assert any(f"🌀 {skin.name}: reduces the damage by 4" in n for n in a.notes)
    thorns = _gift(effect="riposte", magnitude=2, trigger="hurt-pb")      # 2d6 back
    enc, hero, gobs = fight(srd, _with(mira, thorns), [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([18, 1, 2, 2] + [3] * 5)           # hit for 3; riposte 2 + 2
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    damage_type = THEMES[thorns.theme].damage
    assert any(f"🌀 {thorns.name}: 4 {damage_type} damage to Goblin Warrior" in n for n in a.notes)
    assert gobs[0].hp < gobs[0].max_hp


# --- Task 8: the last stand -------------------------------------------------------------------

def test_second_heartbeat(srd, mira):
    enc, hero, _ = fight(srd, _with(mira, "Second Heartbeat"), [3] * 40, hp=3)
    _goblin_turn(enc)
    enc.rng = FixedRng([18, 6] + [3] * 5)                 # 6 + 2 = 8 damage
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False)
    assert hero.hp == 1 and hero.conscious and "prone" not in hero.conditions
    assert hero.exhaustion == 1
    text = "\n".join(a.notes)
    assert "🌀 Second Heartbeat: Mira drops to 1 HP instead of 0." in text
    assert "Mira gains a level of Exhaustion (now 1)" in text
    enc.turns["goblin-1"].action = True
    enc.rng = FixedRng([18, 6] + [3] * 5)
    enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False)
    assert hero.hp == 0 and not hero.conscious                 # out of uses: Mira falls


def test_second_heartbeat_not_when_killed_outright(srd, mira):
    enc, hero, _ = fight(srd, _with(mira, "Second Heartbeat"), [3] * 40, hp=1)
    hero.max_hp = 5
    _goblin_turn(enc)
    enc.rng = FixedRng([18, 6] + [3] * 5)                 # 8 damage: 7 past 0 >= max HP 5
    enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False)
    assert hero.dead and gift_uses_left(hero.character) == 1


# --- Task 8: A and S drawbacks, and the quest ----------------------------------------------------------

def _bonus_gift(rank, drawback):
    return _gift(lambda g: TRIGGERS[g.trigger].when == "bonus", rank=rank, drawback=drawback)


def test_a_drawbacks(srd, mira):
    price = _bonus_gift("A", "blood-price")
    enc, hero, _ = fight(srd, _with(mira, price), [3] * 40, hp=3)
    note = enc.use_gift(srd)
    assert hero.hp >= 1 and "never below 1" in note
    hero.hp = 1
    enc.turns["Mira"].bonus_action = True
    hero.character = replace(hero.character, resources_spent={})
    enc.use_gift(srd)
    assert hero.hp >= 1
    sick = _bonus_gift("A", "poisoned")
    enc, hero, _ = fight(srd, _with(mira, sick), [3] * 60)
    enc.use_gift(srd)
    assert "poisoned" in hero.conditions
    enc.end_turn()                                          # the end of this turn: still Poisoned
    assert "poisoned" in hero.conditions
    next_turn_of(enc, "Mira")
    enc.end_turn()                                          # the end of the next turn
    assert "poisoned" not in hero.conditions


def test_s_drawbacks(srd, mira):
    pinned = _bonus_gift("S", "restrained")
    enc, hero, _ = fight(srd, _with(mira, pinned), [3] * 60)
    assert "Restrained" in enc.use_gift(srd) and "restrained" in hero.conditions
    weak = _bonus_gift("S", "vulnerable")
    enc, hero, _ = fight(srd, _with(mira, weak), [3] * 60)
    enc.use_gift(srd)
    assert THEMES[weak.theme].opposite in hero.vulnerabilities
    next_turn_of(enc, "Mira")
    assert THEMES[weak.theme].opposite in hero.vulnerabilities  # the rest of the fight
    tired = _bonus_gift("S", "exhaustion-plus")
    enc, hero, _ = fight(srd, _with(mira, tired), [3] * 60)
    hero.exhaustion = 4
    note = enc.use_gift(srd)                                # +1, and d20 = 3: +1 more, capped at 5
    assert hero.exhaustion == 5 and "a Gift never takes it further" in note


def test_quest_lessens(srd, mira):
    heart = replace(_with(mira, "Second Heartbeat"), gift_quest_done=True)
    enc, hero, _ = fight(srd, heart, [3] * 40, hp=3)
    _goblin_turn(enc)
    enc.rng = FixedRng([18, 6, 15])                         # drawback d20 = 15: no Exhaustion
    enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False)
    assert hero.hp == 1 and hero.exhaustion == 0
    eye = replace(_with(mira, "Stillwater Eye"), gift_quest_done=True)
    enc, hero, _ = fight(srd, eye, [3] * 40)
    _goblin_turn(enc)
    enc.rng = FixedRng([15, 3])                             # d20 = 3: safe after the quest (1–2)
    enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False, target_gift=True)
    assert "blinded" not in hero.conditions
