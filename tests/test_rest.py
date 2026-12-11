from dataclasses import replace

import pytest

from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.rest import long_rest, short_rest


def test_old_saved_characters_still_load(kaito):
    d = kaito.to_dict()
    for k in ("temp_hp", "hit_dice_spent", "exhaustion", "dead"):
        d.pop(k)
    assert Character.from_dict(d) == kaito


def test_short_rest_spends_hit_dice(srd, kaito):
    hurt = replace(kaito, current_hp=3)
    r = short_rest(srd, hurt, dice=1, rng=FixedRng([5]))      # d8 5 + Con 2
    assert (r.character.current_hp, r.character.hit_dice_spent, r.healed, r.rolls) == (10, 1, 7, (5,))
    assert hurt.current_hp == 3                               # input not mutated


def test_short_rest_caps_at_max_and_available_dice(srd, kaito):
    hurt = replace(kaito, current_hp=1)
    r = short_rest(srd, hurt, dice=3, rng=FixedRng([8]))      # level 1: only one die available
    assert (r.character.current_hp, r.character.hit_dice_spent) == (10, 1)


def test_short_rest_at_full_hp_spends_nothing(srd, kaito):
    r = short_rest(srd, kaito, dice=1, rng=FixedRng([]))
    assert (r.character.hit_dice_spent, r.healed, r.rolls) == (0, 0, ())


def test_long_rest_restores_everything(kaito):
    worn = replace(kaito, current_hp=2, temp_hp=5, hit_dice_spent=1, exhaustion=2)
    c = long_rest(worn).character
    assert (c.current_hp, c.temp_hp, c.hit_dice_spent, c.exhaustion) == (10, 0, 0, 1)


def test_dead_cannot_rest(srd, kaito):
    with pytest.raises(ValueError, match="is dead"):
        long_rest(replace(kaito, dead=True, current_hp=0))
    with pytest.raises(ValueError, match="is dead"):
        short_rest(srd, replace(kaito, dead=True, current_hp=0), dice=1, rng=FixedRng([1]))
