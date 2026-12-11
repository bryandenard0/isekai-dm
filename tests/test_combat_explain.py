from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition, attack_context
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage, death_save, grant_temp_hp
from isekai_dm.present.combat_explain import (
    explain_context,
    explain_damage,
    explain_death_save,
    explain_initiative,
)
from isekai_dm.rules.dice import FixedRng


def test_explain_context(srd, kaito):
    k = from_character(srd, kaito)
    g = from_monster(srd, "goblin-warrior", combatant_id="goblin-1")
    assert explain_context(attack_context(k, g, within_5ft=True, ranged=False)) == ""
    add_condition(k, "poisoned")
    assert explain_context(attack_context(k, g, within_5ft=True, ranged=False)) == "📘 Disadvantage: Kaito is Poisoned."


def test_damage_with_vulnerability(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1")
    r = apply_damage(s, 4, "bludgeoning")
    assert explain_damage(r, "Skeleton", kind="monster") == "Skeleton takes 8 bludgeoning damage (vulnerable: doubled). 5 HP left."


def test_damage_with_resistance(srd, kaito):
    k = from_character(srd, kaito)
    k.resistances = frozenset({"fire"})
    assert explain_damage(apply_damage(k, 7, "fire"), "Kaito") == "Kaito takes 3 fire damage (resistant: halved). 7 HP left."


def test_damage_immunity(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1")
    assert explain_damage(apply_damage(s, 9, "poison"), "Skeleton", kind="monster") == "Skeleton is immune to poison damage."


def test_temp_hp_then_damage(srd, kaito):
    k = from_character(srd, kaito)
    grant_temp_hp(k, 5)
    assert explain_damage(apply_damage(k, 7, "slashing"), "Kaito") == (
        "Kaito's temporary HP absorb 5.\nKaito takes 7 slashing damage. 8 HP left.")


def test_falls_unconscious_and_dies(srd, kaito):
    k = from_character(srd, kaito)
    assert explain_damage(apply_damage(k, 10, "slashing"), "Kaito") == (
        "Kaito takes 10 slashing damage. Kaito falls unconscious!")
    k2 = from_character(srd, kaito)
    assert explain_damage(apply_damage(k2, 20, "slashing"), "Kaito").endswith("Kaito has died.")


def test_monster_defeated(srd):
    g = from_monster(srd, "goblin-warrior", combatant_id="g")
    assert explain_damage(apply_damage(g, 12, "piercing"), "The goblin", kind="monster") == (
        "The goblin takes 12 piercing damage. The goblin is defeated.")


def test_knocked_out(srd, kaito):
    k = from_character(srd, kaito)
    assert explain_damage(apply_damage(k, 10, "bludgeoning", nonlethal=True), "Kaito").endswith("Kaito is knocked out.")


def test_death_save_lines(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    assert explain_death_save(death_save(k, FixedRng([12])), "Kaito") == "💀 Kaito's death saving throw: 12. Success (1 of 3)."
    assert explain_death_save(death_save(k, FixedRng([1])), "Kaito") == (
        "💀 Kaito's death saving throw: 1. Natural 1: two failures (2 of 3).")
    assert explain_death_save(death_save(k, FixedRng([20])), "Kaito") == (
        "💀 Kaito's death saving throw: 20. Natural 20: Kaito wakes up with 1 HP!")


def test_death_save_stable(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    death_save(k, FixedRng([15]))
    death_save(k, FixedRng([15]))
    assert explain_death_save(death_save(k, FixedRng([15])), "Kaito") == (
        "💀 Kaito's death saving throw: 15. Success (3 of 3). Kaito is stable.")


def test_initiative_lines(srd, kaito):
    k = from_character(srd, kaito)
    g = from_monster(srd, "goblin-warrior", combatant_id="goblin-1")
    enc = Encounter([k, g], FixedRng([14, 10]))
    assert explain_initiative(enc, {"Kaito": "Kaito", "goblin-1": "Goblin 1"}) == "1. Kaito (17)\n2. Goblin 1 (12)"
