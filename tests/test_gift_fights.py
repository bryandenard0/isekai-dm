"""Gifts in fights (Tasks 7 and 8). `[3] * n` fits any die, for rolls a test doesn't care about."""
import random
from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save, from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.gifts.library import find, load_library
from isekai_dm.gifts.parts import THEMES
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.gift_uses import gift_uses_left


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
