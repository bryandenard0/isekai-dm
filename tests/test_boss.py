"""A raid's boss (Plan 18): what it does between the raiders' turns, and the saves it shrugs off. House rules, after the
SRD's Legendary Actions and Legendary Resistance."""
import pickle
import random

import pytest
from helpers import board_fight
from test_bot_fights import fight as party_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat import boss as bosses
from isekai_dm.combat.boss import Boss, boss_moment, make_boss
from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.conditions import add_condition

HIT, MISS = 19, 2


@pytest.fixture
def scene(srd, kaito, mira):
    """Kaito at E5, Mira at E7, and an ogre (reach 5, Speed 40) at `boss`, with one goblin friend far away."""
    def make(boss="F5", *dice, uses=2, start=("E5", "E7"), terrain=None, monster="ogre"):
        layout = {"size": [12, 12], "party_start": list(start), "positions": {"boss": boss, "goblin-1": "L12"},
                  "terrain": terrain or {}}
        enc, _, (big, _) = board_fight(srd, kaito, [*dice, *[3] * 60], layout, allies=[mira],
                                       monsters=[(monster, "boss"), ("goblin-warrior", "goblin-1")])
        big.name = "Old Grist"
        make_boss(enc, "boss", uses)
        return enc, big
    return make


def said(enc, srd):
    return "\n".join(boss_moment(enc, srd))


# --- between turns -------------------------------------------------------------------------------------------------
def test_it_strikes_after_a_turn(scene, srd):
    enc, _ = scene("F5", HIT, 4, 4)
    text = said(enc, srd)
    assert text.startswith("👑 Old Grist") and "attacks Kaito" in text and enc.boss.left == 1
    assert enc.combatants["Kaito"].hp < enc.combatants["Kaito"].max_hp and enc.current == "Kaito"


def test_uses_run_out_and_return(scene, srd):
    enc, _ = scene("F5")
    assert said(enc, srd) and said(enc, srd) and not said(enc, srd)
    while enc.current != "boss":
        enc.end_turn()
        assert enc.boss.left == 0
    enc.start_turn()
    assert enc.boss.left == 2


def test_a_boss_in_a_round(monkeypatch):
    """resolve_round gives it one moment after each turn of the party's side, and none after its own side's."""
    from isekai_dm.bot import fights
    _, f = party_fight()
    make_boss(f.enc, "goblin-warrior-1", 3)
    after = []
    monkeypatch.setattr(fights, "boss_moment", lambda enc, srd: after.append(enc.round) or ["👑 moment"])
    r = fights.resolve_round(f, fights.load_srd())
    assert r.lines.count("👑 moment") == 2 and len(after) == 2


def test_it_steps_in_without_provoking(scene, srd):
    enc, big = scene("G9", HIT, 4, 4, start=("E5", "F8"))          # Mira is in reach; Kaito isn't
    assert "attacks Mira" in said(enc, srd) and str(enc.board.positions["boss"]) == "G9"
    enc, big = scene("K5")                                          # 30 feet from Kaito: half of 40 won't do
    assert not said(enc, srd) and str(enc.board.positions["boss"]) == "K5" and enc.boss.left == 2
    enc, big = scene("J5")
    text = said(enc, srd)
    assert "attacks Kaito" in text and enc.board.distance_between("boss", "Kaito") == 5
    # beside Mira, asleep: it walks away from her unharmed
    enc, big = scene("G5", start=("E5", "H6"))
    enc.combatants["Mira"].effects.add("asleep")
    enc.combatants["Mira"].conditions |= {"unconscious"}
    text = said(enc, srd)
    assert "attacks Kaito" in text and "opportunity" not in text and big.hp == big.max_hp


def test_walls_and_creatures_are_in_the_way(scene, srd):
    wall = {"wall": [f"H{r}" for r in range(1, 13)]}
    enc, _ = scene("I5", terrain=wall)
    assert not said(enc, srd) and enc.boss.left == 2


def test_it_cannot_see(scene, srd):
    enc, big = scene("F5")
    add_condition(big, "blinded")
    assert not said(enc, srd) and enc.boss.left == 2


