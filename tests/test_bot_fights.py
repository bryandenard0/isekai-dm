import random

import pytest

from isekai_dm.bot.fights import LOST, FightError, end_fight, load_fight, save_fight, start_fight
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.srd import load_srd

SRD = load_srd()
SPEC = {"enemies": [{"monster": "Goblin Warrior", "count": 2, "squares": ["F3", "F6"]}], "size": [8, 8],
        "terrain": {"wall": ["D4", "D5"]}, "party_start": ["A4", "A5"], "light": "bright", "surprise": "none",
        "reason": "Goblins burst from the shrine."}


def party(store=None, players=(("u1", "kaito"), ("u2", "mira"))):
    store = store or SqliteStore()
    rng = random.Random(1)
    for p, key in players:
        take_pregen(SRD, store, "g", p, key, rng)
    create_party(store, "g", players[0][0], "Lanterns")
    for p, _ in players[1:]:
        invite(store, "g", players[0][0], p)
        join(store, "g", p, "Lanterns")
    for p, _ in players:
        here(store, "g", p, 0.0)
    return store


def fight(store=None, spec=SPEC, seed=5):
    store = store or party()
    return store, start_fight(SRD, store, "g", "Lanterns", spec, random.Random(seed), 1.0)


def test_a_layout_starts_a_fight():
    _store, f = fight()
    enc = f.enc
    assert f.fighters == {"u1": "Kaito", "u2": "Mira"}
    assert set(enc.combatants) == {"Kaito", "Mira", "goblin-warrior-1", "goblin-warrior-2"}
    assert enc.combatants["goblin-warrior-2"].name == "Goblin Warrior 2"
    assert enc.position("goblin-warrior-1") == "F3" and enc.position("Kaito") == "A4"
    assert enc.combatants["Kaito"].protected and len(enc.order) == 4
    assert f.reason == "Goblins burst from the shrine."


def test_a_fight_survives_save_and_load():
    store, f = fight()
    again = load_fight(store, "g", "Lanterns")
    assert again.enc.order == f.enc.order and again.enc.position("Mira") == f.enc.position("Mira")
    assert again.enc.rng.random() == f.enc.rng.random()            # the same dice, too
    save_fight(store, "g", again)


def test_a_fight_that_wont_load_ends_with_a_note():
    store, _f = fight()
    doc = store.load_fight("g", "Lanterns")
    doc["encounter"] = "bm90IGEgcGlja2xl"
    store.save_fight("g", "Lanterns", doc)
    assert load_fight(store, "g", "Lanterns", 9.0) is None
    assert store.load_fight("g", "Lanterns") is None
    assert store.read_log("g", "Lanterns")[-1].text == LOST


@pytest.mark.parametrize(("change", "message"), [
    ({"enemies": [{"monster": "Beholder", "count": 1, "squares": ["F3"]}]}, "No monster named 'Beholder'"),
    ({"enemies": [{"monster": "Goblin Warrior", "count": 2, "squares": ["F3"]}]}, "2 Goblin Warrior need 2 squares"),
    ({"enemies": [{"monster": "Goblin Warrior", "count": 4, "squares": ["F1", "F2", "F3", "F4"]}]},
     "worth 200 XP; 2 level-1 fighter(s) can face 150 at most"),
    ({"enemies": [{"monster": "Bugbear Warrior", "count": 1, "squares": ["F3"]}]}, "too strong for level 1"),
    ({"size": [20, 8]}, "8 to 12 squares"),
    ({"party_start": ["A4"]}, "party_start has too few squares"),
    ({"light": "moonlit"}, "Light is bright, dim or dark"),
])
def test_refusals_name_the_problem(change, message):
    with pytest.raises(FightError, match=message.replace("(", r"\(").replace(")", r"\)")):
        fight(spec={**SPEC, **change})


def test_one_fight_at_a_time():
    store, _ = fight()
    with pytest.raises(FightError, match="A fight is already on."):
        fight(store)


def test_end_fight_writes_back_and_wakes_the_knocked_out():
    store, f = fight()
    kaito = f.enc.combatants["Kaito"]
    from isekai_dm.combat.hp import apply_damage
    apply_damage(kaito, 50, "slashing")
    f.enc.combatants["Mira"].hp -= 3
    knocked = end_fight(store, "g", f)
    assert knocked == ["Kaito"]
    assert store.character_of("g", "u1").current_hp == 1
    assert store.character_of("g", "u2").current_hp == f.enc.combatants["Mira"].max_hp - 3
    assert store.load_fight("g", "Lanterns") is None
