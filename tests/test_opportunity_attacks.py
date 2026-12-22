import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition

pytestmark = pytest.mark.usefixtures("no_feats")


def lay(party=("A1",), goblins=("B2", "H8"), walls=()):
    return {"size": [8, 8], "terrain": {"wall": list(walls)},
            "positions": {"goblin-1": goblins[0], "goblin-2": goblins[1]}, "party_start": list(party)}


WARNING = ("⚠️ Moving to A4 leaves Goblin Warrior's reach, so it can make an opportunity attack. "
           "Move anyway, or Disengage first?")


def test_warning_without_confirm(srd, kaito):
    enc, _k, _ = board_fight(srd, kaito, [], lay())
    r = enc.move(srd, "A4")
    assert not r.moved and r.provoked == ("goblin-1",) and r.notes == (WARNING,)
    assert enc.position("Kaito") == "A1" and enc.turns["Kaito"].movement == 30
    assert enc.turns["goblin-1"].reaction


def test_monster_oa_rolled_on_confirm(srd, kaito):
    enc, k, _ = board_fight(srd, kaito, [15, 4], lay())
    hp = k.hp
    r = enc.move(srd, "A4", confirm=True)
    assert r.moved and len(r.attacks) == 1 and r.attacks[0].hit and k.hp == hp - 6
    assert enc.position("Kaito") == "A4" and not enc.turns["goblin-1"].reaction


def test_character_oa_offer(srd, barbarian3):
    enc, _goro, _gobs = board_fight(srd, barbarian3, [15, 3, 4], lay())
    enc.end_turn()                                                    # goblin-1's turn
    r = enc.move(srd, "E2", confirm=True)
    assert r.moved and r.offers == ("Goro",) and enc.offers == {"Goro": "goblin-1"}
    a = enc.take_opportunity(srd, "Goro", "Nodachi")
    assert a.hit and not enc.turns["Goro"].reaction
    with pytest.raises(ActionError, match="no opportunity attack"):
        enc.take_opportunity(srd, "Goro", "Nodachi")


def test_disengage_prevents(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    enc.disengage()
    r = enc.move(srd, "A4")
    assert r.moved and r.provoked == ()


def test_two_enemies_warned_together(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(goblins=("B2", "B1")))
    r = enc.move(srd, "A4")
    assert set(r.provoked) == {"goblin-1", "goblin-2"} and "they can make opportunity attacks" in r.notes[0]


@pytest.mark.parametrize("case", ["no-reaction", "incapacitated", "dead"])
def test_oa_edge_cases(srd, kaito, case):
    enc, _, gobs = board_fight(srd, kaito, [], lay())
    if case == "no-reaction":
        enc.turns["goblin-1"].reaction = False
    elif case == "incapacitated":
        add_condition(gobs[0], "incapacitated")
    else:
        gobs[0].hp, gobs[0].dead = 0, True
    r = enc.move(srd, "A4")
    assert r.moved and r.provoked == ()


def test_mover_dropped_stops(srd, kaito):
    enc, k, _ = board_fight(srd, kaito, [15, 4], lay())
    k.hp = 1
    r = enc.move(srd, "A4", confirm=True)
    assert k.hp == 0 and enc.position("Kaito") == "A3" and r.path == ("A2", "A3")
    assert enc.turns["Kaito"].movement == 20


def test_offer_expires_after_the_movers_action(srd, barbarian3):
    enc, _goro, _ = board_fight(srd, barbarian3, [], lay())
    enc.end_turn()
    enc.move(srd, "E2", confirm=True)
    enc.dodge()                                                       # the goblin's action
    with pytest.raises(ActionError, match="no opportunity attack"):
        enc.take_opportunity(srd, "Goro", "Nodachi")


def test_addled_enemy_cant_make_opportunity_attacks(srd, kaito):
    enc, _, gobs = board_fight(srd, kaito, [], lay())
    gobs[0].effects.add("addled")
    assert enc.move(srd, "A4").moved
