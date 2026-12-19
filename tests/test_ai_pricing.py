import pytest

from isekai_dm.ai.client import Usage
from isekai_dm.ai.pricing import RATES, UnknownModel, check_model, price_cents


def test_rates_per_million_tokens():
    # (input, output, cache write, cache read) in thousandths of a cent per million tokens
    assert RATES["claude-sonnet-5-5"] == (200_000, 1_000_000, 250_000, 10_000)   # $2 / $10, write 1.25x, read $0.10
    assert RATES["claude-haiku-5-5"] == (10_000, 50_000, 12_500, 1_000)
    assert all(isinstance(r, int) for rates in RATES.values() for r in rates)


def test_a_warm_turn_costs_about_a_cent():
    # 0.15¢ cached + 0.4¢ input + 0.4¢ output = 0.95¢, rounded up
    assert price_cents("claude-sonnet-5-5", Usage(2_000, 400, 0, 15_000)) == 1


def test_a_cold_turn_costs_more_than_a_warm_one():
    cold = price_cents("claude-sonnet-5-5", Usage(2_000, 400, 15_000, 0))
    warm = price_cents("claude-sonnet-5-5", Usage(2_000, 400, 0, 15_000))
    assert cold == 5 and cold > warm


def test_rounding_is_up_and_zero_is_free():
    assert price_cents("claude-sonnet-5-5", Usage(1, 0)) == 1
    assert price_cents("claude-sonnet-5-5", Usage(0, 0)) == 0
    assert price_cents("claude-haiku-5-5", Usage(10_000, 1_000)) == 1


def test_unknown_model():
    with pytest.raises(UnknownModel, match="No price for model 'gpt-x'"):
        price_cents("gpt-x", Usage(1, 1))
    with pytest.raises(UnknownModel):
        check_model("claude-made-up")
    check_model("claude-sonnet-5-5")
