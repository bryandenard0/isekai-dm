from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.class_features import better_damage_type
from isekai_dm.rules.features import uses_left


def test_sacred_weapon_adds_charisma(srd, paladin3):
    enc, aria, _ = fight(srd, paladin3, [8, 5])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    assert a.attack_bonus == 7 and a.hit and "✨ Aria's Katana glows with sacred light." in a.notes   # +4 +3
    assert uses_left(srd, aria.character)["channel-divinity"] == 1 and a.damage.damage_type == "slashing"


def test_sacred_weapon_lasts(srd, paladin3):
    armed = replace(paladin3, weapons=("Katana", "Javelin"))
    enc, _, gobs = fight(srd, armed, [8, 1, 8, 1, 8])
    gobs[0].max_hp = gobs[0].hp = 50
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    next_turn_of(enc, "Aria")
    assert enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False).attack_bonus == 7
    enc.turns["Aria"].action = True
    assert enc.attack(srd, "goblin-1", "Javelin", within_5ft=True, ranged=False).attack_bonus == 4


def test_radiant_against_slashing_resistance(srd, paladin3):
    enc, _, gobs = fight(srd, paladin3, [15, 5])
    gobs[0].resistances = frozenset({"slashing"})
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    assert a.damage.damage_type == "radiant" and a.damage.taken == 7


def test_better_damage_type(srd):
    from isekai_dm.combat.combatant import from_monster
    skel = from_monster(srd, "skeleton", combatant_id="s")                    # vulnerable to bludgeoning
    assert better_damage_type(skel, "bludgeoning") == "bludgeoning"
    assert better_damage_type(skel, "slashing") == "slashing"
    skel.vulnerabilities = frozenset({"radiant"})
    assert better_damage_type(skel, "slashing") == "radiant"
    skel.resistances = frozenset({"slashing", "radiant"})
    skel.vulnerabilities = frozenset()
    assert better_damage_type(skel, "slashing") == "slashing"


def test_sacred_weapon_refusals(srd, paladin3, fighter3):
    enc, _, _ = fight(srd, replace(paladin3, resources_spent={"channel-divinity": 2}), [])
    with pytest.raises(ActionError, match="Channel Divinity"):
        enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    assert enc.turns["Aria"].action
    enc, _, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Sacred Weapon"):
        enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    enc, aria, _ = fight(srd, replace(paladin3, weapons=("Katana", "Javelin")), [])
    with pytest.raises(ActionError, match="Melee weapon"):
        enc.attack(srd, "goblin-1", "Javelin", within_5ft=False, ranged=True, sacred_weapon=True)
    assert enc.turns["Aria"].action and uses_left(srd, aria.character)["channel-divinity"] == 2
