from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError


def test_wild_shape_into_a_wolf(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    ac = hana.ac
    assert enc.wild_shape(srd, "Wolf") == "🐾 Hana shifts into a Wolf: AC 12, 3 temporary HP. (1 Wild Shape left)"
    assert (hana.ac, hana.speed, hana.ability_scores["str"], hana.temp_hp) == (12, 40, 14, 3)
    assert hana.ability_scores["wis"] == 17 and ac != 12
    assert not enc.turns["Hana"].bonus_action and uses_left(srd, hana.character)["wild-shape"] == 1
    assert enc.wild_forms["Hana"].beast == "wolf"


def test_wolf_bite(srd, hana3):
    enc, _, _gobs = fight(srd, hana3, [15, 4])
    enc.wild_shape(srd, "Wolf")
    a = enc.attack(srd, "goblin-1", "Bite", within_5ft=True, ranged=False)
    assert a.hit and a.attack_bonus == 4 and a.damage.taken == 6


def test_wild_shape_saves_use_beast_scores(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    enc.wild_shape(srd, "Wolf")
    assert hana.save_bonuses["str"] == 2 and hana.save_bonuses["wis"] == 3 + 2   # Druid: Wis and Int saves


def test_unknown_form_and_no_uses(srd, hana3):
    enc, _, _ = fight(srd, hana3, [])
    with pytest.raises(ActionError, match="know"):
        enc.wild_shape(srd, "Panther")
    enc, _hana, _ = fight(srd, replace(hana3, resources_spent={"wild-shape": 2}), [])
    with pytest.raises(ActionError, match="Wild Shape"):
        enc.wild_shape(srd, "Wolf")
    assert enc.turns["Hana"].bonus_action and "Hana" not in enc.wild_forms


def test_no_wild_shape_before_druid_2(srd, hana):
    enc, _, _ = fight(srd, hana, [])
    with pytest.raises(ActionError, match="Wild Shape"):
        enc.wild_shape(srd, "Wolf")


def test_no_spells_in_wild_shape(srd, hana3):
    enc, _, _ = fight(srd, hana3, [])
    enc.wild_shape(srd, "Wolf")
    with pytest.raises(SpellError, match="can't cast spells in Wild Shape"):
        enc.cast(srd, "Produce Flame", targets=["goblin-1"])
    assert enc.turns["Hana"].action


def test_wild_shape_ends_at_zero_hp(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    ac = hana.ac
    enc.wild_shape(srd, "Wolf")
    hana.hp = 1
    report = apply_damage(hana, 6, "slashing")
    notes = enc.after_damage("Hana", report)
    assert hana.hp == 0 and hana.temp_hp == 0 and "🐾 Hana's Wild Shape ends." in notes
    assert hana.ac == ac and "Hana" not in enc.wild_forms


def test_wild_shape_temp_hp_dont_stack(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    hana.temp_hp = 5
    assert "5 temporary HP" in enc.wild_shape(srd, "Wolf")
    assert hana.temp_hp == 5


def test_leave_and_reshape(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    ac = hana.ac
    enc.wild_shape(srd, "Wolf")
    next_turn_of(enc, "Hana")
    assert "Rat" in enc.wild_shape(srd, "Rat") and enc.wild_forms["Hana"].beast == "rat"
    assert uses_left(srd, hana.character)["wild-shape"] == 0
    enc.turns["Hana"].bonus_action = True
    assert enc.leave_wild_shape() == "🐾 Hana's Wild Shape ends."
    assert hana.ac == ac and hana.speed == 30 and not enc.turns["Hana"].bonus_action
    with pytest.raises(ActionError, match="isn't in Wild Shape"):
        enc.leave_wild_shape()


def test_incapacitated_ends_wild_shape(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [])
    enc.wild_shape(srd, "Wolf")
    add_condition(hana, "incapacitated")
    enc.end_turn()
    assert "🐾 Hana's Wild Shape ends." in enc.start_turn()
