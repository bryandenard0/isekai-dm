from dataclasses import replace

import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save, from_character, from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError, choose_spells, slots_left

WIZ_BOOK = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]


def _encounter(srd, caster, goblins, after, party=()):
    gobs = [from_monster(srd, "Goblin Warrior", combatant_id=f"goblin-{i + 1}") for i in range(goblins)]
    friends = [from_character(srd, ch) for ch in party]
    everyone = [caster, *friends, *gobs]
    rng = FixedRng([20] + [1] * (len(everyone) - 1) + list(after))  # caster acts first
    return Encounter(everyone, rng), caster, gobs


@pytest.fixture
def rin_caster(srd, rin):
    wizard = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                           prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)

    def make(rng_after_initiative, goblins=1, party=()):
        return _encounter(srd, from_character(srd, wizard), goblins, rng_after_initiative, party)
    return make


@pytest.fixture
def sora_caster(srd, sora):
    def make(rng_after_initiative, goblins=1, party=(), level=1):
        if level == 3:
            cleric = choose_spells(srd, replace(sora, level=3), cantrips=["Sacred Flame", "Guidance", "Light"],
                                   prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Hold Person",
                                             "Spiritual Weapon"])
        else:
            cleric = choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                                   prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])
        return _encounter(srd, from_character(srd, cleric), goblins, rng_after_initiative, party)
    return make


def test_combatant_save_rolls_against_dc(srd):
    gob = from_monster(srd, "Goblin Warrior", combatant_id="g")
    r = combatant_save(gob, "dex", 13, FixedRng([11]))
    assert (r.total, r.success, r.auto_fail) == (13, True, False)


def test_combatant_save_auto_fail_rolls_nothing(srd):
    gob = from_monster(srd, "Goblin Warrior", combatant_id="g")
    add_condition(gob, "stunned")
    r = combatant_save(gob, "dex", 13, FixedRng([]))
    assert (r.roll, r.success, r.auto_fail) == (None, False, True) and r.reasons


def test_fire_bolt_hits(srd, rin_caster):
    enc, _rin, goblins = rin_caster(rng_after_initiative=[12, 7])
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    assert (r.slot_level, r.outcomes[0].hit, r.outcomes[0].damage.taken, goblins[0].hp) == (0, True, 7, 3)
    assert not enc.turns["Rin"].action


def test_burning_hands_one_roll_two_saves(srd, rin_caster):
    enc, _rin, goblins = rin_caster(rng_after_initiative=[3, 4, 5, 15, 5], goblins=2)  # 3d6=12; 15+2 pass, 5+2 fail
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1", "goblin-2"])
    assert [o.damage.taken for o in r.outcomes] == [6, 12] and goblins[1].dead
    assert slots_left(srd, enc.combatants["Rin"].character) == {1: 1}


def test_upcast_burning_hands_with_level_2_slot_needs_the_slot(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[])
    with pytest.raises(SpellError):
        enc.cast(srd, "Burning Hands", targets=["goblin-1"], slot_level=2)


def test_one_slot_per_turn(srd, sora_caster):
    enc, _sora, _goblins = sora_caster(rng_after_initiative=[15, 2, 2, 2, 2])  # Guiding Bolt 15+5 hits, 4d6
    enc.cast(srd, "Guiding Bolt", targets=["goblin-1"])
    with pytest.raises(SpellError, match="one spell slot per turn"):
        enc.cast(srd, "Healing Word", targets=["Sora"])
    assert enc.turns["Sora"].bonus_action


def test_slot_rule_resets_next_turn(srd, sora_caster):
    enc, _sora, _goblins = sora_caster(rng_after_initiative=[15, 2, 2, 2, 2, 2, 3])
    enc.cast(srd, "Guiding Bolt", targets=["goblin-1"])
    enc.end_turn()
    enc.start_turn()
    enc.end_turn()
    enc.start_turn()
    assert enc.current == "Sora"
    enc.cast(srd, "Healing Word", targets=["Sora"])  # no error: a new turn


def test_cantrip_plus_bonus_action_slot_is_fine(srd, sora_caster):
    enc, _sora, _goblins = sora_caster(rng_after_initiative=[4, 1, 2, 3])  # Sacred Flame 1d8=4, save 1; Healing Word 2+3
    enc.cast(srd, "Sacred Flame", targets=["goblin-1"])
    enc.cast(srd, "Healing Word", targets=["Sora"])


def test_not_prepared_spends_nothing(srd, rin_caster):
    enc, _rin, _ = rin_caster(rng_after_initiative=[])
    with pytest.raises(SpellError, match="not prepared"):
        enc.cast(srd, "Fireball", targets=["goblin-1"], slot_level=3)
    assert enc.turns["Rin"].action and slots_left(srd, enc.combatants["Rin"].character) == {1: 2}


