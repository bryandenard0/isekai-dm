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


def walled(walls=(), rubble=(), w=8, h=8):
    b = Board(w, h, {}, {})
    for name in walls:
        b.terrain[b.square(name)] = "wall"
    for name in rubble:
        b.terrain[b.square(name)] = "rubble"
    return b


def path_names(result):
    return [str(s) for s in result[1]]


def test_straight_and_diagonal_cost():
    from isekai_dm.combat.board import shortest_path
    b = walled()
    assert shortest_path(b, b.square("A1"), b.square("A4"), blocked=frozenset())[0] == 15
    cost, path = shortest_path(b, b.square("A1"), b.square("D4"), blocked=frozenset())
    assert cost == 15 and [str(s) for s in path] == ["B2", "C3", "D4"]


def test_rubble_costs_double():
    from isekai_dm.combat.board import shortest_path, step_cost
    b = walled(rubble=("B1",))
    assert step_cost(b, b.square("B1")) == 10 and step_cost(b, b.square("C1")) == 5
    assert shortest_path(b, b.square("A1"), b.square("B1"), blocked=frozenset())[0] == 10
    assert shortest_path(b, b.square("A1"), b.square("C1"), blocked=frozenset())[0] == 10   # around via B2


def test_walls_force_a_detour():
    from isekai_dm.combat.board import shortest_path
    b = walled(walls=("C1", "C2", "C3", "C5", "C6", "C7", "C8"))           # a gap at C4
    cost, path = shortest_path(b, b.square("A1"), b.square("E1"), blocked=frozenset())
    assert "C4" in [str(s) for s in path] and cost == 30


def test_no_corner_cutting():
    from isekai_dm.combat.board import neighbors
    b = walled(walls=("B1", "A2"))
    assert b.square("B2") not in neighbors(b, b.square("A1"))
    assert b.square("B2") in neighbors(walled(walls=("B1",)), b.square("A1"))


def test_enemy_squares_block():
    from isekai_dm.combat.board import shortest_path
    b = walled(walls=("B1", "B3"))
    around = shortest_path(b, b.square("A2"), b.square("C2"), blocked=frozenset({b.square("B2")}))
    assert around[0] == 20 and "B2" not in [str(s) for s in around[1]]                 # around the wall end at B4
    assert shortest_path(b, b.square("A2"), b.square("C2"), blocked=frozenset())[0] == 10


def test_no_path():
    from isekai_dm.combat.board import shortest_path
    b = walled(walls=("B1", "B2", "A2"))
    assert shortest_path(b, b.square("A1"), b.square("H8"), blocked=frozenset()) is None


def test_reachable_respects_budget_and_occupied():
    from isekai_dm.combat.board import reachable
    b = walled(rubble=("B1",))
    got = reachable(b, b.square("A1"), 10, blocked=frozenset(), occupied=frozenset({b.square("A2")}))
    names = {str(s): c for s, c in got.items()}
    assert names == {"B1": 10, "B2": 5, "C3": 10, "A3": 10, "B3": 10, "C1": 10, "C2": 10}
