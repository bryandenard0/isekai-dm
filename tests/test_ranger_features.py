from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError, slots_left


def test_free_hunters_mark(srd, ranger3):
    enc, fen, _ = fight(srd, ranger3, [])
    r = enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    assert slots_left(srd, fen.character) == {1: 3} and uses_left(srd, fen.character)["favored-enemy"] == 1
    assert enc.marks["Fen"] == "goblin-1" and not enc.turns["Fen"].bonus_action
    assert "🔎 Goblin Warrior has no Immunities, Resistances or Vulnerabilities." in r.notes


def test_hunters_mark_with_a_slot_also_marks(srd, ranger3):
    enc, fen, _ = fight(srd, ranger3, [])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"])
    assert enc.marks["Fen"] == "goblin-1" and slots_left(srd, fen.character) == {1: 2}


def test_mark_damage_only_on_marked_target(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [14, 4, 3, 14, 4])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    a = enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    assert a.attack_bonus == 6 and ("Hunter's Mark", 3, "force") in a.extra and a.damage.taken == 9
    enc.turns["Fen"].action = True
    b = enc.attack(srd, "goblin-2", "Yumi", within_5ft=False, ranged=True)
    assert not any(label == "Hunter's Mark" for label, _, _ in b.extra) and b.damage.taken == 6


def test_mark_ends_with_concentration(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [14, 4])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    enc.end_concentration("Fen")
    assert "Fen" not in enc.marks
    a = enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    assert a.extra == () and a.damage.taken == 6


def test_free_cast_without_uses_refused(srd, ranger3):
    enc, fen, _ = fight(srd, replace(ranger3, resources_spent={"favored-enemy": 2}), [])
    with pytest.raises(SpellError, match="No Favored Enemy uses left"):
        enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    assert enc.turns["Fen"].bonus_action and slots_left(srd, fen.character) == {1: 3}


def test_free_cast_only_for_hunters_mark_by_a_ranger(srd, ranger3, paladin3):
    enc, _, _ = fight(srd, ranger3, [])
    with pytest.raises(SpellError, match="free"):
        enc.cast(srd, "Cure Wounds", targets=["Fen"], free=True)
    enc, _, _ = fight(srd, paladin3, [])
    with pytest.raises(SpellError, match="free"):
        enc.cast(srd, "Bless", targets=["Aria"], free=True)


def test_free_cast_doesnt_count_toward_slot_rule(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [3, 4])
    enc.cast(srd, "Cure Wounds", targets=["Fen"])                     # a slot, with the Action
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)    # still allowed this turn
    assert enc.marks["Fen"] == "goblin-1"


def test_move_mark(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    next_turn_of(enc, "Fen")
    with pytest.raises(ActionError, match="0 Hit Points"):
        enc.move_mark(srd, "goblin-2")
    assert enc.turns["Fen"].bonus_action
    apply_damage(gobs[0], 50, "piercing")
    note = enc.move_mark(srd, "goblin-2")
    assert enc.marks["Fen"] == "goblin-2" and note.startswith("🎯 Fen moves Hunter's Mark to Goblin Warrior.")
    assert not enc.turns["Fen"].bonus_action


def test_move_mark_needs_the_spell(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [])
    with pytest.raises(ActionError, match="Hunter's Mark"):
        enc.move_mark(srd, "goblin-2")


def test_hunters_lore_lists_traits(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [], goblins=0, monsters=[("skeleton", "skeleton-1")])
    r = enc.cast(srd, "Hunter's Mark", targets=["skeleton-1"], free=True)
    assert "🔎 Skeleton: Vulnerable to bludgeoning; Immune to poison." in r.notes


def test_no_lore_without_the_feature(srd, ranger1):
    enc, _, _ = fight(srd, ranger1, [])
    r = enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    assert not any(n.startswith("🔎") for n in r.notes)
