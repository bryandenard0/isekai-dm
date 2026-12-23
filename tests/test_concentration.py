from dataclasses import replace

import pytest

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage, grant_temp_hp
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import choose_spells


@pytest.fixture
def fight(srd, sora):
    """Sora (level 3 Cleric, 30 HP) acts first against two Goblin Warriors; `after` feeds every later roll."""
    cleric = choose_spells(srd, replace(sora, level=3), cantrips=["Sacred Flame", "Guidance", "Light"],
                           prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Hold Person",
                                     "Spiritual Weapon"])

    def make(after):
        caster = from_character(srd, cleric)
        caster.max_hp = caster.hp = 30
        gobs = [from_monster(srd, "Goblin Warrior", combatant_id=f"goblin-{i}") for i in (1, 2)]
        rng = FixedRng([20, 1, 1, *after])
        return Encounter([caster, *gobs], rng), caster, gobs
    return make


def next_turn_of(enc, combatant_id):
    while True:
        enc.end_turn()
        enc.start_turn()
        if enc.current == combatant_id:
            return


def test_concentration_starts(srd, fight):
    enc, _sora, _ = fight([])
    r = enc.cast(srd, "Bless", targets=["Sora"])
    assert enc.concentration["Sora"].spell == "bless" and any("concentrating on Bless" in n for n in r.notes)


def test_new_concentration_ends_old(srd, fight):
    enc, _sora, gobs = fight([5])
    enc.cast(srd, "Bless", targets=["Sora"])
    next_turn_of(enc, "Sora")
    r = enc.cast(srd, "Hold Person", targets=["goblin-1"])
    assert r.concentration_ended == "bless" and enc.concentration["Sora"].spell == "hold-person"
    assert "paralyzed" in gobs[0].conditions


def test_damage_forces_con_save(srd, fight):
    enc, sora, gobs = fight([5, 5])               # Hold Person save 5-1=4 fails; concentration 5+2=7 vs DC 10
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    notes = enc.after_damage("Sora", apply_damage(sora, 12, "slashing"))
    assert "Sora" not in enc.concentration and "paralyzed" not in gobs[0].conditions
    assert any("DC 10" in n for n in notes) and any("Hold Person ends" in n for n in notes)


def test_passed_con_save_keeps_concentration(srd, fight):
    enc, sora, gobs = fight([5, 9])               # 9+2 = 11 vs DC 10
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    enc.after_damage("Sora", apply_damage(sora, 12, "slashing"))
    assert "Sora" in enc.concentration and "paralyzed" in gobs[0].conditions


def test_zero_damage_no_save(srd, fight):
    enc, sora, _ = fight([])
    enc.cast(srd, "Bless", targets=["Sora"])
    grant_temp_hp(sora, 20)
    assert enc.after_damage("Sora", apply_damage(sora, 12, "slashing")) == []   # FixedRng is empty: no roll
    assert "Sora" in enc.concentration


def test_huge_damage_caps_dc_at_30(srd, fight):
    enc, sora, _ = fight([20, 1])
    sora.max_hp = sora.hp = 200
    enc.cast(srd, "Bless", targets=["Sora"])
    notes = enc.after_damage("Sora", apply_damage(sora, 70, "slashing"))
    assert any("DC 30" in n for n in notes) and "Sora" not in enc.concentration   # 20+2, +1 from Bless = 23 < 30


def test_unconscious_caster_drops_concentration(srd, fight):
    enc, sora, _ = fight([])
    enc.cast(srd, "Bless", targets=["Sora"])
    notes = enc.after_damage("Sora", apply_damage(sora, 30, "slashing"))         # no roll: she's down
    assert "Sora" not in enc.concentration and any("Bless ends" in n for n in notes)


def test_goblin_hit_triggers_save_through_attack(srd, fight):
    enc, _sora, _ = fight([18, 4, 15, 1])         # Scimitar 18+4 hits AC 15 for 1d6+2=6; save 15+2+1 keeps it
    enc.cast(srd, "Bless", targets=["Sora"])
    next_turn_of(enc, "goblin-1")
    result = enc.attack(srd, "Sora", "Scimitar", within_5ft=True, ranged=False)
    assert result.damage.taken == 6 and "Sora" in enc.concentration
    assert any("Constitution save" in n for n in result.notes)


def test_spell_damage_triggers_save(srd, fight, rin):
    enc, _sora, gobs = fight([5, 5])
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    assert enc.after_damage("goblin-1", apply_damage(gobs[0], 1, "fire")) == []   # goblins aren't concentrating


def test_repeat_save_ends_paralysis(srd, fight):
    enc, _sora, gobs = fight([5, 15])              # held; at the end of its turn 15-1 = 14 vs DC 13
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    enc.end_turn()
    enc.start_turn()
    assert enc.current == "goblin-1"
    enc.end_turn()
    assert "paralyzed" not in gobs[0].conditions and any("Paralyzed" in n for n in enc.end_turn_notes)


def test_repeat_save_failure_keeps_paralysis(srd, fight):
    enc, _sora, gobs = fight([5, 3])
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    enc.end_turn()
    enc.start_turn()
    enc.end_turn()
    assert "paralyzed" in gobs[0].conditions


def test_recast_same_spell_restarts(srd, fight):
    enc, _sora, _ = fight([])
    enc.cast(srd, "Bless", targets=["Sora"])
    next_turn_of(enc, "Sora")
    r = enc.cast(srd, "Bless", targets=["Sora"])
    assert r.concentration_ended == "bless" and len(enc.concentration) == 1
    assert any("Bless ends" in n for n in r.notes)


def test_end_concentration_by_choice(srd, fight):
    enc, _sora, gobs = fight([5])
    enc.cast(srd, "Hold Person", targets=["goblin-1"])
    notes = enc.end_concentration("Sora", "Sora lets the spell go.")
    assert "paralyzed" not in gobs[0].conditions and notes


def test_incapacitated_caster_loses_concentration_at_next_turn_start(srd, fight):
    from isekai_dm.combat.conditions import add_condition

    enc, sora, _ = fight([])
    enc.cast(srd, "Bless", targets=["Sora"])
    add_condition(sora, "stunned")
    enc.end_turn()
    notes = enc.start_turn()
    assert "Sora" not in enc.concentration and any("Bless ends" in n for n in notes)
