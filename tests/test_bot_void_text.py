import random

from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.void import open_void, press
from isekai_dm.bot.void_text import (
    ASK,
    GIFT_LABEL,
    PITCHES,
    background_summary,
    chosen_text,
    kit_lines,
    screen,
    species_summary,
    status_tour,
)
from isekai_dm.srd import load_srd

SRD = load_srd()


def _c(**kw):
    base = {"step": "class", "class": None, "background": None, "species": None, "scores": None, "increase": None,
            "skills": [], "swap": [], "offers": [], "gift": None, "name": None, "draft": None, "redrafted": False}
    return {**base, **kw}


def test_class_screen():
    s = screen(SRD, _c())
    assert PITCHES["Rogue"] == "Sneaky, precise, hits hard when the enemy is not looking."
    assert len(PITCHES) == 14 and [b.label for b in s.buttons] == list(PITCHES)
    assert "Rogue: Sneaky, precise" in s.text and s.text.endswith(ASK)
    assert chosen_text(SRD, "class", _c(**{"class": "Rogue"})).startswith("Rogue it is. Your class sets")


def test_origin_summaries_come_from_the_srd():
    assert background_summary(SRD, "Soldier") == ("Soldier: raises Strength, Dexterity, Constitution; skills "
                                                  "Athletics and Intimidation; tool one kind of Gaming Set; Origin "
                                                  "feat Savage Attacker.")
    text = species_summary(SRD, "Dwarf")
    assert text.startswith("Dwarf: Medium, speed 30 ft.; Darkvision (120 ft.), Dwarven Resilience")
    assert len(screen(SRD, _c(step="species")).buttons) == 10 and len(screen(SRD, _c(step="background")).buttons) == 5


def test_scores_screen():
    c = _c(step="scores", **{"class": "Rogue"}, background="Criminal",
           scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}, increase={"dex": 2, "con": 1})
    s = screen(SRD, c)
    assert "Dexterity 15 + 2 → 17 (+3)" in s.text and "Charisma 8 → 8 (-1)" in s.text
    assert "(score − 10) ÷ 2, rounded down" in s.text and s.text.endswith(ASK)
    assert [b.value for b in s.buttons][-2:] == ["spread", "back"]


def test_kit_lines_list_every_item():
    lines = kit_lines(SRD, "Wizard")
    assert lines == ["Cantrips: Fire Bolt, Light, Mage Hand",
                     "Prepared spells: Magic Missile, Burning Hands, Shield, Sleep",
                     "Spellbook: Magic Missile, Burning Hands, Shield, Sleep, Detect Magic, Mage Armor"]
    assert kit_lines(SRD, "Fighter")[0] == "Armor: Chain Mail and a shield"


def test_gift_screen_is_labeled():
    store, rng = SqliteStore(), random.Random(3)
    c = open_void(store, "g", "u1", 0.0)
    offers = [g.id for g in store.load_pool("g").roll_offers("u1", rng)]
    s = screen(SRD, {**c, "step": "gift", "offers": offers})
    assert GIFT_LABEL in s.text and "Drawback:" in s.text and len(s.buttons) == 4
    assert press  # imported for the whole-flow tests


def test_draft_screen_buttons():
    d = {"backstory": "A clerk.", "goal": "Be remembered.", "unfinished": "A call."}
    s = screen(SRD, _c(step="draft", draft=d))
    assert [b.value for b in s.buttons] == ["keep", "redraft", "own", "back"] and "Goal: Be remembered." in s.text
    assert [b.value for b in screen(SRD, _c(step="draft", draft=d, redrafted=True)).buttons] == ["keep", "own", "back"]


def test_status_tour(kaito):
    tour = status_tour(SRD, kaito)
    assert "★ **Saves**" in tour and "trained in: **Dexterity** and **Intelligence**." in tour
    assert "◆" not in tour


def test_the_class_buttons_fit_discord():
    """25 buttons a message, 80 characters a label, 100 an id, with real server and player ids; 2,000 a message."""
    s = screen(SRD, _c())
    assert len(s.buttons) <= 25 and len(s.text) < 2000
    for b in s.buttons:
        assert len(b.label) <= 80 and len(f"isekai:void:{'1' * 20}:{'2' * 20}:class:{b.value}") <= 100
    assert all("(Homebrew)" in PITCHES[c] for c in ("Pugilist", "Iaijutsu Practitioner"))


def test_an_iaijutsu_practitioner_not_a():
    from isekai_dm.bot.kits import ARRANGEMENTS
    from isekai_dm.rules.words import a_or_an
    c = _c(step="scores", background="Criminal", scores=ARRANGEMENTS["Iaijutsu Practitioner"], increase={"dex": 2, "cha": 1},
           **{"class": "Iaijutsu Practitioner"})
    assert "for an Iaijutsu Practitioner," in screen(SRD, c).text
    assert a_or_an("Monk") == "a Monk" and a_or_an("Iaijutsu Practitioner") == "an Iaijutsu Practitioner"
