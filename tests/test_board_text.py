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
