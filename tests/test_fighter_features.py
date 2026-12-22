from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.features import tactical_mind, uses_left
from isekai_dm.rules.resolve import ability_check

pytestmark = pytest.mark.usefixtures("no_feats")


def test_second_wind(srd, fighter3):
    enc, mira, _ = fight(srd, fighter3, [7], hp=10)
    assert enc.second_wind(srd) == "💨 Mira uses Second Wind and regains 10 HP. (1 use left)"   # 1d10=7 + level 3
    assert mira.hp == 20 and not enc.turns["Mira"].bonus_action
    assert uses_left(srd, mira.character)["second-wind"] == 1


def test_second_wind_needs_bonus_action(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [5, 5], hp=10)
    enc.second_wind(srd)
    with pytest.raises(ActionError, match="bonus action"):
        enc.second_wind(srd)


def test_second_wind_needs_uses(srd, fighter3):
    spent = replace(fighter3, resources_spent={"second-wind": 2})
    enc, _, _ = fight(srd, spent, [], hp=10)
    with pytest.raises(ActionError, match="Second Wind"):
        enc.second_wind(srd)
    assert enc.turns["Mira"].bonus_action


def test_second_wind_not_for_rogues(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [])
    with pytest.raises(ActionError):
        enc.second_wind(srd)


def test_action_surge_once_per_turn(srd, fighter3):
    enc, _mira, _ = fight(srd, fighter3, [2, 2])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert enc.action_surge(srd) == "⚡ Mira surges and takes another action!"
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    with pytest.raises(ActionError):
        enc.action_surge(srd)


def test_action_surge_needs_level_2(srd, fighter1):
    enc, _, _ = fight(srd, fighter1, [])
    with pytest.raises(ActionError, match="Action Surge"):
        enc.action_surge(srd)


def test_improved_critical_on_19(srd, fighter3, fighter1):
    enc, _, _ = fight(srd, fighter3, [19, 4, 4])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.critical and a.damage.taken == 11                         # 2d8 = 8, Str +3
    enc, _, _ = fight(srd, fighter1, [19, 4])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.hit and not a.critical


def test_great_weapon_fighting(srd, fighter3):
    gwf = replace(fighter3, fighting_style="great-weapon-fighting", weapons=("Nodachi",))
    enc, _, _ = fight(srd, gwf, [15, 1, 2])
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.damage.taken == 9                                         # 1 and 2 count as 3: 3 + 3 + 3


def test_gwf_needs_two_hands_on_versatile(srd, fighter3):
    gwf = replace(fighter3, fighting_style="great-weapon-fighting")
    enc, _, _ = fight(srd, gwf, [15, 1])
    assert enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False).damage.taken == 4   # 1 + 3
    enc, _, _ = fight(srd, gwf, [15, 1])
    assert enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False,
                      two_handed=True).damage.taken == 6                                          # d10: 3 + 3


def test_archery(srd, fighter3):
    archer = replace(fighter3, fighting_style="archery", weapons=("Longbow",))
    enc, _, _ = fight(srd, archer, [10, 3])
    a = enc.attack(srd, "goblin-1", "Longbow", within_5ft=False, ranged=True)
    assert a.attack_bonus == 5                                         # Dex +1, PB 2, Archery 2


def test_tactical_mind(srd, fighter3, fighter1):
    failed = ability_check(srd, fighter3, "str", skill="athletics", dc=15, rng=FixedRng([5]))
    assert not failed.success                                         # 5 + 3 + 2 = 10
    result, after = tactical_mind(srd, fighter3, failed, FixedRng([8]))
    assert result.success and ("Tactical Mind", 8) in result.parts and uses_left(srd, after)["second-wind"] == 1
    hard = ability_check(srd, fighter3, "str", skill="athletics", dc=30, rng=FixedRng([5]))
    still_failed, unchanged = tactical_mind(srd, fighter3, hard, FixedRng([8]))
    assert not still_failed.success and unchanged == fighter3
    with pytest.raises(ActionError):
        tactical_mind(srd, fighter3, result, FixedRng([8]))           # it didn't fail
    with pytest.raises(ActionError):
        tactical_mind(srd, fighter1, failed, FixedRng([8]))           # level 1: no Tactical Mind
