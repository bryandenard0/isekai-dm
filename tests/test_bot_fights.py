import random
from dataclasses import replace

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
    assert not enc.nonlethal and f.kind == "tutorial"         # tutorial fights: monsters die, characters fall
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
     "worth 200 XP; this party can face 150 at most"),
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


# --- Task 6: playing out a round --------------------------------------------------------------------

def _close_fight():
    """Kaito at A4 and Mira at A5; one Goblin Warrior at B4, next to Kaito."""
    spec = {**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["B4"]}]}
    return fight(spec=spec)


def test_a_round_runs_in_initiative_order_with_the_enemy_between():
    from isekai_dm.bot.fights import resolve_round
    _store, f = _close_fight()
    f.plans = {"Kaito": [{"kind": "attack", "target": "goblin-warrior-1", "weapon": "Katana"}],
               "Mira": [{"kind": "dodge"}]}
    r = resolve_round(f, SRD)
    starts = [line.split(" attacks ")[0][2:].strip() for line in r.lines if line.startswith("⚔️")]
    order = [f.enc.combatants[c].name for c in f.enc.order]
    assert starts == [n for n in order if n in starts]            # attackers act in initiative order
    assert "🛡️ Mira takes the Dodge action." in r.lines
    assert f.enc.round == 2 and r.over in (None, "party")


def test_a_refused_step_is_skipped_with_the_engines_reason():
    from isekai_dm.bot.fights import resolve_round
    _store, f = _close_fight()
    f.plans = {"Kaito": [{"kind": "move", "square": "D4"}, {"kind": "move", "square": "H8"},
                         {"kind": "dodge"}], "Mira": [{"kind": "dodge"}]}
    r = resolve_round(f, SRD)
    refused = [line for line in r.lines if line.startswith("⛔ Kaito can't move to H8: ")]
    assert refused and "ft of movement left" in refused[0]
    assert "🛡️ Kaito takes the Dodge action." in r.lines


def test_a_hidden_fighter_gets_a_private_board():
    from isekai_dm.bot.fights import board_text, resolve_round
    _store, f = fight(seed=1)                                  # a seed where Kaito's Stealth is 24
    f.enc.board.terrain[f.enc.board.square("A3")] = "fog"
    f.enc.board.positions["Kaito"] = f.enc.board.square("A3")
    f.plans = {"Kaito": [{"kind": "hide"}], "Mira": [{"kind": "dodge"}]}
    r = resolve_round(f, SRD)
    assert "🫥 Kaito hides (Stealth 24)." in r.lines
    assert r.private == {"u1": "Kaito"}
    assert board_text(f) != board_text(f, "Kaito")             # the public board doesn't show his square



def _layout_fight(kind="tutorial"):
    store = party()
    return store, start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(1), 1.0, kind=kind)


def test_tutorial_fights_kill_monsters_and_protect_characters():
    from isekai_dm.bot.fights import end_fight
    from isekai_dm.combat.hp import apply_hit
    store, f = _layout_fight()
    goblin, kaito = f.enc.combatants["goblin-warrior-1"], f.enc.combatants["Kaito"]
    assert apply_hit(goblin, [(50, "slashing")], nonlethal=f.enc.nonlethal).died and goblin.dead
    apply_hit(kaito, [(kaito.hp + 3, "slashing")], nonlethal=f.enc.nonlethal)
    assert kaito.hp == 0 and kaito.stable and not kaito.dead and kaito.death_failures == 0
    from isekai_dm.present.board_text import render_board_text
    assert " ✝ " in render_board_text(f.enc, f.names)
    assert "Kaito" in end_fight(store, "g", f)
    assert store.character_of("g", "u1").current_hp == 1


