import random

from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat.board import board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.srd import load_srd

SRD = load_srd()


def setup(positions, party=("kaito", "mira"), starts=("A4", "A5"), walls=(), monster="Goblin Warrior", seed=3,
          monsters=("goblin-1",)):
    fighters = [from_character(SRD, build_pregen(SRD, k), protected=True) for k in party]
    enemies = [from_monster(SRD, monster, combatant_id=m) for m in monsters]
    cs = [*fighters, *enemies]
    board = board_from_layout({"size": [8, 8], "terrain": {"wall": list(walls)}, "positions": positions,
                               "party_start": list(starts)}, cs)
    enc = Encounter(cs, random.Random(seed), board=board)
    while enc.current != monsters[0]:
        enc.end_turn()
    enc.start_turn()
    return enc


def test_melee_enemy_closes_in_and_attacks_the_nearest():
    enc = setup({"goblin-1": "D4"}, monster="Goblin Minion")
    lines = enemy_turn(enc, SRD)
    assert lines[0].startswith("🏃 Goblin Minion moves to B")
    assert any(line.startswith("⚔️ Goblin Minion attacks Kaito with Dagger.") for line in lines)


def test_melee_enemy_walks_around_a_wall():
    # Kaito (A4) is out of sight behind the wall; Mira (A8) is in view, past its end
    enc = setup({"goblin-1": "C4"}, starts=("A4", "A8"), walls=("B3", "B4", "B5"), monster="Goblin Minion")
    lines = enemy_turn(enc, SRD)
    assert lines[0].startswith("🏃 Goblin Minion moves to") and any("attacks Mira" in line for line in lines)
    assert enc.board.distance_between("goblin-1", "Mira") <= 5


def test_ranged_enemy_in_range_stays_and_shoots():
    enc = setup({"goblin-1": "H4"})
    lines = enemy_turn(enc, SRD)
    assert enc.position("goblin-1") == "H4"
    assert lines[0] == "⚔️ Goblin Warrior attacks Kaito with Shortbow."


def test_ties_go_to_lower_hp_then_name():
    enc = setup({"goblin-1": "H4"}, starts=("A3", "A5"))
    enc.combatants["Mira"].hp = 3
    assert enemy_turn(enc, SRD)[0] == "⚔️ Goblin Warrior attacks Mira with Shortbow."


def test_a_knocked_out_fighter_is_not_a_target():
    enc = setup({"goblin-1": "H4"})
    enc.combatants["Kaito"].hp = 0
    enc.combatants["Kaito"].conditions.add("unconscious")
    assert "attacks Mira" in enemy_turn(enc, SRD)[0]


def test_no_one_in_sight_means_dodge():
    enc = setup({"goblin-1": "H4"}, walls=[f"F{r}" for r in range(1, 9)])
    assert enemy_turn(enc, SRD) == ["🛡️ Goblin Warrior can't find anyone and takes the Dodge action."]


def test_a_foe_in_the_dark_swings_at_the_sound():
    """Someone unseen but not hidden is still heard: Darkness gives Disadvantage, it doesn't stop a monster."""
    from isekai_dm.combat.sight import Zone
    enc = setup({"goblin-1": "B3"}, starts=("A3", "A5"))
    enc.zones.append(Zone("magical-darkness", frozenset(enc.board.square(s) for s in ("A3", "B3", "A5")), "Mira",
                          "darkness", "Darkness"))
    lines = " ".join(enemy_turn(enc, SRD))
    assert "attacks" in lines and "Disadvantage" in lines
    enc = setup({"goblin-1": "B3"}, starts=("A3", "A5"))
    enc.hide_totals = {"Kaito": 15, "Mira": 15}
    enc.zones.append(Zone("magical-darkness", frozenset(enc.board.square(s) for s in ("A3", "B3", "A5")), "Mira",
                          "darkness", "Darkness"))
    assert "attacks" not in " ".join(enemy_turn(enc, SRD))
