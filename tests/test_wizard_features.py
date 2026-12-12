from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError, arcane_recovery, cast_ritual, slots_left


def test_arcane_recovery(srd, wizard3):
    w = replace(wizard3, slots_expended={1: 3, 2: 1})
    back = arcane_recovery(srd, w, {1: 2})
    assert back.slots_expended == {1: 1, 2: 1} and uses_left(srd, back)["arcane-recovery"] == 0
    assert slots_left(srd, arcane_recovery(srd, w, {2: 1}))[2] == 2


@pytest.mark.parametrize("spent, ask, match", [
    ({1: 3, 2: 1}, {1: 1, 2: 1}, "2 levels"),               # level 3 Wizard: ceil(3/2) = 2 levels of slots
    ({1: 1}, {1: 2}, "expended"),
    ({}, {1: 1}, "expended"),
    ({1: 1}, {6: 1}, "level 5"),
    ({1: 1}, {}, "at least one"),
])
def test_arcane_recovery_limits(srd, wizard3, spent, ask, match):
    w = replace(wizard3, slots_expended=spent)
    with pytest.raises(SpellError, match=match):
        arcane_recovery(srd, w, ask)


def test_arcane_recovery_once_per_long_rest(srd, wizard3, cleric1):
    used = replace(wizard3, slots_expended={1: 2}, resources_spent={"arcane-recovery": 1})
    with pytest.raises(SpellError, match="Long Rest"):
        arcane_recovery(srd, used, {1: 1})
    with pytest.raises(SpellError, match="Arcane Recovery"):
        arcane_recovery(srd, replace(cleric1, slots_expended={1: 1}), {1: 1})


def test_ritual_from_spellbook(srd, wizard1, cleric1):
    assert "detect-magic" in wizard1.spellbook and "detect-magic" not in wizard1.prepared_spells
    assert cast_ritual(srd, wizard1, "Detect Magic").index == "detect-magic"
    with pytest.raises(SpellError, match="not prepared"):
        cast_ritual(srd, cleric1, "Detect Magic")
    with pytest.raises(SpellError, match="not prepared"):
        cast_ritual(srd, wizard1, "Comprehend Languages")


def test_potent_cantrip_on_a_miss(srd, wizard3):
    enc, _, _gobs = fight(srd, wizard3, [2, 8])
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    o = r.outcomes[0]
    assert not o.hit and o.damage.taken == 4 and "Potent Cantrip: half damage." in o.notes


def test_potent_cantrip_on_a_save(srd, wizard3):
    rin = replace(wizard3, cantrips=("fire-bolt", "light", "acid-splash"))
    enc, _, _gobs = fight(srd, rin, [6, 15])
    o = enc.cast(srd, "Acid Splash", targets=["goblin-1"]).outcomes[0]
    assert o.save.success and o.damage.taken == 3 and "Potent Cantrip: half damage." in o.notes


def test_no_potent_cantrip_for_leveled_spells_or_other_wizards(srd, wizard1, wizard3):
    enc, _, _gobs = fight(srd, wizard3, [6, 6, 6, 15, 15])
    o = enc.cast(srd, "Burning Hands", targets=["goblin-1"]).outcomes[0]
    assert o.save.success and o.damage.taken == 9 and "Potent Cantrip: half damage." not in o.notes
    enc, _, _ = fight(srd, wizard1, [2, 8])
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-1"]).outcomes[0]
    assert not o.hit and o.damage is None
