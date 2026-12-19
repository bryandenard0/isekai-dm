import pytest

from isekai_dm.combat.areas import area_squares, describe_area, parse_aim
from isekai_dm.combat.board import Board, BoardError, Square


def sq(text: str) -> Square:
    return BOARD.square(text)


def names(squares) -> set[str]:
    return {str(s) for s in squares}


BOARD = Board(12, 12)


def test_cone_15_east():
    got = area_squares(BOARD, "cone", 15, origin=sq("E5"), aim="E")
    assert names(got) == {"F5", "G4", "G5", "G6", "H4", "H5", "H6"}


def test_cone_15_north():
    got = area_squares(BOARD, "cone", 15, origin=sq("E5"), aim="N")
    assert names(got) == {"E4", "D3", "E3", "F3", "D2", "E2", "F2"}


def test_cone_15_northeast():
    got = area_squares(BOARD, "cone", 15, origin=sq("E5"), aim="NE")
    # the 3x3 block up and right of E5, minus its two far side corners (H4 and F2)
    assert names(got) == {"F4", "G4", "F3", "G3", "H3", "G2", "H2"}
    assert sq("E5") not in got


def test_cone_15_southwest_mirrors():
    got = area_squares(BOARD, "cone", 15, origin=sq("E5"), aim="SW")
    assert names(got) == {"D6", "C6", "D7", "C7", "B7", "C8", "B8"}


def test_cube_15_from_caster_each_way():
    north = area_squares(BOARD, "cube", 15, origin=sq("E5"), aim="N")
    assert names(north) == {"D4", "E4", "F4", "D3", "E3", "F3", "D2", "E2", "F2"}
    east = area_squares(BOARD, "cube", 15, origin=sq("E5"), aim="E")
    assert names(east) == {"F4", "G4", "H4", "F5", "G5", "H5", "F6", "G6", "H6"}
    ne = area_squares(BOARD, "cube", 15, origin=sq("E5"), aim="NE")
    assert names(ne) == {"F4", "G4", "H4", "F3", "G3", "H3", "F2", "G2", "H2"}
    assert all(sq("E5") not in s for s in (north, east, ne))


def test_cube_20_from_caster_shifts_east_and_south():
    north = area_squares(BOARD, "cube", 20, origin=sq("E5"), aim="N")
    assert {s.col for s in north} == {3, 4, 5, 6}  # D..G: the extra column goes east
    west = area_squares(BOARD, "cube", 20, origin=sq("E5"), aim="W")
    assert {s.row for s in west} == {3, 4, 5, 6}  # rows 4..7: the extra row goes south


def test_cube_20_from_point():
    got = area_squares(BOARD, "cube", 20, origin=sq("E5"))
    assert len(got) == 16
    assert min(got) == sq("E5") and sq("H8") in got and sq("D5") not in got


def test_sphere_sizes():
    assert len(area_squares(BOARD, "sphere", 5, origin=sq("E5"))) == 9
    assert len(area_squares(BOARD, "sphere", 10, origin=sq("E5"))) == 25
    assert len(area_squares(BOARD, "sphere", 20, origin=sq("E5"))) == 81
    assert sq("E5") in area_squares(BOARD, "sphere", 5, origin=sq("E5"))
    corner = area_squares(BOARD, "sphere", 10, origin=sq("A1"))
    assert names(corner) == {"A1", "B1", "C1", "A2", "B2", "C2", "A3", "B3", "C3"}


def test_cylinder_is_a_sphere_from_above():
    assert area_squares(BOARD, "cylinder", 5, origin=sq("E5")) == area_squares(BOARD, "sphere", 5, origin=sq("E5"))


def test_line_and_emanation():
    line = area_squares(BOARD, "line", 30, origin=sq("E5"), aim="E")
    assert names(line) == {"F5", "G5", "H5", "I5", "J5", "K5"}
    clipped = area_squares(BOARD, "line", 30, origin=sq("J5"), aim="E")
    assert names(clipped) == {"K5", "L5"}
    em = area_squares(BOARD, "emanation", 10, origin=sq("E5"))
    assert len(em) == 24 and sq("E5") not in em


def test_self_shapes_need_aim():
    with pytest.raises(BoardError, match="aim"):
        area_squares(BOARD, "cone", 15, origin=sq("E5"))


def test_parse_aim():
    assert parse_aim("ne") == "NE"
    assert parse_aim(" E ") == "E"
    with pytest.raises(BoardError, match="N, NE, E, SE, S, SW, W, NW"):
        parse_aim("up")


def test_describe_area():
    assert describe_area("cone", 15, origin=sq("E5"), aim="E", caster="Rin") == "a 15-foot Cone east from Rin"
    assert describe_area("cube", 15, origin=sq("E5"), aim="NW", caster="Rin") == "a 15-foot Cube northwest from Rin"
    assert describe_area("sphere", 10, origin=sq("E5")) == "a 10-foot-radius Sphere around E5"
    assert describe_area("cylinder", 5, origin=sq("E5")) == "a 5-foot-radius Cylinder around E5"
    assert describe_area("cube", 20, origin=sq("E5")) == "a 20-foot Cube from E5"
    assert describe_area("line", 30, origin=sq("E5"), aim="E", caster="Rin") == "a 30-foot Line east from Rin"
    assert describe_area("emanation", 10, origin=sq("E5"), caster="Rin") == "a 10-foot Emanation from Rin"
