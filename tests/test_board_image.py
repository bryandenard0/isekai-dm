import io
import random

import pytest

from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat.board import board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.srd import load_srd

Image = pytest.importorskip("PIL.Image")
from isekai_dm.present.board_image import (
    CELL,
    FLOOR,
    MARGIN,
    RUBBLE,
    WALL,
    WATER,
    center,
    render_board_image,
)

SRD = load_srd()


def encounter(size=(8, 8), terrain=None, positions=None, starts=("A4", "A5"), party=("kaito", "mira"),
              monsters=(("Goblin Warrior", "g-1"),)):
    fighters = [from_character(SRD, build_pregen(SRD, k), protected=True) for k in party]
    enemies = [from_monster(SRD, m, combatant_id=cid) for m, cid in monsters]
    cs = [*fighters, *enemies]
    board = board_from_layout({"size": list(size), "terrain": terrain or {}, "positions": positions or {"g-1": "F3"},
                               "party_start": list(starts)}, cs)
    return Encounter(cs, random.Random(2), board=board, nonlethal=True)


def names(enc):
    return {cid: c.name for cid, c in enc.combatants.items()}


def image(data: bytes):
    return Image.open(io.BytesIO(data)).convert("RGB")


def pixel(img, square: str, enc, dx=0, dy=0):
    x, y = center(enc.board.square(square))
    return img.getpixel((x + dx, y + dy))


@pytest.mark.parametrize("size", [(8, 8), (10, 8), (12, 12)])
def test_a_png_sized_to_the_board(size):
    enc = encounter(size=size, positions={"g-1": "H3"})
    data = render_board_image(enc, names(enc))
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    img = image(data)
    assert img.width >= MARGIN + size[0] * CELL and img.height > MARGIN + size[1] * CELL


def test_terrain_colors():
    enc = encounter(terrain={"wall": ["D2"], "rubble": ["D6"], "water": ["E6"], "fog": ["B8"]})
    img = image(render_board_image(enc, names(enc)))
    assert pixel(img, "D2", enc) == WALL
    assert pixel(img, "D6", enc) == RUBBLE
    assert pixel(img, "E6", enc) == WATER
    assert pixel(img, "C8", enc) == FLOOR
    fog = pixel(img, "B8", enc)
    assert fog != FLOOR and all(f > c for f, c in zip(fog, FLOOR, strict=True))   # pale grey over the floor


def test_the_same_fight_draws_the_same_bytes():
    enc = encounter(terrain={"wall": ["D2", "D3"]})
    assert render_board_image(enc, names(enc)) == render_board_image(enc, names(enc))


def test_the_key_lists_only_this_boards_terrain():
    from isekai_dm.present.board_image import _key_line, _kinds
    enc = encounter(terrain={"wall": ["D2"], "fog": ["B8"]})
    assert _key_line(_kinds(enc), []) == "Key: wall · fog"


# --- Task 2: tokens ------------------------------------------------------------------------------

from isekai_dm.present.board_image import (
    BAR_AMBER,
    BAR_GREEN,
    BAR_RED,
    GOLD,
    GREY,
    RADIUS,
    RED,
    legend_lines,
    token_center,
)


def at(img, enc, square, dx, dy):
    x, y = token_center(enc.board.square(square))
    return img.getpixel((x + dx, y + dy))


def ring(img, enc, square):
    return at(img, enc, square, RADIUS - 2, 0)


def bar(img, enc, square):
    return at(img, enc, square, -RADIUS + 1, RADIUS + 6)


def test_rings_gold_for_the_party_and_red_for_enemies():
    enc = encounter()
    img = image(render_board_image(enc, names(enc)))
    assert ring(img, enc, "A4") == GOLD and ring(img, enc, "F3") == RED


def test_hp_bar_colors():
    enc = encounter()
    enc.combatants["Kaito"].hp = enc.combatants["Kaito"].max_hp
    enc.combatants["Mira"].hp = enc.combatants["Mira"].max_hp // 2
    enc.combatants["g-1"].hp = 2
    img = image(render_board_image(enc, names(enc)))
    assert bar(img, enc, "A4") == BAR_GREEN and bar(img, enc, "A5") == BAR_AMBER and bar(img, enc, "F3") == BAR_RED


def test_down_tokens_are_grey():
    enc = encounter()
    for cid in ("Kaito", "g-1"):
        c = enc.combatants[cid]
        c.hp, c.knocked_out = 1, True
        c.conditions.add("unconscious")
    img = image(render_board_image(enc, names(enc)))
    assert ring(img, enc, "A4") == GREY and ring(img, enc, "F3") == GREY


def test_the_glow_only_on_those_still_to_plan():
    enc = encounter()
    plain = image(render_board_image(enc, names(enc)))
    lit = image(render_board_image(enc, names(enc), waiting=("Kaito",)))
    halo = (0, -RADIUS - 5)
    assert at(lit, enc, "A4", *halo) != at(plain, enc, "A4", *halo)
    assert at(lit, enc, "A5", 0, -RADIUS - 5) == at(plain, enc, "A5", 0, -RADIUS - 5)


def test_hidden_means_hidden_on_the_image():
    enc = encounter(terrain={"fog": ["A3", "B3"]})
    enc.board.positions["Kaito"] = enc.board.square("B3")
    enc.hide_totals["Kaito"] = 20
    enc.known["enemy"]["Kaito"] = enc.board.square("A3")
    public = image(render_board_image(enc, names(enc)))
    own = image(render_board_image(enc, names(enc), viewer="Kaito"))
    assert ring(public, enc, "B3") != GOLD                     # nothing at his true square
    assert ring(public, enc, "A3") not in (GOLD, RED)          # a faded ? where he was last heard
    assert ring(own, enc, "B3") == GOLD                        # his own view: there, with a dashed ring
    assert "? Kaito (hidden)" in legend_lines(enc, names(enc), None)
    assert any(line.endswith("(hidden)") and line.startswith("Ka ") for line in legend_lines(enc, names(enc), "Kaito"))


