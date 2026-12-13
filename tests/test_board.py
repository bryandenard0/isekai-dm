import pytest

from isekai_dm.combat.board import Board, BoardError, Square, board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster


def combatants(srd, kaito, goblins=2):
    return [from_character(srd, kaito)] + [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}")
                                           for i in range(1, goblins + 1)]


def layout(**over):
    base = {"size": [10, 8], "terrain": {"wall": ["C3", "C4"], "rubble": ["E5"]},
            "positions": {"goblin-1": "H2", "goblin-2": "H6"}, "party_start": ["A3", "A4"]}
    return {**base, **over}


def test_square_names():
    b = Board(12, 12, {}, {})
    assert b.square("e5") == Square(4, 4) and str(Square(4, 4)) == "E5"
    assert b.square("L12") == Square(11, 11)


def test_distance():
    b = Board(8, 8, {}, {})
    assert b.distance(b.square("A1"), b.square("C2")) == 10
    assert b.distance(b.square("A1"), b.square("A1")) == 0
    assert b.distance(b.square("A1"), b.square("D4")) == 15


def test_layout_builds(srd, kaito):
    b = board_from_layout(layout(), combatants(srd, kaito))
    assert (b.width, b.height) == (10, 8)
    assert b.terrain_at(b.square("C3")) == "wall" and b.terrain_at(b.square("E5")) == "rubble"
    assert b.terrain_at(b.square("A1")) is None
    assert str(b.positions["Kaito"]) == "A3" and str(b.positions["goblin-2"]) == "H6"
    assert b.occupant(b.square("H2")) == "goblin-1" and b.occupant(b.square("B2")) is None
    assert b.distance_between("Kaito", "goblin-1") == 35


@pytest.mark.parametrize("over, match", [
    ({"size": [7, 8]}, "8 to 12"),
    ({"size": [13, 8]}, "8 to 12"),
    ({"terrain": {"wall": ["Z9"]}}, "Z9"),
    ({"terrain": {"wall": ["E13"]}}, "E13"),
    ({"terrain": {"wall": ["5E"]}}, "5E"),
    ({"terrain": {"wall": ["C3"], "rubble": ["C3"]}}, "two terrain"),
    ({"terrain": {"lava": ["C3"]}}, "lava"),
    ({"terrain": {"wall": ["H2"]}}, "wall"),
    ({"positions": {"goblin-1": "H2", "goblin-2": "H2"}}, "already"),
    ({"positions": {"goblin-1": "H2", "goblin-2": "H6", "orc-9": "B1"}}, "orc-9"),
    ({"positions": {"goblin-1": "H2"}}, "goblin-2"),
    ({"party_start": []}, "party_start"),
])
def test_layout_errors(srd, kaito, over, match):
    with pytest.raises(BoardError, match=match):
        board_from_layout(layout(**over), combatants(srd, kaito))
