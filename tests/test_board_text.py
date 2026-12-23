from helpers import board_fight

from isekai_dm.present.board_text import render_board_text, token_labels


def lay():
    return {"size": [8, 8], "terrain": {"wall": ["D2", "D3", "D4"], "rubble": ["B6"]},
            "positions": {"goblin-1": "F3", "goblin-2": "G7"}, "party_start": ["A3"]}


NAMES = {"Kaito": "Kaito", "goblin-1": "Goblin 1", "goblin-2": "Goblin 2"}

EXPECTED = """\
    A  B  C  D  E  F  G  H 
 1  ·  ·  ·  ·  ·  ·  ·  · 
 2  ·  ·  · ███ ·  ·  ·  · 
 3 Ka  ·  · ███ · g1  ·  · 
 4  ·  ·  · ███ ·  ·  ·  · 
 5  ·  ·  ·  ·  ·  ·  ·  · 
 6  ·  ▒  ·  ·  ·  ·  ·  · 
 7  ·  ·  ·  ·  ·  · g2  · 
 8  ·  ·  ·  ·  ·  ·  ·  · 

Ka Kaito 9/9 HP
g1 Goblin 1 10/10 HP
g2 Goblin 2 10/10 HP
Key: ███ wall · ▒ rubble
Turn: Kaito (30 ft of movement left)"""


def test_render_small_board(srd, kaito):
    enc, k, _ = board_fight(srd, kaito, [], lay())
    k.hp = k.max_hp = 9
    assert render_board_text(enc, NAMES) == EXPECTED


def test_label_collisions(srd, kaito, barbarian3):
    from dataclasses import replace
    kana = replace(barbarian3, name="Kana")
    layout = {**lay(), "party_start": ["A3", "A4"]}
    enc, _, _ = board_fight(srd, kaito, [], layout, allies=[kana])
    assert token_labels(enc) == {"Kaito": "Ka", "Kana": "Kn", "goblin-1": "g1", "goblin-2": "g2"}


def test_dead_marker(srd, kaito):
    enc, _, gobs = board_fight(srd, kaito, [], lay())
    gobs[0].hp, gobs[0].dead = 0, True
    text = render_board_text(enc, NAMES)
    assert " 3 Ka  ·  · ███ ·  ✝  ·  · " in text and "g1 Goblin 1 (dead)" in text


# --- hidden views (Plan 3b) ---------------------------------------------------------------------
import random

from isekai_dm.combat.board import Square
from isekai_dm.combat.sight import torch

COLUMN = {"wall": [f"C{r}" for r in range(1, 9)]}


def hidden_lay(g1="E3", g2="E4"):
    return {"size": [12, 8], "party_start": ["A1"], "positions": {"goblin-1": g1, "goblin-2": g2}, "terrain": COLUMN}


def hide_kaito(srd, kaito, total=25, **kw):
    enc, hero, foes = board_fight(srd, kaito, [20], hidden_lay(**kw))
    assert enc.hide(srd).success
    enc.hide_totals["Kaito"] = total
    return enc, hero, foes


def test_public_view_shows_question_mark(srd, kaito):
    enc, _, _ = hide_kaito(srd, kaito)
    enc.move(srd, "A3")  # unheard: the "?" stays where he was last seen
    text = render_board_text(enc, NAMES).splitlines()
    assert text[1] == " 1 " + " ? " + " · " + "███" + " · " * 9
    assert text[3] == " 3 " + " · " * 2 + "███" + " · " + "g1 " + " · " * 7
    assert "? Kaito (hidden)" in text and not any(line.startswith("Ka ") for line in text)
    assert any(line.startswith("Key: ") and "? last seen or heard" in line for line in text)


def test_private_view_shows_true_square(srd, kaito):
    enc, hero, _ = hide_kaito(srd, kaito)
    enc.move(srd, "A3")
    text = render_board_text(enc, NAMES, viewer="Kaito").splitlines()
    assert text[3].startswith(" 3 Ka ")
    assert f"Ka Kaito {hero.hp}/{hero.max_hp} HP (hidden)" in text


def test_heard_enemy_shows_question_mark(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [], hidden_lay())
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 14
    enc.known["party"]["goblin-1"] = Square(4, 0)
    text = render_board_text(enc, NAMES).splitlines()
    assert text[1].endswith(" ? " + " · " * 7) and "? Goblin 1 (hidden)" in text
    assert "g1 " not in text[3]


def test_unheard_enemy_not_drawn(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [], hidden_lay())
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 14
    text = render_board_text(enc, NAMES)
    assert "g1" not in text and "Goblin 1" not in text and " ? " not in text