def test_tournament_matches_knock_everyone_out():
    from isekai_dm.combat.hp import apply_hit
    _store, f = _layout_fight(kind="tournament")
    goblin = f.enc.combatants["goblin-warrior-1"]
    report = apply_hit(goblin, [(50, "slashing")], nonlethal=f.enc.nonlethal)
    assert report.knocked_out and not goblin.dead and f.kind == "tournament"


def test_an_old_fight_loads_as_a_tutorial():
    from isekai_dm.bot.fights import Fight
    _store, f = _layout_fight()
    doc = f.to_doc()
    del doc["kind"]
    assert Fight.from_doc(doc).kind == "tutorial"


def test_do_help_on_a_downed_ally_stabilizes_and_on_a_foe_still_helps():
    from isekai_dm.bot.fights import _step
    from isekai_dm.combat.hp import apply_damage
    from isekai_dm.rules.dice import FixedRng
    _store, f = fight()
    enc = f.enc
    enc.board.positions["Mira"], enc.board.positions["Kaito"] = enc.board.square("B4"), enc.board.square("A4")
    while enc.current != "Mira":
        enc.end_turn()
    enc.start_turn()
    kaito = enc.combatants["Kaito"]
    kaito.protected = False                           # a graduate, dying
    apply_damage(kaito, kaito.hp, "slashing")
    enc.rng = FixedRng([18])
    lines = _step(f, SRD, enc.combatants["Mira"], {"kind": "help", "target": "Kaito"})
    assert kaito.stable and lines[0].startswith("🩹 Mira tends Kaito: Medicine")
    enc.end_turn()
    while enc.current != "Mira":
        enc.end_turn()
    enc.start_turn()
    enc.board.positions["goblin-warrior-1"] = enc.board.square("C4")
    lines = _step(f, SRD, enc.combatants["Mira"], {"kind": "help", "target": "goblin-warrior-1"})
    assert lines == ["🤝 Mira helps against Goblin Warrior 1."]


@pytest.mark.parametrize(("level", "budget", "cr"), [(3, 225, 0.75), (4, 375, 1), (5, 750, 2)])
def test_budgets_and_challenge_ratings_by_level(level, budget, cr):
    from isekai_dm.bot.fights import XP_PER_FIGHTER, cr_cap
    assert (XP_PER_FIGHTER[level], cr_cap(level)) == (budget, cr)


def test_a_level_5_party_faces_more():
    store = party()
    for p in ("u1", "u2"):
        store.save_character("g", p, replace(store.character_of("g", p), level=5))
    ogre = {**SPEC, "enemies": [{"monster": "Ogre", "count": 3, "squares": ["F3", "F6", "H4"]}]}
    assert len(fight(store, ogre)[1].enc.combatants) == 5              # 1350 XP of 1500, CR 2
    store.delete_fight("g", "Lanterns")
    with pytest.raises(FightError, match="this party can face 1500 at most"):
        fight(store, {**ogre, "enemies": [{"monster": "Ogre", "count": 4, "squares": ["F3", "F6", "H4", "H2"]}]})


def test_a_mixed_party_adds_up_each_ones_budget():
    store = party()
    store.save_character("g", "u1", replace(store.character_of("g", "u1"), level=5))       # 750 + 75
    ogres = {**SPEC, "enemies": [{"monster": "Ogre", "count": 2, "squares": ["F3", "F6"]}]}
    with pytest.raises(FightError, match="900 XP; this party can face 825 at most"):
        fight(store, ogres)
    one = {**SPEC, "enemies": [{"monster": "Ogre", "count": 1, "squares": ["F3"]}]}
    assert len(fight(store, one)[1].enc.combatants) == 3


def test_a_tournament_match_has_no_budget():
    """The bracket, not the DM, picks who fights: a newcomer on the team can't stop the match."""
    store = party()
    ogres = {**SPEC, "enemies": [{"monster": "Ogre", "count": 2, "squares": ["F3", "F6"]}]}
    assert start_fight(SRD, store, "g", "Lanterns", ogres, random.Random(5), 1.0, kind="tournament")
