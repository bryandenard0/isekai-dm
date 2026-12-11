import pytest

from isekai_dm.rules.dice import DiceError, DiceExpr, FixedRng, RollMode, combine_modes, parse, roll


@pytest.mark.parametrize("text,expected", [
    ("1d20+5", DiceExpr(1, 20, 5)), ("1D20 + 5", DiceExpr(1, 20, 5)),
    ("d20-1", DiceExpr(1, 20, -1)), ("2d6", DiceExpr(2, 6, 0)),
])
def test_parse_valid(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize("text", ["d20+", "3x6", "", "0d6", "1d1", "101d6"])
def test_parse_invalid(text):
    with pytest.raises(DiceError):
        parse(text)


def test_expression_prints_compactly():
    assert str(DiceExpr(1, 20, 5)) == "1d20+5"
    assert str(DiceExpr(1, 20, -1)) == "1d20-1"
    assert str(DiceExpr(2, 6)) == "2d6"


def test_roll_sums_dice_and_modifier():
    r = roll("2d6+3", FixedRng([4, 5]))
    assert (r.rolls, r.total, r.natural) == ((4, 5), 12, None)


def test_advantage_keeps_higher():
    r = roll("1d20+2", FixedRng([4, 17]), RollMode.ADVANTAGE)
    assert (r.rolls, r.kept, r.total, r.natural) == ((4, 17), (17,), 19, 17)


def test_disadvantage_keeps_lower():
    assert roll("1d20", FixedRng([4, 17]), RollMode.DISADVANTAGE).total == 4


def test_advantage_and_disadvantage_cancel():
    assert combine_modes(True, True) is RollMode.NORMAL
    assert combine_modes(True, False) is RollMode.ADVANTAGE
    assert combine_modes(False, True) is RollMode.DISADVANTAGE


def test_mode_rejected_for_non_d20():
    with pytest.raises(DiceError):
        roll("2d6", FixedRng([1, 1, 1, 1]), RollMode.ADVANTAGE)


def test_extra_dice_for_crits():
    assert roll("1d8+3", FixedRng([2, 7]), extra_dice=1).total == 12


def test_fixed_rng_rejects_out_of_range_values():
    with pytest.raises(AssertionError):
        roll("1d4", FixedRng([6]))