def test_slot_errors(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[])
    with pytest.raises(SpellError):
        enc.cast(srd, "Magic Missile", targets=["goblin-1"], slot_level=2)     # no level 2 slots
    with pytest.raises(SpellError):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"], slot_level=1)         # cantrips use no slot
    assert enc.turns["Rin"].action


def test_out_of_slots(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[1, 1, 1, 1, 1, 1])
    enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    enc._slot_spent.clear()           # pretend a new turn
    enc.turns["Rin"].action = True
    enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    enc._slot_spent.clear()
    enc.turns["Rin"].action = True
    with pytest.raises(SpellError, match="no level 1 spell slots left"):
        enc.cast(srd, "Magic Missile", targets=["goblin-1"])


def test_magic_missile_never_misses(srd, rin_caster):
    enc, _, _goblins = rin_caster(rng_after_initiative=[1, 1, 1])
    r = enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    assert sum(o.damage.taken for o in r.outcomes if o.damage) == 6


def test_cantrip_with_wrong_target_count(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[], goblins=2)
    with pytest.raises(SpellError, match="one target"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1", "goblin-2"])
    with pytest.raises(SpellError, match="target"):
        enc.cast(srd, "Fire Bolt", targets=[])
    with pytest.raises(ActionError):
        enc.cast(srd, "Fire Bolt", targets=["nobody"])
    assert enc.turns["Rin"].action


def test_long_casting_time_refused(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[])
    enc.combatants["Rin"].character = replace(enc.combatants["Rin"].character,
                                              prepared_spells=("find-familiar", "shield"))
    with pytest.raises(SpellError, match="longer than a turn"):
        enc.cast(srd, "Find Familiar", targets=[])


def test_save_auto_fail_on_stunned(srd, rin_caster):
    enc, _rin, goblins = rin_caster(rng_after_initiative=[3, 4, 5])  # no save roll: Stunned fails Dex saves
    add_condition(goblins[0], "stunned")
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1"])
    assert r.outcomes[0].save.auto_fail and r.outcomes[0].damage.taken == 12


def test_hold_person_on_stunned_still_rolls_wisdom(srd, sora_caster):
    enc, _sora, goblins = sora_caster(rng_after_initiative=[5], level=3)   # 5 - 1 = 4 vs DC 13: fail
    add_condition(goblins[0], "stunned")
    r = enc.cast(srd, "Hold Person", targets=["goblin-1"])
    assert not r.outcomes[0].save.auto_fail and "paralyzed" in goblins[0].conditions
    assert r.slot_level == 2 and r.concentration_started


def test_cure_wounds_wakes_ally(srd, sora_caster, kaito):
    enc, _sora, _goblins = sora_caster(rng_after_initiative=[3, 4], party=[kaito])
    apply_damage(enc.combatants["Kaito"], 10, "slashing")
    r = enc.cast(srd, "Cure Wounds", targets=["Kaito"])
    assert r.outcomes[0].healed == 10 and enc.combatants["Kaito"].conscious     # 3+4+3 = 10


def test_healing_a_dead_target_spends_the_slot(srd, sora_caster):
    enc, _sora, goblins = sora_caster(rng_after_initiative=[3, 4])
    apply_damage(goblins[0], 50, "slashing")
    r = enc.cast(srd, "Cure Wounds", targets=["goblin-1"])
    assert r.outcomes[0].healed == 0 and any("is dead" in n for n in r.outcomes[0].notes)
    assert slots_left(srd, enc.combatants["Sora"].character) == {1: 1}


def test_utility_spell_returns_rules_text(srd, sora_caster):
    enc, _sora, _ = sora_caster(rng_after_initiative=[])
    r = enc.cast(srd, "Bless", targets=["Sora"])
    assert r.outcomes == () or all(o.damage is None for o in r.outcomes)
    assert any("1d4" in n for n in r.notes) and r.concentration_started


def test_monster_cannot_cast(srd, rin_caster):
    enc, _, _goblins = rin_caster(rng_after_initiative=[])
    enc.current = "goblin-1"
    with pytest.raises(SpellError):
        enc.cast(srd, "Fire Bolt", targets=["Rin"])


def test_reaction_spell_off_turn(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[])
    enc.end_turn()
    r = enc.cast(srd, "Shield", targets=["Rin"], caster_id="Rin")
    assert r.slot_level == 1 and not enc.turns["Rin"].reaction
    with pytest.raises(ActionError):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"], caster_id="Rin")
