"""Plan 14, Task 1: fights where everyone is on their own side."""
import itertools
import pickle
import random

import pytest

from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat.board import Square, board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import DRAW, Encounter
from isekai_dm.combat.stealth import passive_perception
from isekai_dm.present.board_text import _hidden_spots
from isekai_dm.rules.dice import FixedRng
from isekai_dm.srd import load_srd

SRD = load_srd()
SPOTS = {"Kaito": "A1", "Mira": "B1", "Goro": "A2", "Mei": "H8"}


def melee(*names, spots=None, seed=1, nonlethal=False, rng=None):
    """Everyone for themselves; the order they are named in is the order they act in."""
    everyone = [from_character(SRD, build_pregen(SRD, n.lower()), side=n) for n in names]
    layout = {"size": [10, 8], "positions": {n: (spots or SPOTS)[n] for n in names}}
    enc = Encounter(everyone, random.Random(seed), board=board_from_layout(layout, everyone), nonlethal=nonlethal)
    enc.order, enc._index, enc.current = list(names), 0, names[0]
    if rng is not None:
        enc.rng = rng
    return enc


def test_last_side_standing():
    enc = melee("Kaito", "Mira", "Goro", "Mei")
    for n in ("Mira", "Goro"):
        enc.combatants[n].hp = 0
        assert enc.is_over() is None
    enc.combatants["Mei"].hp = 0
    assert enc.is_over() == "Kaito"


def test_a_hound_alone_is_out():
    enc = melee("Kaito", "Mira")
    dog = from_monster(SRD, "Wolf", combatant_id="dog", side="Mira")
    dog.owner = "Mira"
    enc.combatants["dog"] = dog
    enc.combatants["Mira"].hp = 0
    assert enc.is_over() == "Kaito"


def test_everyone_falls_at_once():
    enc = melee("Kaito", "Mira")
    for c in enc.combatants.values():
        c.hp = 0
    assert enc.is_over() == DRAW
    hero = from_character(SRD, build_pregen(SRD, "kaito"))
    foe = from_monster(SRD, "Goblin Warrior", combatant_id="goblin-1")
    old = Encounter([hero, foe], random.Random(1))
    hero.hp, foe.dead = 0, True
    assert old.is_over() == "party"


def test_everyone_is_a_foe():
    enc = melee("Kaito", "Mira", "Goro", "Mei")
    kaito, mira = enc.combatants["Kaito"], enc.combatants["Mira"]
    provoked = enc._provocations(SRD, kaito, Square(0, 0), [Square(0, 0), Square(3, 4)], 0)
    assert {cid for _, cid in provoked} <= {"Mira", "Goro"} and provoked
    assert {w.id for w in enc._watchers(kaito)} == {"Mira", "Goro", "Mei"}
    assert not any(o.side == kaito.side for o in enc.combatants.values() if o.id != "Kaito")
    assert mira.side != enc.combatants["Goro"].side


def test_hiding_from_three():
    enc = melee("Kaito", "Mira", "Goro", "Mei")
    enc.hide_totals["Kaito"] = 30
    enc._note_hidden("Kaito")
    assert all(enc.known[n]["Kaito"] == Square(0, 0) for n in ("Mira", "Goro", "Mei"))
    assert "Kaito" not in enc.known["Kaito"]
    notes = enc._reveal_hidden(SRD)                      # in the open, in bright light
    assert notes and "Kaito" not in enc.hide_totals
    assert not any("Kaito" in seen for seen in enc.known.values())


def test_the_board_for_each():
    enc = melee("Kaito", "Mira", "Goro")
    enc.hide_totals["Kaito"] = passive_perception(SRD, enc.combatants["Mira"])
    enc._note_hidden("Kaito")
    assert _hidden_spots(enc, None) == {"Kaito": Square(0, 0)}
    enc.known["Mira"]["Kaito"] = Square(4, 4)            # only Mira heard the last step
    assert _hidden_spots(enc, "Mira") == {"Kaito": Square(4, 4)}
    assert _hidden_spots(enc, "Goro") == {"Kaito": Square(0, 0)}
    assert _hidden_spots(enc, None) == {"Kaito": None}
    assert _hidden_spots(enc, "Kaito") == {}


def test_ties_in_initiative():
    """A tie between duelists is a roll-off, not the alphabet."""
    first = set()
    for seed in range(40):
        a, b = (from_character(SRD, build_pregen(SRD, "kaito"), side=n) for n in ("Kaito", "Zed"))
        b.id = b.name = "Zed"
        rolls = FixedRng([10, 10, seed % 20 + 1, 20 - seed % 20])
        first.add(Encounter([a, b], rolls).order[0])
    assert first == {"Kaito", "Zed"}


def test_an_old_fight_loads():
    hero = from_character(SRD, build_pregen(SRD, "kaito"))
    foe = from_monster(SRD, "Goblin Warrior", combatant_id="goblin-1")
    enc = pickle.loads(pickle.dumps(Encounter([hero, foe], random.Random(1))))
    assert enc.is_over() is None and set(enc.known) == {"party", "enemy"}
    enc.end_turn()


def test_four_colors():
    pytest.importorskip("PIL")
    from isekai_dm.present.board_image import GOLD, RED, side_color
    enc = melee("Kaito", "Mira", "Goro", "Mei")
    rings = [side_color(enc, n)[0] for n in enc.combatants]
    light = sorted(0.3 * r + 0.59 * g + 0.11 * b for r, g, b in rings)
    assert len(set(rings)) == 4 and min(b - a for a, b in itertools.pairwise(light)) > 25
    old = Encounter([from_character(SRD, build_pregen(SRD, "kaito")),
                     from_monster(SRD, "Goblin Warrior", combatant_id="goblin-1")], random.Random(1))
    assert side_color(old, "party")[0] == GOLD and side_color(old, "enemy")[0] == RED