# --- Plan 16: faces and tiles -----------------------------------------------------------------------------

def art(color, size=128):
    out = io.BytesIO()
    Image.new("RGB", (size, size), color).save(out, format="PNG")
    return out.getvalue()


TEAL, PLUM = (20, 160, 150), (120, 40, 120)


def drawn(enc, **kw):
    return image(render_board_image(enc, names(enc), **kw))


def test_without_art_nothing_changes():
    enc = encounter(terrain={"wall": ["D2"], "water": ["D6"]})
    assert render_board_image(enc, names(enc), faces={}, tiles={}) == render_board_image(enc, names(enc))


def test_a_face():
    enc = encounter()
    enc.combatants["Kaito"].hp = enc.combatants["Kaito"].max_hp
    plain, img = drawn(enc, waiting=("Kaito",)), drawn(enc, waiting=("Kaito",), faces={"Kaito": art(TEAL)})
    assert at(img, enc, "A4", 4, 4) == TEAL and at(img, enc, "A4", 0, 14) == TEAL
    assert ring(img, enc, "A4") == GOLD and bar(img, enc, "A4") == BAR_GREEN
    assert at(img, enc, "A4", 0, -RADIUS - 5) == at(plain, enc, "A4", 0, -RADIUS - 5)      # the glow
    x, y = token_center(enc.board.square("A4"))
    tag = img.crop((x - RADIUS - 4, y - RADIUS - 4, x - 2, y - 6))
    assert min(sum(p) for _, p in tag.getcolors(9999)) < 250                             # dark letters on it
    other = (*center(enc.board.square("A5")), CELL // 2)
    box = (other[0] - other[2], other[1] - other[2], other[0] + other[2], other[1] + other[2])
    assert img.crop(box).tobytes() == plain.crop(box).tobytes()                          # Mira is as she was


def test_a_broken_face_is_no_face():
    enc = encounter()
    assert render_board_image(enc, names(enc), faces={"Kaito": b"junk"}) == render_board_image(enc, names(enc))


def test_a_fallen_face_is_grey():
    enc = encounter()
    c = enc.combatants["Kaito"]
    c.hp, c.knocked_out = 1, True
    c.conditions.add("unconscious")
    img = drawn(enc, faces={"Kaito": art(TEAL)})
    r, g, b = at(img, enc, "A4", 4, 4)
    assert r == g == b and ring(img, enc, "A4") == GREY
    x, y = token_center(enc.board.square("A4"))
    mark = img.crop((x + RADIUS - 8, y - RADIUS - 6, x + RADIUS + 6, y - RADIUS + 10))
    assert min(sum(p) for _, p in mark.getcolors(9999)) < 250


def test_a_hidden_face_is_never_drawn():
    enc = encounter(terrain={"fog": ["A3", "B3"]})
    enc.board.positions["Kaito"] = enc.board.square("B3")
    enc.hide_totals["Kaito"] = 20
    enc.known["enemy"]["Kaito"] = enc.board.square("A3")
    face = {"Kaito": art(TEAL)}
    for viewer in (None, "Mira", "g-1"):
        assert (render_board_image(enc, names(enc), viewer=viewer, faces=face)
                == render_board_image(enc, names(enc), viewer=viewer))
    assert at(drawn(enc, viewer="Kaito", faces=face), enc, "B3", 4, 4) == TEAL


def test_tiles():
    enc = encounter(terrain={"wall": ["D2"], "rubble": ["D6"], "water": ["E6"]})
    from isekai_dm.combat.sight import Zone
    from isekai_dm.present.board_text import ZONE_TERRAIN
    enc.zones = [Zone(kind=next(k for k, v in ZONE_TERRAIN.items() if v == kind),
                      squares={enc.board.square(sq)})
                 for kind, sq in (("ice", "F6"), ("fog", "B8"), ("darkness", "C8"))]
    colors = {"floor": (200, 200, 180), "wall": (50, 40, 40), "rubble": (140, 100, 70), "water": (60, 120, 200),
              "ice": (190, 230, 250)}
    tiles = {k: art(c, 64) for k, c in colors.items()}
    plain, img = drawn(enc), drawn(enc, tiles=tiles)
    for square, kind in (("D2", "wall"), ("D6", "rubble"), ("E6", "water"), ("F6", "ice"), ("G7", "floor")):
        assert pixel(img, square, enc) == colors[kind], square
    fog = pixel(img, "B8", enc)
    assert fog != colors["floor"] and all(f > c for f, c in zip(fog, colors["floor"], strict=True))
    assert pixel(img, "C8", enc) == pixel(plain, "C8", enc)                       # darkness has no tile
    x, y = center(enc.board.square("G7"))
    assert img.getpixel((x + CELL // 2, y)) == plain.getpixel((x + CELL // 2, y))  # the grid is still there
    less = drawn(enc, tiles={"floor": tiles["floor"]})
    assert pixel(less, "D2", enc) == WALL and pixel(less, "D6", enc) == RUBBLE


def test_loose_stones_use_the_rubble_tile():
    from isekai_dm.present.board_image import TILE_OF
    assert TILE_OF["stones"] == "rubble" and TILE_OF["fog"] == TILE_OF[None] == "floor"