def test_torch_legend(srd, kaito, mira):
    enc, _, _ = board_fight(srd, kaito, [], {**hidden_lay(), "party_start": ["A1", "B1"]}, allies=[mira])
    enc.lights = [torch(carrier="Mira"), torch(square=Square(1, 4))]
    text = render_board_text(enc, {**NAMES, "Mira": "Mira"}).splitlines()
    assert "🔥 torch: Mira" in text and "🔥 torch at B5" in text


def test_public_view_never_leaks(srd, kaito):
    enc, hero, _ = hide_kaito(srd, kaito, total=9, g1="E8", g2="L1")
    rng = random.Random(5)
    heard = 0
    for _ in range(30):
        here = enc.board.positions["Kaito"]
        steps = [Square(c, r) for c in (here.col - 1, here.col, here.col + 1) for r in (here.row - 1, here.row, here.row + 1)
                 if 0 <= c <= 1 and 0 <= r <= 7 and Square(c, r) != here]
        enc.turns["Kaito"].movement = 30
        notes = enc.move(srd, str(rng.choice(steps))).notes
        heard += any("hears" in n for n in notes)
        assert "Kaito" in enc.hide_totals
        text = render_board_text(enc, NAMES)
        lines = text.splitlines()
        assert not any(line.startswith("Ka ") for line in lines) and f"Kaito {hero.hp}/{hero.max_hp}" not in text
        true, known = enc.board.positions["Kaito"], enc.known["enemy"]["Kaito"]
        cell = lines[1 + true.row][3 + 3 * true.col: 6 + 3 * true.col]
        assert cell == (" ? " if true == known else " · ")
    assert 0 < heard < 30


# --- Plan 3c: spell areas, zones and magical light on the text board ----------------------------------

def test_area_overlay(srd, kaito):
    from isekai_dm.combat.areas import area_squares

    enc, _, _ = board_fight(srd, kaito, [], lay())
    cone = area_squares(enc.board, "cone", 15, origin=enc.board.square("A3"), aim="E")  # B3, C2-C4, D2-D4
    text = render_board_text(enc, NAMES, area=cone)
    rows = text.splitlines()
    assert rows[3] == " 3 Ka  *  * ███ · g1  ·  · "
    assert rows[2] == " 2  ·  ·  * ███ ·  ·  ·  · "
    assert "Key: ███ wall · ▒ rubble · * spell area" in text


def test_zones_drawn(srd, kaito):
    from isekai_dm.combat.sight import Light, Zone

    enc, _, _ = board_fight(srd, kaito, [], lay())
    sq = enc.board.square
    enc.zones.append(Zone("fog", frozenset({sq("E5"), sq("F5"), sq("F3")}), "Kaito", "fog-cloud", "Fog Cloud"))
    enc.zones.append(Zone("magical-darkness", frozenset({sq("A8")}), "Kaito", "darkness", "Darkness"))
    enc.lights.append(Light("light", 20, 20, carrier="Kaito", magical=True, caster_id="Kaito"))
    text = render_board_text(enc, NAMES)
    rows = text.splitlines()
    assert rows[5] == " 5  ·  ·  ·  ·  ░  ░  ·  · "
    assert rows[3] == " 3 Ka  ·  · ███ · g1  ·  · "  # a token stays on top of the fog
    assert rows[8].startswith(" 8  ▓ ")
    assert "░ Fog Cloud (Kaito)" in text and "▓ Darkness (Kaito)" in text and "✨ light: Kaito" in text
    assert "Key: ███ wall · ▒ rubble · ▓ darkness · ░ fog" in text


def test_the_board_shows_spells(srd, kaito, mira):
    from isekai_dm.combat.conditions import add_condition
    from isekai_dm.combat.sight import Zone
    enc, hero, foes = board_fight(srd, kaito, [], lay())
    enc.zones.append(Zone("vines", frozenset({enc.board.square("E5")}), "goblin-1", "entangle", "Entangle"))
    add_condition(hero, "restrained")
    hero.effects.add("vines")
    add_condition(foes[0], "unconscious")
    foes[0].effects.add("asleep")
    add_condition(foes[1], "paralyzed")
    text = render_board_text(enc, NAMES)
    assert "♣" in text.splitlines()[5] and "♣ Entangle (" in text and "♣ vines" in text
    lines = text.splitlines()
    assert any(x.startswith("Ka Kaito ") and x.endswith(" HP (Restrained by vines)") for x in lines)
    assert any(x.startswith("g1 ") and x.endswith(" HP (asleep)") for x in lines)
    assert any(x.startswith("g2 ") and x.endswith(" HP (Paralyzed)") for x in lines)
