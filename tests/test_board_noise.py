from helpers import board_fight

from isekai_dm.combat.board import Square
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.stealth import passive_perception
from isekai_dm.combat.teaching import TIPS

COLUMN = {"wall": [f"C{r}" for r in range(1, 9)]}


def lay(g1="E3", g2="E4", terrain=None):
    return {"size": [12, 8], "party_start": ["A1"], "positions": {"goblin-1": g1, "goblin-2": g2},
            "terrain": COLUMN if terrain is None else terrain}


def hidden_kaito(srd, kaito, total, **kw):
    enc, hero, foes = board_fight(srd, kaito, [20], lay(**kw))
    assert enc.hide(srd).success
    enc.hide_totals["Kaito"] = total
    return enc, hero, foes


def test_passive_perception(srd, kaito):
    assert passive_perception(srd, from_monster(srd, "goblin-warrior", combatant_id="g")) == 9  # from its senses
    assert passive_perception(srd, from_character(srd, kaito)) == 10 + 3  # Wis 13 (+1), Perception proficiency (+2)


def test_heard_when_passive_meets_total(srd, kaito):
    enc, hero, _ = hidden_kaito(srd, kaito, 9)
    res = enc.move(srd, "A3")
    assert "👂 Goblin Warrior hears something near A3." in res.notes
    assert "💡 " + TIPS["heard"] in res.notes
    assert enc.known["enemy"]["Kaito"] == Square(0, 2)
    assert "invisible" in hero.conditions


def test_not_heard_when_passive_below_total(srd, kaito):
    enc, _, _ = hidden_kaito(srd, kaito, 10)
    res = enc.move(srd, "A3")
    assert not any("hears" in n for n in res.notes)


def test_not_heard_beyond_30_ft(srd, kaito):
    enc, _, _ = hidden_kaito(srd, kaito, 9, g1="L3", g2="L4")
    res = enc.move(srd, "A3")
    assert not any("hears" in n for n in res.notes)


def test_deafened_doesnt_hear(srd, kaito):
    enc, _, foes = hidden_kaito(srd, kaito, 9)
    for f in foes:
        f.conditions.add("deafened")
    assert not any("hears" in n for n in enc.move(srd, "A3").notes)


def test_unheard_move_keeps_old_spot(srd, kaito):
    enc, _, _ = hidden_kaito(srd, kaito, 25)
    enc.move(srd, "A3")
    assert enc.known["enemy"]["Kaito"] == Square(0, 0)


def test_a_listener_who_can_see_spots_instead(srd, kaito):
    enc, _, _ = hidden_kaito(srd, kaito, 9, terrain={"wall": ["C1", "C2", "C3", "C4"]}, g1="E1", g2="E2")
    res = enc.move(srd, "D6")
    assert "👁️ Goblin Warrior spots Kaito." in res.notes
    assert not any("hears" in n for n in res.notes)
