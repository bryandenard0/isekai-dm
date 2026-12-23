"""Hex: 1d6 Necrotic on every attack roll that hits the cursed creature (Plan 11c)."""
import pickle

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import ability, attack, fight_with, play

from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for
from isekai_dm.combat.hp import apply_hit
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError, slots_left

NEAR = {"within_5ft": True, "ranged": False}


def hexed(srd, ch, rolls=(), **kw):
    """A fight with goblin-1 cursed, on the caster's next turn."""
    enc, me, foes = fight(srd, ch, [], **kw)
    for f in foes:
        f.hp = f.max_hp = 200
    enc.cast(srd, "Hex", targets=["goblin-1"])
    next_turn_of(enc, me.id)
    enc.rng = FixedRng(list(rolls))
    return enc, me, foes


def test_hex_adds_a_d6_to_a_weapon_hit(srd, akira3):
    enc, _, foes = hexed(srd, akira3, [15, 5, 4])
    r = enc.attack(srd, "goblin-1", "Katana", **NEAR)
    assert ("Hex", 4, "necrotic") in r.extra and foes[0].hp == 200 - r.damage.taken
    enc, _, _ = hexed(srd, akira3, [15, 5])
    assert not enc.attack(srd, "goblin-2", "Katana", **NEAR).extra


def test_hex_adds_a_d6_to_each_beam_that_hits(srd, akira3):
    enc, _, foes = hexed(srd, akira3, [15, 6, 4])
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert foes[0].hp == 200 - 6 - 3 - 4                     # the beam, Agonizing Blast, Hex
    assert "Hex: +4 necrotic damage." in r.outcomes[0].notes
    enc, _, foes = hexed(srd, akira3, [15, 6])
    enc.cast(srd, "Eldritch Blast", targets=["goblin-2"])
    assert foes[1].hp == 200 - 9
    enc, _, foes = hexed(srd, akira3, [2])
    enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert foes[0].hp == 200


def test_a_critical_hit_doubles_the_hex_die(srd, akira3):
    enc, _, foes = hexed(srd, akira3, [20, 6, 5, 4, 3])
    enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert foes[0].hp == 200 - 11 - 3 - 7


def test_hex_ends_with_concentration(srd, akira3):
    enc, me, foes = hexed(srd, akira3, [15, 6])
    enc.end_concentration(me.id)
    enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert foes[0].hp == 200 - 9 and not enc.hexes


def test_moving_the_hex_needs_a_fallen_foe(srd, akira3):
    enc, me, foes = hexed(srd, akira3)
    with pytest.raises(ActionError, match="still standing"):
        enc.move_hex(srd, "goblin-2")
    enc.after_damage("goblin-1", apply_hit(foes[0], [(500, "fire")]))
    with pytest.raises(ActionError, match="next turn"):
        enc.move_hex(srd, "goblin-2")
    enc.rng = FixedRng([10] * 9)
    next_turn_of(enc, me.id)
    slots = slots_left(srd, me.character)
    with pytest.raises(ActionError, match="already down"):
        enc.move_hex(srd, "goblin-1")
    assert "goblin-2" not in enc.hexes.values() and enc.turns[me.id].bonus_action
    assert "moves" in enc.move_hex(srd, "goblin-2")
    assert enc.hexes == {me.id: "goblin-2"} and not enc.turns[me.id].bonus_action
    assert slots_left(srd, me.character) == slots


def test_the_hexed_escape_a_grapple_with_disadvantage(srd, akira3):
    enc, _, foes = hexed(srd, akira3, [15, 4])
    assert enc._skill_check(srd, foes[0], "str", "athletics", 12).roll.natural == 4
    enc.rng = FixedRng([15])
    assert enc._skill_check(srd, foes[0], "dex", "acrobatics", 12).roll.natural == 15


@pytest.mark.parametrize("targets, why", [([], "one creature"), (["goblin-1", "goblin-2"], "one creature")])
def test_hex_needs_one_target(srd, akira3, targets, why):
    enc, me, _ = fight(srd, akira3, [])
    slots = slots_left(srd, me.character)
    with pytest.raises(SpellError, match=why):
        enc.cast(srd, "Hex", targets=targets)
    enc.combatants["goblin-1"].hp = 0
    with pytest.raises(SpellError, match="already down"):
        enc.cast(srd, "Hex", targets=["goblin-1"])
    assert slots_left(srd, me.character) == slots and enc.turns[me.id].bonus_action


def test_a_fight_saved_without_hexes_loads(srd, akira3):
    enc, _, _ = fight(srd, akira3, [])
    del enc.__dict__["hexes"]
    assert pickle.loads(pickle.dumps(enc)).hexes == {}


def test_hex_in_a_plan(srd, akira3, rocco):
    assert "move-hex" in {a.key for a in abilities_for(srd, akira3)}
    assert "move-hex" not in {a.key for a in abilities_for(srd, rocco(3))}
    _, f, me = fight_with(akira3, "B4", "C4")
    play(f, {"kind": "cast", "spell": "Hex", "target": "Goblin Warrior 1"}, attack(weapon="Katana"), ac=1)
    assert f.enc.hexes == {me.id: "goblin-warrior-1"}
    f.enc.combatants["goblin-warrior-1"].hp = 0
    if me.id in f.enc.concentration:
        assert "moves" in play(f, ability("move-hex", target="Goblin Warrior 2"))


def test_hex_reaches_across_the_board(srd, akira3):
    layout = {"size": [8, 8], "terrain": {}, "party_start": ["A4"], "light": "bright",
              "positions": {"goblin-1": "G4", "goblin-2": "H8"}}
    enc, me, _ = board_fight(srd, akira3, [], layout)
    enc.cast(srd, "Hex", targets=["goblin-1"])
    assert enc.hexes == {me.id: "goblin-1"}
