from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.rest import long_rest
from isekai_dm.rules.sorcery import convert_slot, create_slot
from isekai_dm.rules.spellcasting import SpellError, expend_slot, slots_left


def test_convert_and_create(srd, ren3):
    spent = spend(srd, ren3, "sorcery-points")
    back = convert_slot(srd, spent, 1)
    assert uses_left(srd, back)["sorcery-points"] == 3 and slots_left(srd, back)[1] == 3
    made = create_slot(srd, ren3, 1)
    assert uses_left(srd, made)["sorcery-points"] == 1 and slots_left(srd, made)[1] == 5
    assert made.created_slots == {1: 1}
    assert slots_left(srd, create_slot(srd, ren3, 2))[2] == 3


def test_convert_slot_refused_at_max(srd, ren3):
    with pytest.raises(SpellError, match="more than 3"):
        convert_slot(srd, ren3, 1)
    with pytest.raises(SpellError, match="more than 3"):
        convert_slot(srd, spend(srd, ren3, "sorcery-points"), 2)
    with pytest.raises(SpellError, match="no level 1"):
        convert_slot(srd, replace(spend(srd, ren3, "sorcery-points"), slots_expended={1: 4}), 1)


def test_create_slot_limits(srd, ren2, ren3, ren):
    with pytest.raises(SpellError, match="level 3"):
        create_slot(srd, ren2, 2)
    with pytest.raises(SpellError, match="level 1 or 2"):
        create_slot(srd, ren3, 3)
    with pytest.raises(SpellError, match="Sorcery Points"):
        create_slot(srd, spend(srd, ren3, "sorcery-points", 2), 1)
    with pytest.raises(SpellError, match="Font of Magic"):
        create_slot(srd, ren, 1)


def test_created_slots_spent_last_and_cleared(srd, ren3):
    made = create_slot(srd, ren3, 1)
    once = expend_slot(srd, made, 1)
    assert once.slots_expended == {1: 1} and once.created_slots == {1: 1}
    drained = once
    for _ in range(4):                       # 3 more of the 4 regular slots, then the created one
        drained = expend_slot(srd, drained, 1)
    assert drained.slots_expended == {1: 4} and drained.created_slots == {}
    assert long_rest(made).character.created_slots == {}


def test_font_of_magic_in_a_fight(srd, ren3):
    enc, ren, _ = fight(srd, ren3, [])
    assert enc.create_slot(srd, 1) == "🔮 Ren spends 2 Sorcery Points on a level 1 spell slot. (1 left)"
    assert not enc.turns["Ren"].bonus_action
    ren.character = replace(ren.character, slots_expended={1: 1})
    assert enc.convert_slot(srd, 1) == "🔮 Ren turns a level 1 slot into 1 Sorcery Point. (2 left)"
    with pytest.raises(ActionError, match="Bonus Action"):
        enc.create_slot(srd, 1)


def test_innate_sorcery_dc_and_advantage(srd, ren3):
    enc, _ren, _ = fight(srd, ren3, [3, 4, 10, 3, 17, 6])
    assert enc.innate_sorcery(srd) == (
        "✨ Ren's Innate Sorcery: +1 spell save DC and Advantage on spell attacks for 1 minute. (1 left)")
    r = enc.cast(srd, "Thunderwave", targets=["goblin-1"])       # 2d8 = 3 + 4, then a Con save of 10
    assert r.dc == 14
    enc.turns["Ren"].action = True
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-1"]).outcomes[0]
    assert o.hit and o.attack_roll.rolls == (3, 17)


def test_innate_sorcery_ends_after_a_minute(srd, ren3):
    enc, _ren, _ = fight(srd, ren3, [])
    enc.innate_sorcery(srd)
    for _ in range(9):
        next_turn_of(enc, "Ren")
    assert "Ren" in enc.innate
    enc.end_turn()
    while enc.current != "Ren":
        enc.start_turn()
        enc.end_turn()
    notes = enc.start_turn()
    assert "Ren" not in enc.innate and "✨ Ren's Innate Sorcery fades." in notes


def test_innate_sorcery_uses(srd, ren):
    enc, _, _ = fight(srd, replace(ren, resources_spent={"innate-sorcery": 2}), [])
    with pytest.raises(ActionError, match="Long Rest"):
        enc.innate_sorcery(srd)
    assert enc.turns["Ren"].bonus_action
