from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.monk import focus_dc
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.levelup import level_up


def test_focus_dc(srd, lin3):
    assert focus_dc(srd, lin3) == 13                                          # 8 + Wis 3 + PB 2


def test_flurry_two_strikes(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [12, 4, 12, 3])
    results = enc.flurry_of_blows(srd, ["goblin-1"])
    assert [r.damage.taken for r in results] == [6, 5] and uses_left(srd, lin.character)["focus"] == 2
    assert not enc.turns["Lin"].bonus_action and enc.turns["Lin"].action


def test_flurry_with_topple(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 1, 5, 12, 1, 15])                    # Dex saves: 5+2 fail, 15+2 pass
    results = enc.flurry_of_blows(srd, ["goblin-1", "goblin-2"], technique="topple")
    assert "prone" in gobs[0].conditions and "prone" not in gobs[1].conditions
    assert "Topple: Goblin Warrior saves 7 vs DC 13 and falls Prone." in results[0].notes
    assert "Topple: Goblin Warrior saves 17 vs DC 13 and stays up." in results[1].notes


def test_flurry_with_push(srd, lin3):
    enc, _, _ = fight(srd, lin3, [12, 1, 5, 12, 1, 15])                       # Str saves: 5-1 fails, 15-1 passes
    results = enc.flurry_of_blows(srd, ["goblin-1", "goblin-2"], technique="push")
    assert "Push: Goblin Warrior saves 4 vs DC 13 and is pushed up to 15 feet away." in results[0].notes
    assert "Push: Goblin Warrior saves 14 vs DC 13 and holds its ground." in results[1].notes


def test_addle_blocks_opportunity_attacks(srd, lin3):
    enc, _, _gobs = fight(srd, lin3, [12, 1, 12, 1])
    results = enc.flurry_of_blows(srd, ["goblin-1"], technique="addle")
    assert "Addle: Goblin Warrior can't make Opportunity Attacks until its next turn." in results[0].notes
    enc.end_turn()                                                             # goblin-1's turn starts later
    with pytest.raises(ActionError, match="Addle"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, attacker_id="goblin-1", reaction=True)


def test_addle_clears_at_targets_turn(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 1, 12, 1])
    enc.flurry_of_blows(srd, ["goblin-1"], technique="addle")
    enc.end_turn()
    enc.start_turn()                                                           # goblin-1's turn
    assert "addled" not in gobs[0].effects


def test_no_technique_on_a_miss(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [2, 2])
    results = enc.flurry_of_blows(srd, ["goblin-1"], technique="topple")
    assert results[0].notes == () and "prone" not in gobs[0].conditions


def test_unknown_technique(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [])
    with pytest.raises(ActionError, match="addle, push or topple"):
        enc.flurry_of_blows(srd, ["goblin-1"], technique="kick")
    assert uses_left(srd, lin.character)["focus"] == 3


def test_technique_needs_open_hand(srd, lin):
    two = level_up(srd, lin)
    enc, _, _ = fight(srd, two, [])
    with pytest.raises(ActionError, match="Open Hand"):
        enc.flurry_of_blows(srd, ["goblin-1"], technique="topple")
    assert enc.turns["Lin"].bonus_action and uses_left(srd, enc.combatants["Lin"].character)["focus"] == 2


def test_flurry_needs_focus_and_level_2(srd, lin, lin3):
    enc, _, _ = fight(srd, lin, [])
    with pytest.raises(ActionError, match="Flurry of Blows"):
        enc.flurry_of_blows(srd, ["goblin-1"])
    enc, _, _ = fight(srd, replace(lin3, resources_spent={"focus": 3}), [])
    with pytest.raises(ActionError, match="Focus"):
        enc.flurry_of_blows(srd, ["goblin-1"])


def test_flurry_target_count(srd, lin3):
    enc, _, _ = fight(srd, lin3, [], goblins=3)
    with pytest.raises(ActionError, match="1 or 2"):
        enc.flurry_of_blows(srd, ["goblin-1", "goblin-2", "goblin-3"])


def test_patient_defense(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [])
    enc.patient_defense(srd, focus=True)
    t = enc.turns["Lin"]
    assert t.disengaged and t.dodging and t.action and uses_left(srd, lin.character)["focus"] == 2


def test_patient_defense_free(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [])
    enc.patient_defense(srd)
    t = enc.turns["Lin"]
    assert t.disengaged and not t.dodging and uses_left(srd, lin.character)["focus"] == 3


def test_step_of_the_wind(srd, lin3):
    enc, _, _ = fight(srd, lin3, [])
    before = enc.turns["Lin"].movement
    note = enc.step_of_the_wind(srd, focus=True)
    assert enc.turns["Lin"].movement == before + 40 and enc.turns["Lin"].disengaged
    assert note.endswith("Lin's jump distance is doubled this turn.")


def test_uncanny_metabolism(srd, lin3):
    enc, lin, _ = fight(srd, replace(lin3, resources_spent={"focus": 3}), [4], hp=10)
    assert enc.uncanny_metabolism(srd, "Lin") == "🌀 Lin's Uncanny Metabolism: Focus restored and 7 HP regained."
    assert lin.hp == 17 and uses_left(srd, lin.character) == {"focus": 3, "uncanny-metabolism": 0}
    with pytest.raises(ActionError):
        enc.uncanny_metabolism(srd, "Lin")


def test_uncanny_metabolism_only_at_the_start(srd, lin3):
    enc, _, _ = fight(srd, lin3, [])
    next_turn_of(enc, "Lin")
    with pytest.raises(ActionError, match="Initiative"):
        enc.uncanny_metabolism(srd, "Lin")
