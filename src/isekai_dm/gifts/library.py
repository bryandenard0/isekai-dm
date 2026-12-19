"""The 1,000-Gift library: fixed data the rules engine reads (gifts/data/gifts.json)."""
from __future__ import annotations

import json
from functools import lru_cache

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.generate import DATA_PATH, Library
from isekai_dm.gifts.model import Gift


@lru_cache(maxsize=1)
def load_library() -> Library:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return Library(tuple(Gift.from_dict(g) for g in data["gifts"]), data["summary"])


@lru_cache(maxsize=1)
def _by_id() -> dict[str, Gift]:
    return {g.id: g for g in load_library().gifts}


def gift(gift_id: str) -> Gift:
    try:
        return _by_id()[gift_id]
    except KeyError:
        raise GiftError(f"There's no Gift '{gift_id}' in the library.") from None


def by_rank(rank: str) -> tuple[Gift, ...]:
    return tuple(g for g in load_library().gifts if g.rank == rank)


def find(name: str) -> Gift:
    for g in load_library().gifts:
        if g.name.lower() == name.strip().lower():
            return g
    raise GiftError(f"There's no Gift called '{name}' in the library.")
