import json
from dataclasses import replace

import pytest

from isekai_dm.rules.character import Character, build_character
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.rest import long_rest, short_rest
from isekai_dm.rules.spellcasting import (
    SpellError,
    casting_ability,
    expend_slot,
    is_pact_caster,
    max_slots,
    slots_left,
    spell_attack_bonus,
    spell_save_dc,
)


def warlock(srd, level=1):
    ch = build_character(
        srd, name="Yami", class_name="Warlock", species_name="Human", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 15},
        background_increase={"con": 2, "int": 1}, class_skills=["Deception", "Intimidation"],
    )
    return replace(ch, level=level)


def test_dc_and_attack(srd, rin, sora, kaito):
    assert (spell_save_dc(srd, rin), spell_attack_bonus(srd, rin)) == (13, 5)
    assert (casting_ability(srd, sora), spell_save_dc(srd, sora)) == ("wis", 13)
    assert casting_ability(srd, kaito) is None


def test_slots_by_level(srd, rin):
    assert max_slots(srd, rin) == {1: 2}
    assert max_slots(srd, replace(rin, level=3)) == {1: 4, 2: 2}


def test_non_caster_has_no_slots(srd, kaito):
    assert max_slots(srd, kaito) == {}
    with pytest.raises(SpellError):
        spell_save_dc(srd, kaito)


def test_warlock_pact_slots(srd):
    w = warlock(srd, level=3)
    assert max_slots(srd, w) == {2: 2} and is_pact_caster(w)


def test_expend_and_run_out(srd, rin):
    r = expend_slot(srd, expend_slot(srd, rin, 1), 1)
    assert slots_left(srd, r) == {1: 0}
    with pytest.raises(SpellError, match="no level 1 spell slots left"):
        expend_slot(srd, r, 1)
    with pytest.raises(SpellError):
        expend_slot(srd, rin, 2)


def test_rests_restore_slots(srd, rin):
    spent = expend_slot(srd, rin, 1)
    assert slots_left(srd, short_rest(srd, spent, dice=0, rng=FixedRng([])).character) == {1: 1}
    assert slots_left(srd, long_rest(spent).character) == {1: 2}
    w = expend_slot(srd, warlock(srd, level=3), 2)
    assert slots_left(srd, short_rest(srd, w, dice=0, rng=FixedRng([])).character) == {2: 2}


def test_slot_state_round_trips(srd, rin):
    spent = expend_slot(srd, rin, 1)
    assert Character.from_dict(json.loads(json.dumps(spent.to_dict()))) == spent


def test_old_saves_without_spell_fields_load(kaito):
    d = kaito.to_dict()
    for key in ("cantrips", "prepared_spells", "spellbook", "slots_expended"):
        d.pop(key, None)
    assert Character.from_dict(d) == kaito
