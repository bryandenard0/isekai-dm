import random

from isekai_dm.combat.board import COVER, COVER_BONUS, Board, Square, cover, has_line_of_sight, segment_squares


def S(c, r):
    return Square(c, r)


def walls(*squares, w=10, h=10):
    return Board(w, h, {s: "wall" for s in squares})


def test_constants():
    assert COVER == ("none", "half", "three-quarters", "total")
    assert COVER_BONUS == {"none": 0, "half": 2, "three-quarters": 5}


def test_open_field_no_cover():
    c = cover(walls(), S(0, 0), S(5, 3))
    assert (c.level, c.walls, c.creatures) == ("none", (), ())
    assert has_line_of_sight(walls(), S(0, 0), S(5, 3))


def test_wall_between_total():
    b = walls(*[S(3, r) for r in range(10)])
    assert cover(b, S(0, 4), S(6, 4)).level == "total"
    assert not has_line_of_sight(b, S(0, 4), S(6, 4))


def test_half_cover_from_a_corner():
    # A single pillar in the line: the lines along its top and bottom edges get past it.
    c = cover(walls(S(2, 0)), S(0, 0), S(4, 0))
    assert c.level == "half"
    assert c.walls == (S(2, 0),)


def test_seam_between_two_walls_blocks():
    # The line along the seam between two stacked wall squares is inside the wall, not along its edge.
    b = walls(S(2, 0), S(2, 1), S(2, 2))
    assert cover(b, S(0, 1), S(4, 1)).level == "total"


def test_edges_and_corners_dont_block():
    assert cover(walls(S(1, 1)), S(0, 0), S(2, 0)).level == "none"  # lines run along the wall's top edge
    assert cover(walls(S(1, 0), S(0, 1)), S(0, 0), S(1, 1)).level == "none"  # a diagonal gap


def test_symmetry_of_total_cover():
    rng = random.Random(3)
    for _ in range(20):
        b = walls(*{S(rng.randrange(10), rng.randrange(10)) for _ in range(12)})
        a, t = S(rng.randrange(10), rng.randrange(10)), S(rng.randrange(10), rng.randrange(10))
        if a in b.terrain or t in b.terrain or a == t:
            continue
        assert (cover(b, a, t).level == "total") == (cover(b, t, a).level == "total")


def test_creature_gives_half_at_most():
    c = cover(walls(), S(0, 0), S(4, 0), creatures=frozenset({S(2, 0)}))
    assert (c.level, c.creatures) == ("half", (S(2, 0),))
    column = walls(*[S(2, r) for r in range(10)])
    assert cover(column, S(0, 0), S(4, 0), creatures=frozenset({S(1, 0)})).level == "total"
    pillar = walls(S(2, 0))
    assert cover(pillar, S(0, 0), S(5, 0), creatures=frozenset({S(3, 0)})).level == "half"


def test_adjacent_no_creature_cover():
    assert cover(walls(), S(0, 0), S(1, 0), creatures=frozenset({S(0, 1), S(1, 1)})).level == "none"


def test_segment_squares_diagonal():
    assert segment_squares(S(0, 0), S(2, 2)) == [S(1, 1)]
    assert segment_squares(S(0, 0), S(3, 0)) == [S(1, 0), S(2, 0)]
    assert segment_squares(S(0, 0), S(2, 1)) == [S(1, 0), S(1, 1)]
    assert segment_squares(S(0, 0), S(1, 0)) == []


def test_three_quarters():
    # From A1's corner (1,0), only the line to E3's top-right corner slips past C2's corner point.
    c = cover(walls(S(2, 1), S(2, 2)), S(0, 0), S(4, 2))
    assert c.level == "three-quarters"
    assert c.walls == (S(2, 1),)


def test_board_edge_counts_as_solid_for_seams():
    column = walls(*[S(2, r) for r in range(10)])
    assert cover(column, S(0, 0), S(4, 0)).level == "total"
