import pytest

from isekai_dm.rules.abilities import (
    apply_background_increase,
    assign_standard_array,
    modifier,
    proficiency_bonus,
)
from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import load_srd

KAITO = {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}


@pytest.mark.parametrize("score,mod", [(1, -5), (8, -1), (10, 0), (15, 2), (16, 3), (20, 5)])
def test_modifier(score, mod):
    assert modifier(score) == mod


@pytest.mark.parametrize("level,pb", [(1, 2), (4, 2), (5, 3), (9, 4)])
def test_proficiency_bonus(level, pb):
    assert proficiency_bonus(level) == pb


def test_standard_array_must_be_used_exactly_once():
    assert assign_standard_array(KAITO) == KAITO
    with pytest.raises(CreationError):
        assign_standard_array({**KAITO, "cha": 15})


def test_standard_array_needs_all_six_abilities():
    with pytest.raises(CreationError):
        assign_standard_array({k: v for k, v in KAITO.items() if k != "cha"})


def test_criminal_plus_one_each():
    crim = load_srd().background("criminal")
    out = apply_background_increase(KAITO, crim, {"dex": 1, "con": 1, "int": 1})
    assert (out["dex"], out["con"], out["int"]) == (16, 15, 13)
    assert KAITO["dex"] == 15  # input not mutated


def test_criminal_plus_two_plus_one():
    out = apply_background_increase(KAITO, load_srd().background("criminal"), {"dex": 2, "con": 1})
    assert (out["dex"], out["con"]) == (17, 15)


@pytest.mark.parametrize("bad", [
    {"str": 2, "dex": 1},            # str is not a Criminal ability
    {"dex": 3},                      # +3 is never allowed
    {"dex": 2, "con": 2},            # must be +2/+1 or +1/+1/+1
    {"dex": 1, "con": 1},            # +1/+1 needs all three
])
def test_invalid_increases(bad):
    with pytest.raises(CreationError):
        apply_background_increase(KAITO, load_srd().background("criminal"), bad)


def test_no_score_above_20():
    with pytest.raises(CreationError):
        apply_background_increase({**KAITO, "dex": 19}, load_srd().background("criminal"), {"dex": 2, "con": 1})


def test_error_message_names_allowed_abilities():
    with pytest.raises(CreationError) as e:
        apply_background_increase(KAITO, load_srd().background("criminal"), {"str": 2, "dex": 1})
    assert "Dexterity" in str(e.value) and "Strength" in str(e.value)
