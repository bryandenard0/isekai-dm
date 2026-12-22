from dataclasses import replace

import pytest
from helpers import board_fight, fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition

pytestmark = pytest.mark.usefixtures("no_feats")


def lay(party=("A1",), goblins=("A4", "H8"), walls=(), size=(8, 8)):
    return {"size": list(size), "terrain": {"wall": list(walls)},
            "positions": {"goblin-1": goblins[0], "goblin-2": goblins[1]}, "party_start": list(party)}


def test_melee_needs_reach(srd, kaito, fighter3):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    with pytest.raises(ActionError, match="Goblin Warrior is 15 ft away; the Katana reaches 5 ft."):
        enc.attack(srd, "goblin-1", "Katana")
    assert enc.turns["Kaito"].action
    glaive = replace(fighter3, weapons=("Glaive",))
    enc, _, _ = board_fight(srd, glaive, [15, 5], lay(goblins=("A3", "H8")))
    assert enc.attack(srd, "goblin-1", "Glaive").hit


def test_weapon_ranges(srd, kaito, monkeypatch):
    darts = replace(kaito, weapons=("Dart", "Shortbow"))
    enc, _, _ = board_fight(srd, darts, [15, 3], lay(goblins=("A6", "H8")))
    a = enc.attack(srd, "goblin-1", "Dart")                                 # 25 ft: past normal 20
    assert "Disadvantage: Goblin Warrior is past the Dart's normal range (20 ft)." in a.context.reasons
    enc, _, _ = board_fight(srd, darts, [], lay(goblins=("A6", "H8")))
    monkeypatch.setattr(enc.board, "distance", lambda a, b: 400)
    with pytest.raises(ActionError, match=r"Goblin Warrior is 400 ft away, past the Shortbow's long range \(320 ft\)."):
        enc.attack(srd, "goblin-1", "Shortbow")
    assert enc.turns["Kaito"].action


def test_thrown_melee_weapon(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [15, 3], lay(goblins=("A4", "H8")))
    a = enc.attack(srd, "goblin-1", "Kunai", ranged=True)                  # Dagger: thrown 20/60
    assert a.hit and not any("normal range" in r for r in a.context.reasons)
    with pytest.raises(ActionError, match="can't be thrown"):
        enc.attack(srd, "goblin-1", "Katana", ranged=True)


def test_monster_ranged_action(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [10, 3], lay(goblins=("A6", "H8")))
    enc.end_turn()
    a = enc.attack(srd, "Kaito", "Shortbow")
    assert not any("normal range" in r for r in a.context.reasons)
    with pytest.raises(ActionError, match="reaches 5 ft"):
        enc.attack(srd, "Kaito", "Scimitar")


def test_threatened_ranged_disadvantage(srd, kaito):
    bow = replace(kaito, weapons=("Shortbow",))
    enc, _, _ = board_fight(srd, bow, [15, 3, 3], lay(goblins=("B2", "A6")))
    a = enc.attack(srd, "goblin-2", "Shortbow")
    assert "Disadvantage: an enemy is within 5 feet of Kaito." in a.context.reasons


def test_derived_flags(srd, rogue3, barbarian3):
    enc, _, gobs = board_fight(srd, rogue3, [15, 3, 3, 3, 3], lay(party=("A1", "C2"), goblins=("B2", "H8")),
                               allies=[barbarian3])
    add_condition(gobs[0], "prone")
    a = enc.attack(srd, "goblin-1", "Kunai")
    assert a.context.mode.value == "advantage" and any(label == "Sneak Attack" for label, _, _ in a.extra)


def test_contradicting_flags_refused(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    with pytest.raises(ActionError, match="board"):
        enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=True)
    with pytest.raises(ActionError, match="board"):
        enc.attack(srd, "goblin-1", "Kunai", ranged=True, ally_adjacent=True)
    assert enc.turns["Kaito"].action


def test_cleave_needs_adjacent_second_target(srd, fighter3):
    axe = replace(fighter3, weapons=("Greataxe",), weapon_masteries=("greataxe",))
    enc, _, _ = board_fight(srd, axe, [15, 5], lay(goblins=("B1", "D1")))
    enc.attack(srd, "goblin-1", "Greataxe")
    with pytest.raises(ActionError, match="within 5 feet of"):
        enc.cleave(srd, "goblin-2", "Greataxe")
    enc, _, _ = board_fight(srd, axe, [15, 5, 15, 5], lay(goblins=("B1", "B2")))
    enc.attack(srd, "goblin-1", "Greataxe")
    assert enc.cleave(srd, "goblin-2", "Greataxe").hit


def test_push_mastery_moves_the_target(srd, fighter3):
    hammer = replace(fighter3, weapons=("Warhammer",), weapon_masteries=("warhammer",))
    enc, _, _ = board_fight(srd, hammer, [15, 1], lay(goblins=("B1", "H8")))
    a = enc.attack(srd, "goblin-1", "Warhammer")
    assert "Push: Goblin Warrior is pushed to D1." in a.notes and enc.position("goblin-1") == "D1"


def test_push_stops_at_a_wall(srd, fighter3):
    hammer = replace(fighter3, weapons=("Warhammer",), weapon_masteries=("warhammer",))
    enc, _, _ = board_fight(srd, hammer, [15, 1], lay(goblins=("B1", "H8"), walls=("C1",)))
    a = enc.attack(srd, "goblin-1", "Warhammer")
    assert "Push: Goblin Warrior is pushed but can't move (a wall)." in a.notes and enc.position("goblin-1") == "B1"


def test_repelling_blast_moves_on_board(srd, akira):
    from isekai_dm.rules.levelup import level_up
    two = level_up(srd, akira, invocations=["Repelling Blast: Eldritch Blast", "Fiendish Vigor"],
                   prepared=["Hex", "Charm Person", "Hellish Rebuke"])
    enc, _, _ = board_fight(srd, two, [15, 6], lay(goblins=("A3", "H8")))
    o = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]).outcomes[0]
    assert "Goblin Warrior is pushed to A5." in o.notes and enc.position("goblin-1") == "A5"


def test_no_board_requires_flags(srd, kaito):
    enc, _, _ = fight(srd, kaito, [])
    with pytest.raises(ActionError, match="no board"):
        enc.attack(srd, "goblin-1", "Katana")
