from dataclasses import replace

import pytest

from isekai_dm.combat import ActionError
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.features import max_uses, spend, uses_left
from isekai_dm.rules.rest import long_rest, short_rest


def test_max_uses(srd, goro, fighter3, paladin3, lin, fen, kaito):
    assert max_uses(srd, goro) == {"rage": 2}
    assert max_uses(srd, replace(goro, level=3)) == {"rage": 3}
    assert max_uses(srd, fighter3) == {"second-wind": 2, "action-surge": 1}
    assert max_uses(srd, paladin3) == {"lay-on-hands": 15, "paladins-smite": 1, "channel-divinity": 2}
    assert max_uses(srd, lin) == {} and max_uses(srd, replace(lin, level=2)) == {"focus": 2, "uncanny-metabolism": 1}
    assert max_uses(srd, fen) == {"favored-enemy": 2} and max_uses(srd, kaito) == {}


def test_spend_and_run_out(srd, goro):
    g = spend(srd, spend(srd, goro, "rage"), "rage")
    assert uses_left(srd, g) == {"rage": 0}
    with pytest.raises(ActionError, match="Rage"):
        spend(srd, g, "rage")
    with pytest.raises(ActionError):
        spend(srd, goro, "second-wind")


def test_lay_on_hands_pool(srd, paladin3):
    p = spend(srd, paladin3, "lay-on-hands", 12)
    assert uses_left(srd, p)["lay-on-hands"] == 3
    with pytest.raises(ActionError, match="3"):
        spend(srd, p, "lay-on-hands", 5)
    with pytest.raises(ActionError):
        spend(srd, p, "lay-on-hands", 0)


def test_short_rest_restores_by_table(srd, goro, fighter3):
    g = spend(srd, spend(srd, replace(goro, level=3), "rage"), "rage")
    rested = short_rest(srd, g, dice=0, rng=FixedRng([]))
    assert uses_left(srd, rested.character)["rage"] == 2 and any("Rage" in n for n in rested.notes)
    f = spend(srd, spend(srd, spend(srd, fighter3, "second-wind"), "second-wind"), "action-surge")
    left = uses_left(srd, short_rest(srd, f, dice=0, rng=FixedRng([])).character)
    assert left == {"second-wind": 1, "action-surge": 1}


def test_short_rest_doesnt_restore_long_rest_resources(srd, paladin3):
    p = spend(srd, spend(srd, spend(srd, paladin3, "lay-on-hands", 15), "paladins-smite"), "channel-divinity")
    left = uses_left(srd, short_rest(srd, p, dice=0, rng=FixedRng([])).character)
    assert left == {"lay-on-hands": 0, "paladins-smite": 0, "channel-divinity": 2}


def test_long_rest_restores_all(srd, paladin3):
    p = spend(srd, spend(srd, paladin3, "lay-on-hands", 15), "paladins-smite")
    assert long_rest(p).character.resources_spent == {}
