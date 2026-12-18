import pytest
from helpers import board_fight, fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import Square
from isekai_dm.combat.sight import torch
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.dice import RollMode

SHORT_WALL = {"wall": ["C1", "C2", "C3", "C4"]}  # Kaito hides behind it at A1
COLUMN = {"wall": [f"C{r}" for r in range(1, 9)]}


def lay(g1="E1", g2="E2", terrain=None, party=("A1",), ids=("goblin-1", "goblin-2")):
    return {"size": [12, 8], "party_start": list(party), "positions": {ids[0]: g1, ids[1]: g2},
            "terrain": terrain or {}}


BANDITS = [("bandit", "bandit-1"), ("bandit", "bandit-2")]


def bandit_lay(**kw):
    return lay(ids=("bandit-1", "bandit-2"), **kw)


def test_hide_behind_a_wall(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [20], lay(terrain=COLUMN))
    assert enc.can_hide(srd, "Kaito") == (True, "Kaito can hide here.")
    r = enc.hide(srd)
    assert r.success and "invisible" in hero.conditions
    assert enc.known["enemy"]["Kaito"] == Square(0, 0)
    assert "💡 " + TIPS["hide"] in r.notes


def test_hide_in_fog(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [20], lay(terrain={"fog": ["A1"]}))
    assert enc.hide(srd).success and "invisible" in hero.conditions


def test_cant_hide_in_the_open(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    assert enc.can_hide(srd, "Kaito") == (False, "Kaito can't hide here: Goblin Warrior can see Kaito clearly.")
    with pytest.raises(ActionError, match="Kaito can't hide here: Goblin Warrior can see Kaito clearly."):
        enc.hide(srd)
    assert enc.turns["Kaito"].action


def test_cant_hide_carrying_a_lit_torch(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [20], bandit_lay(g1="E1", g2="L1"), monsters=BANDITS)
    enc.board.ambient = "darkness"
    enc.lights = [torch(carrier="Kaito")]
    ok, why = enc.can_hide(srd, "Kaito")
    assert not ok and why.startswith("Kaito can't hide here: Bandit can see Kaito clearly.")
    assert "💡 " + TIPS["torch"] in why
    enc.drop_light(srd)
    enc.board.positions["Kaito"] = Square(9, 7)  # 45 ft from the torch, in the dark
    assert enc.hide(srd).success


def test_darkness_doesnt_hide_from_darkvision(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(terrain={"darkness": ["A1"]}))
    assert not enc.can_hide(srd, "Kaito")[0]


def test_moving_into_view_reveals(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [20], lay(terrain=SHORT_WALL))
    enc.hide(srd)
    res = enc.move(srd, "D6")
    assert "👁️ Goblin Warrior spots Kaito." in res.notes
    assert "💡 " + TIPS["spotted"] in res.notes
    assert "invisible" not in hero.conditions and "Kaito" not in enc.hide_totals
    assert "Kaito" not in enc.known["enemy"]


def test_push_reveals(srd, kaito, mira):
    enc, hero, _ = board_fight(srd, kaito, [20], lay(g1="E5", g2="L8", party=("B2", "A1"),
                                                     terrain={"fog": ["B2"]}), allies=[mira])
    enc.hide(srd)
    copy = enc.push("Kaito", "Mira", 5)
    assert "Kaito is pushed to C3." in copy and "👁️ Goblin Warrior spots Kaito." in copy
    assert "invisible" not in hero.conditions


def test_dim_light_doesnt_spot(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [20], bandit_lay(terrain=SHORT_WALL), monsters=BANDITS)
    enc.board.ambient = "dim"
    enc.hide(srd)
    res = enc.move(srd, "D6")
    assert not any("spots" in n for n in res.notes)
    assert "invisible" in hero.conditions


def test_turn_start_reveals(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [20], lay(terrain=COLUMN))
    enc.hide(srd)
    enc.board.positions["goblin-1"] = Square(1, 3)  # walked around the wall
    enc.end_turn()
    notes = enc.start_turn()
    assert enc.current == "goblin-1"
    assert "👁️ Goblin Warrior spots Kaito." in notes
    assert "invisible" not in hero.conditions


def test_search_dim_disadvantage(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [15, 3], lay(g1="E1"))
    enc.board.ambient = "dim"
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 12
    enc.known["party"]["goblin-1"] = Square(4, 0)
    r = enc.search(srd, "goblin-1")
    assert r.roll.mode is RollMode.DISADVANTAGE and not r.success
    assert "💡 " + TIPS["dim"] in r.notes
    assert enc.known["party"]["goblin-1"] == Square(4, 0)


def test_search_clears_known(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [20], lay(g1="E1"))
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 12
    enc.known["party"]["goblin-1"] = Square(4, 0)
    assert enc.search(srd, "goblin-1").success
    assert "goblin-1" not in enc.known["party"] and "invisible" not in foes[0].conditions


def test_off_board_hide_unchanged(srd, kaito):
    enc, hero, _ = fight(srd, kaito, [20])
    with pytest.raises(ActionError, match="You need cover or heavy obscurement to hide."):
        enc.hide(srd, concealed=False)
    with pytest.raises(ActionError, match="Say whether"):
        enc.hide(srd)
    assert enc.hide(srd, concealed=True).success and "invisible" in hero.conditions




def test_hide_refusal_teaches_hiding(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    with pytest.raises(ActionError) as e:
        enc.hide(srd)
    assert str(e.value).endswith("💡 " + TIPS["hide"])


def test_goblin_nimble_escape_hide(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [20], lay(g1="E1", g2="L8", terrain=COLUMN))
    enc.current = "goblin-1"
    enc.turns["goblin-1"].bonus_action = True
    r = enc.hide(srd, bonus=True)
    assert r.success and not enc.turns["goblin-1"].bonus_action and enc.turns["goblin-1"].action


def test_nimble_escape_is_not_dash(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(g1="E1", g2="L8"))
    enc.current = "goblin-1"
    with pytest.raises(ActionError, match="doesn't have Cunning Action"):
        enc.dash(bonus=True)
    enc.disengage(bonus=True)
    assert enc.turns["goblin-1"].disengaged


def test_no_opportunity_attack_on_an_unseen_mover(srd, kaito):
    # Kaito hides in fog next to a goblin, then walks off: the goblin can't see him leave, so no Opportunity Attack.
    enc, _, _ = board_fight(srd, kaito, [20], lay(g1="B1", g2="L8", terrain={"fog": ["A1", "A2", "A3"]}))
    assert enc.hide(srd).success
    res = enc.move(srd, "A3")
    assert res.moved and res.provoked == () and res.attacks == ()
