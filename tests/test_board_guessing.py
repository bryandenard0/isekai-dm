import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.dice import RollMode


def hidden_goblin(srd, kaito, rolls, terrain=None):
    enc, hero, foes = board_fight(srd, kaito, rolls, {
        "size": [12, 8], "party_start": ["A1"], "positions": {"goblin-1": "E1", "goblin-2": "L8"},
        "terrain": terrain or {}})
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 14
    return enc, hero, foes


def test_hidden_target_needs_a_square(srd, kaito):
    enc, _, _ = hidden_goblin(srd, kaito, [])
    with pytest.raises(ActionError, match="You can't see Goblin Warrior; guess a square with at=."):
        enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert enc.turns["Kaito"].action


def test_right_guess_rolls_with_disadvantage(srd, kaito):
    enc, _, _ = hidden_goblin(srd, kaito, [11, 5, 3, 3, 3, 3])
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True, at="E1")
    assert res.context.mode is RollMode.DISADVANTAGE
    assert "💡 " + TIPS["guess"] in res.notes


def test_wrong_guess_spends_the_attack(srd, kaito):
    enc, hero, _ = hidden_goblin(srd, kaito, [18, 18])
    hero.conditions.add("invisible")
    enc.hide_totals["Kaito"] = 16
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True, at="F3")
    assert not res.hit and "Kaito attacks F3: nothing there." in res.notes
    assert not enc.turns["Kaito"].action
    assert "Kaito" not in enc.hide_totals and "invisible" not in hero.conditions


def test_attack_square_finds_the_occupant(srd, kaito):
    enc, _, _ = hidden_goblin(srd, kaito, [11, 5, 3, 3, 3, 3])
    res = enc.attack_square(srd, "E1", "Kunai", ranged=True)
    assert res.target_id == "goblin-1"


def test_attack_square_on_an_empty_square_misses(srd, kaito):
    enc, _, _ = hidden_goblin(srd, kaito, [18, 18])
    res = enc.attack_square(srd, "F3", "Kunai", ranged=True)
    assert not res.hit and "Kaito attacks F3: nothing there." in res.notes


def test_guess_refusals_spend_nothing(srd, kaito):
    enc, _, _ = hidden_goblin(srd, kaito, [], terrain={"wall": ["C3"]})
    for at, why in (("Z9", "isn't a square name"), ("C3", "C3 is a wall."),
                    ("F3", r"F3 is 25 ft away; the Katana reaches 5 ft.")):
        with pytest.raises(ActionError, match=why):
            enc.attack(srd, "goblin-1", "Katana", at=at)
        with pytest.raises(ActionError, match=why):
            enc.attack_square(srd, at, "Katana")
    assert enc.turns["Kaito"].action
