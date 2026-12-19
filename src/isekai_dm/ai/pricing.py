"""What a model call costs, in whole cents for the spend ledger. All arithmetic is in integers.

Rates are in thousandths of a cent per million tokens: (input, output, cache write, cache read). Cache writes use the
5-minute TTL, 1.25x input. Checked against Anthropic's published prices on 2026-12-19; re-check when they change."""
from __future__ import annotations

from isekai_dm.ai.client import Usage

RATES: dict[str, tuple[int, int, int, int]] = {
    "claude-sonnet-5-5": (200_000, 1_000_000, 250_000, 10_000),      # $2 / $10, cache read $0.10
    "claude-opus-5-5": (400_000, 2_000_000, 500_000, 20_000),        # $4 / $20, cache read $0.20
    "claude-haiku-5-5": (10_000, 50_000, 12_500, 1_000),             # $0.10 / $0.50 (prompts up to 100K tokens)
}
_PER_CENT = 1_000 * 1_000_000


class UnknownModel(ValueError):
    pass


def check_model(model: str) -> None:
    if model not in RATES:
        raise UnknownModel(f"No price for model '{model}'. Known: {', '.join(sorted(RATES))}.")


def price_cents(model: str, usage: Usage) -> int:
    """The call's cost in cents, rounded up so the ledger never under-counts."""
    check_model(model)
    r_in, r_out, r_write, r_read = RATES[model]
    total = (usage.input_tokens * r_in + usage.output_tokens * r_out
             + usage.cache_write_tokens * r_write + usage.cache_read_tokens * r_read)
    return -(-total // _PER_CENT)
