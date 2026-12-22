"""Fixes from the Plan 3a whole-branch review."""
from dataclasses import replace

import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition
from isekai_dm.present.board_text import token_labels

pytestmark = pytest.mark.usefixtures("no_feats")


def lay(party=("A1",), goblins=("A8", "H8"), walls=(), size=(8, 8)):
    return {"size": list(size), "terrain": {"wall": list(walls)},
            "positions": {"goblin-1": goblins[0], "goblin-2": goblins[1]}, "party_start": list(party)}


# 1. Bonus and extra attacks use the board
def test_flurry_needs_reach(srd, lin3):
    enc, _lin, _ = board_fight(srd, lin3, [], lay())
    with pytest.raises(ActionError, match="35 ft away"):
        enc.flurry_of_blows(srd, ["goblin-1"])
    assert enc.turns["Lin"].bonus_action


def test_bonus_unarmed_strike_needs_reach(srd, lin3):
    enc, _, _ = board_fight(srd, lin3, [15, 4], lay(goblins=("B2", "A8")))
    enc.attack(srd, "goblin-1", "Unarmed Strike")
    with pytest.raises(ActionError, match="35 ft away"):
        enc.bonus_unarmed_strike(srd, "goblin-2")
    assert enc.turns["Lin"].bonus_action


def test_offhand_needs_reach(srd, rogue3):
    two = replace(rogue3, weapons=("Kunai", "Shortsword"))
    enc, _, _ = board_fight(srd, two, [15, 3, 3, 3], lay(goblins=("B2", "A8")))
    enc.attack(srd, "goblin-1", "Kunai")
    with pytest.raises(ActionError, match="35 ft away"):
        enc.offhand_attack(srd, "goblin-2", "Shortsword")
    assert enc.turns["Kaito"].bonus_action


# 2. A mover killed by a character's opportunity attack falls where it was leaving
def test_offer_kill_drops_mover_where_it_left(srd, barbarian3):
    enc, _, gobs = board_fight(srd, barbarian3, [15, 6, 6], lay(goblins=("B2", "H8")))
    enc.end_turn()
    enc.move(srd, "E2", confirm=True)
    gobs[0].hp = 1
    enc.take_opportunity(srd, "Goro", "Nodachi")
    assert gobs[0].hp == 0 and enc.position("goblin-1") == "B2"


# 3. A monster with no melee attack doesn't threaten
def test_no_melee_attack_no_opportunity(srd, kaito):
    enc, _k, _ = board_fight(srd, kaito, [], lay(goblins=("B2", "H8")),
                            monsters=[("shrieker-fungus", "goblin-1"), ("goblin-warrior", "goblin-2")])
    r = enc.move(srd, "A4", confirm=True)
    assert r.moved and r.provoked == () and enc.position("Kaito") == "A4"


# 4. Bodies and the Incapacitated can be passed, not stood on
def test_corpse_is_passable(srd, kaito):
    enc, _, gobs = board_fight(srd, kaito, [], lay(goblins=("B2", "H8"), walls=("B1", "B3", "B4", "B5", "B6",
                                                                                 "B7", "B8")))
    gobs[0].hp, gobs[0].dead = 0, True
    assert enc.move(srd, "C2").moved
    enc.turns["Kaito"].movement = 30
    with pytest.raises(ActionError, match="taken"):
        enc.move(srd, "B2")


# 5. Ranged spell attacks from an adjacent square count as within 5 feet
def test_adjacent_spell_attack_within_5ft(srd, wizard3):
    enc, _, gobs = board_fight(srd, wizard3, [15, 3, 6], lay(goblins=("B2", "H8")))
    add_condition(gobs[0], "prone")
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-1"]).outcomes[0]
    assert o.attack_roll.mode.value == "normal"     # Prone adjacent (Advantage) cancels the adjacent ranged Disadvantage


# 6. Slow mastery cuts the target's speed
def test_slow_cuts_speed(srd, kaito):
    bow = replace(kaito, weapons=("Sling",), weapon_masteries=("sling",))
    enc, _, _gobs = board_fight(srd, bow, [15, 3], lay(goblins=("A6", "H8")))
    enc.attack(srd, "goblin-1", "Sling")
    enc.end_turn()
    enc.start_turn()                                   # goblin-1's turn
    assert enc.turns["goblin-1"].movement == 20


# 7. Token labels never collide across monster kinds
def test_labels_unique_across_kinds(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(), monsters=[("goblin-warrior", "goblin-1"), ("gnoll-warrior", "goblin-2")])
    labels = token_labels(enc)
    assert labels["goblin-1"] != labels["goblin-2"] and {labels["goblin-1"], labels["goblin-2"]} == {"g1", "g2"}