@pytest.mark.parametrize("how", ["dead", "asleep", "stunned", "paralyzed", "over", "groveling"])
def test_it_cannot_act(scene, srd, how):
    enc, big = scene("F5")
    if how == "dead":
        big.hp, big.dead = 0, True
    elif how == "asleep":
        big.effects.add("asleep")
        big.conditions.add("unconscious")
    elif how == "groveling":
        big.effects.add("groveling")
    elif how == "over":
        for who in ("Kaito", "Mira"):
            enc.combatants[who].hp = 0
    else:
        add_condition(big, how)
    assert boss_moment(enc, srd) == [] and enc.boss.left == 2


def test_its_own_turn_is_whole(scene, srd):
    enc, _ = scene("J5", uses=3)
    mine = enc.turns["boss"]
    before = (mine.action, mine.reaction, mine.movement, mine.moved, mine.dodging)
    for _ in range(3):
        assert said(enc, srd)
    assert enc.turns["boss"] is mine and enc.current == "Kaito"
    assert (mine.action, mine.reaction, mine.movement, mine.moved, mine.dodging) == before


def test_a_boss_error(scene, srd, monkeypatch):
    enc, _ = scene("F5")
    mine = enc.turns["boss"]

    def broken(*_a):
        raise ActionError("Nope.")
    monkeypatch.setattr(bosses, "strike_now", broken)
    assert boss_moment(enc, srd) == ["👑 Old Grist hesitates."] and enc.boss.left == 1
    assert enc.current == "Kaito" and enc.turns["boss"] is mine


def test_nobody_is_a_boss(scene, srd):
    enc, _ = scene("F5")
    enc.boss = None
    assert boss_moment(enc, srd) == []


# --- Resolve ---------------------------------------------------------------------------------------------------------
def test_resolve(scene):
    enc, big = scene()
    rng = random.Random(1)
    saves = [combatant_save(big, "wis", 40, rng) for _ in range(3)]
    assert [s.success for s in saves] == [True, True, False] and "Resolve" in saves[0].shown
    said = enc._drain_gifts()
    assert len(said) == 2 and "1 left" in said[0] and "none left" in said[1] and said[0].startswith("👑 Old Grist")


def test_resolve_ignores_what_only_hurts(scene, srd):
    enc, big = scene()
    rng = random.Random(1)
    assert not combatant_save(big, "dex", 40, rng, damage_type="fire").success
    assert not combatant_save(big, "con", 40, rng, harm=True).success and enc.boss.resolve == 2
    assert combatant_save(big, "wis", 1, rng).success and enc.boss.resolve == 2      # a save it makes costs nothing
    assert not combatant_save(enc.combatants["goblin-1"], "wis", 40, rng).success


def test_resolve_saves_even_from_an_automatic_failure(scene):
    enc, big = scene()
    add_condition(big, "stunned")
    s = combatant_save(big, "dex", 15, random.Random(1))
    assert s.success and not s.auto_fail and enc.boss.resolve == 1


def test_concentration_and_damage_spend_none(scene, srd):
    from isekai_dm.combat.encounter import Concentration
    from isekai_dm.combat.hp import apply_hit
    enc, big = scene("F5", *[1] * 10)
    enc.concentration["boss"] = Concentration("boss", "bless", "Bless")
    enc.after_damage("boss", apply_hit(big, [(20, "fire")]))
    assert enc.boss.resolve == 2 and "boss" not in enc.concentration


# --- other fights ----------------------------------------------------------------------------------------------------
def test_an_older_fight(scene):
    enc, _ = scene()
    state = pickle.loads(pickle.dumps(enc)).__dict__
    assert state["boss"] == Boss("boss", 2, 2)
    old = pickle.loads(pickle.dumps(enc))
    del old.__dict__["boss"]
    assert pickle.loads(pickle.dumps(old)).boss is None


def test_other_fights_have_no_moments():
    from isekai_dm.bot.fights import load_srd, resolve_round
    _, f = party_fight()
    assert f.enc.boss is None and not any("👑" in line for line in resolve_round(f, load_srd()).lines)
