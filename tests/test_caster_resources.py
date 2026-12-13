from dataclasses import replace

from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.features import max_uses, spend, uses_left
from isekai_dm.rules.rest import long_rest, short_rest


def test_caster_resources(srd, mei1, cleric1, wizard1):
    assert max_uses(srd, mei1) == {"bardic-inspiration": 3}
    assert max_uses(srd, cleric1) == {} and max_uses(srd, replace(cleric1, level=2)) == {"channel-divinity": 2}
    assert max_uses(srd, wizard1) == {"arcane-recovery": 1}


def test_low_charisma_bard_still_has_one(srd, mei1):
    assert max_uses(srd, replace(mei1, ability_scores={**mei1.ability_scores, "cha": 8})) == {"bardic-inspiration": 1}


def test_cleric_channel_divinity_short_rest(srd, cleric1):
    c = spend(srd, spend(srd, replace(cleric1, level=2), "channel-divinity"), "channel-divinity")
    assert uses_left(srd, short_rest(srd, c, dice=0, rng=FixedRng([])).character)["channel-divinity"] == 1


def test_bardic_inspiration_and_arcane_recovery_need_a_long_rest(srd, mei1, wizard1):
    b = spend(srd, mei1, "bardic-inspiration")
    assert uses_left(srd, short_rest(srd, b, dice=0, rng=FixedRng([])).character)["bardic-inspiration"] == 2
    assert uses_left(srd, long_rest(b).character)["bardic-inspiration"] == 3
    w = spend(srd, wizard1, "arcane-recovery")
    assert uses_left(srd, short_rest(srd, w, dice=0, rng=FixedRng([])).character)["arcane-recovery"] == 0


def test_paladin_channel_divinity_unchanged(srd, paladin3, paladin1):
    assert max_uses(srd, paladin3)["channel-divinity"] == 2
    assert "channel-divinity" not in max_uses(srd, replace(paladin1, level=2))
