import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_board_image import SRD, encounter

from isekai_dm.combat.board import shortest_path
from isekai_dm.present.board_overlay import overlay_for


def sq(enc, text):
    return enc.board.square(text)


def test_reach_follows_the_engines_paths():
    enc = encounter(terrain={"wall": ["B1", "B2", "B3", "B4"], "rubble": ["A6"]}, positions={"g-1": "H8"},
                    starts=("A1", "C8"))
    o = overlay_for(enc, SRD, "Kaito", [])
    assert sq(enc, "A5") in o.reach               # down the side of the wall: 20 ft
    assert sq(enc, "C1") not in o.reach           # around the wall is 35 ft, past Kaito's 30
    assert sq(enc, "A7") in o.reach               # around the rubble at A6, through B6: 30 ft
    assert sq(enc, "A8") not in o.reach           # 35 ft either way
    assert sq(enc, "B2") not in o.reach and sq(enc, "A1") not in o.reach


def test_enemy_reach_and_only_enemies_in_sight():
    enc = encounter(positions={"g-1": "D4"})
    o = overlay_for(enc, SRD, "Kaito", [])
    assert sq(enc, "C3") in o.threat and sq(enc, "E5") in o.threat and sq(enc, "B4") not in o.threat
    blind = encounter(positions={"g-1": "F4"}, terrain={"wall": [f"D{r}" for r in range(1, 9)]})
    assert overlay_for(blind, SRD, "Kaito", []).threat == frozenset()


def test_the_planned_move_and_the_hide_line():
    enc = encounter(positions={"g-1": "H8"})
    o = overlay_for(enc, SRD, "Kaito", [{"kind": "move", "square": "D4"}, {"kind": "dodge"}])
    cost, path = shortest_path(enc.board, sq(enc, "A4"), sq(enc, "D4"), blocked=enc._enemy_squares(
        enc.combatants["Kaito"]))
    assert (o.cost, o.path) == (cost, path) == (15, o.path)
    assert o.hide_line == enc.can_hide(SRD, "Kaito")[1]


def test_the_overlay_on_the_image():
    from test_board_image import image, names

    from isekai_dm.present.board_image import center, render_board_image
    pytest.importorskip("PIL")
    enc = encounter(positions={"g-1": "F4"})
    o = overlay_for(enc, SRD, "Kaito", [{"kind": "move", "square": "C6"}])
    plain = image(render_board_image(enc, names(enc), viewer="Kaito"))
    img = image(render_board_image(enc, names(enc), viewer="Kaito", overlay=o))
    r, g, b = img.getpixel(center(sq(enc, "B1")))
    assert b > r and b > g                                       # reachable: tinted blue
    x, y = center(sq(enc, "G3"))
    stripes = {img.getpixel((x + dx, y + dy)) for dx in range(-20, 20, 3) for dy in range(-20, 20, 3)}
    assert any(px[0] > px[2] + 40 for px in stripes)             # threatened: red stripes
    assert img.getpixel(center(sq(enc, "B5"))) != plain.getpixel(center(sq(enc, "B5")))   # the arrow passes
