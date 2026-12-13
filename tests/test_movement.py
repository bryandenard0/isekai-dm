import pytest
from helpers import board_fight, fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition


def lay(walls=(), party=("A1",), goblins=("H8", "H7"), rubble=(), size=(8, 8)):
    return {"size": list(size), "terrain": {"wall": list(walls), "rubble": list(rubble)},
            "positions": {"goblin-1": goblins[0], "goblin-2": goblins[1]}, "party_start": list(party)}


def test_move_and_copy(srd, kaito):
    enc, _k, _ = board_fight(srd, kaito, [], lay())
    r = enc.move(srd, "a4")
    assert r.moved and r.cost == 15 and r.left == 15 and r.path == ("A2", "A3", "A4")
    assert r.notes == ("🏃 Kaito moves to A4 (15 ft, 15 ft left).",)
    assert enc.position("Kaito") == "A4" and enc.turns["Kaito"].movement == 15 and enc.turns["Kaito"].moved


def test_difficult_terrain_note(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(rubble=("A2",), walls=("B1", "B2", "B3")))
    r = enc.move(srd, "A3")
    assert r.cost == 15 and "Difficult terrain costs double." in r.notes


def test_detour_cost(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(walls=("B1", "B2", "B3")))
    r = enc.move(srd, "C2")
    assert r.cost == 25 and r.left == 5 and "B4" in r.path


def test_through_ally_not_onto(srd, kaito, barbarian3):
    enc, _, _ = board_fight(srd, kaito, [], lay(walls=("B1", "B2", "B3", "B4"), party=("A1", "A2")),
                            allies=[barbarian3])
    assert enc.move(srd, "A3").cost == 10
    enc.turns["Kaito"].movement = 30
    with pytest.raises(ActionError, match="A2 is taken by Goro"):
        enc.move(srd, "A2")


@pytest.mark.parametrize("to, layout_kw, match", [
    ("B1", {"walls": ("B1",)}, "B1 is a wall."),
    ("H8", {}, "H8 is taken by Goblin Warrior."),
    ("H6", {"walls": ("G5", "G6", "G7", "H5", "H7")}, "There's no path to H6."),
    ("H1", {}, "H1 is 35 ft away by the shortest path; Kaito has 30 ft of movement left."),
    ("Z1", {}, "Z1"),
])
def test_refusals_move_nothing(srd, kaito, to, layout_kw, match):
    kw = {"goblins": ("H8", "A8")} if to == "H6" else {}
    enc, _, _ = board_fight(srd, kaito, [], lay(**{**kw, **layout_kw}))
    with pytest.raises(ActionError, match=match):
        enc.move(srd, to)
    assert enc.position("Kaito") == "A1" and enc.turns["Kaito"].movement == 30 and not enc.turns["Kaito"].moved


def test_speed_zero(srd, kaito):
    enc, k, _ = board_fight(srd, kaito, [], lay())
    add_condition(k, "grappled")
    with pytest.raises(ActionError, match=r"Kaito can't move right now \(speed 0\)."):
        enc.move(srd, "A2")


def test_dash_adds_movement(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(size=(8, 12), goblins=("H12", "H11")))
    enc.dash()
    r = enc.move(srd, "A11")
    assert r.cost == 50 and r.left == 10


def test_steady_aim_after_move_refused(srd, rogue3):
    enc, _, _ = board_fight(srd, rogue3, [], lay())
    enc.move(srd, "A2")
    with pytest.raises(ActionError, match="already moved"):
        enc.steady_aim()


def test_no_board_no_move(srd, kaito):
    enc, _, _ = fight(srd, kaito, [])
    with pytest.raises(ActionError, match="This fight has no board."):
        enc.move(srd, "A2")
