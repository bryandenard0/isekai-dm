import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.spells import resolve_spell
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.features import uses_left
from isekai_dm.srd.spell_profiles import spell_profile


def hurt_goro(srd, cleric, after, allies):
    enc, sora, _ = fight(srd, cleric, after, allies=allies)
    goro = enc.combatants["Goro"]
    goro.hp = 1
    return enc, sora, goro


def test_cure_wounds_with_disciple_of_life(srd, cleric3, barbarian3):
    enc, _, goro = hurt_goro(srd, cleric3, [5, 6], [barbarian3])
    r = enc.cast(srd, "Cure Wounds", targets=["Goro"], within_5ft=True)
    assert r.outcomes[0].healed == 5 + 6 + 3 + 3 and goro.hp == 18
    assert "Disciple of Life: +3 HP." in r.outcomes[0].notes


def test_healing_word_upcast_disciple(srd, cleric3, barbarian3):
    enc, _, _ = hurt_goro(srd, cleric3, [1, 2, 3, 4], [barbarian3])
    r = enc.cast(srd, "Healing Word", targets=["Goro"], slot_level=2)
    assert r.outcomes[0].healed == 10 + 3 + 4 and "Disciple of Life: +4 HP." in r.outcomes[0].notes


def test_no_bonus_without_the_feature_or_a_slot(srd, cleric1, cleric3, barbarian3):
    enc, _, _ = hurt_goro(srd, cleric1, [5, 6], [barbarian3])
    r = enc.cast(srd, "Cure Wounds", targets=["Goro"], within_5ft=True)
    assert r.outcomes[0].healed == 14 and not r.outcomes[0].notes
    enc, sora, goro = hurt_goro(srd, cleric3, [5, 6], [barbarian3])
    outcomes, *_ = resolve_spell(srd, sora, spell_profile(srd, "Cure Wounds"), [goro], slot=1, rng=FixedRng([5, 6]),
                                 with_slot=False)
    assert outcomes[0].healed == 14


def test_preserve_life_splits_healing(srd, cleric3, barbarian3, kaito):
    enc, sora, goro = hurt_goro(srd, cleric3, [], [barbarian3, kaito])
    kai = enc.combatants["Kaito"]
    kai.hp = kai.max_hp // 2 - 4
    assert enc.preserve_life(srd, {"Goro": 8, "Kaito": 4}) == (
        "🌿 Sora's Preserve Life: Goro regains 8 HP, Kaito regains 4 HP.")
    assert goro.hp == 9 and kai.hp == kai.max_hp // 2
    assert not enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 1


@pytest.mark.parametrize("setup, allot, match", [
    (lambda g, k: setattr(k, "hp", k.max_hp), {"Kaito": 1}, "Kaito isn't Bloodied"),
    (lambda g, k: None, {"Goro": 15, "Kaito": 1}, "pool"),
    (lambda g, k: setattr(g, "hp", g.max_hp // 2 - 2), {"Goro": 3}, "Goro.*half"),
    (lambda g, k: setattr(k, "dead", True), {"Kaito": 1}, "Kaito is dead"),
    (lambda g, k: None, {"Goro": 0}, "at least 1"),
    (lambda g, k: None, {}, "at least one"),
])
def test_preserve_life_limits(srd, cleric3, barbarian3, kaito, setup, allot, match):
    enc, sora, goro = hurt_goro(srd, cleric3, [], [barbarian3, kaito])
    kai = enc.combatants["Kaito"]
    kai.hp = 1
    setup(goro, kai)
    with pytest.raises(ActionError, match=match):
        enc.preserve_life(srd, allot)
    assert enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 2
    assert goro.hp in (1, goro.max_hp // 2 - 2)
