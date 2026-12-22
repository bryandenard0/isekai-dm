"""Two libraries of fixed data. `unique.json` holds the 120 hand-designed Gifts; `gifts.json` holds the 1,000 generated
ones that came before, still readable for the characters who hold them. New offers come from only one of them."""
from __future__ import annotations

import json
from functools import lru_cache

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.generate import DATA_PATH, Library
from isekai_dm.gifts.model import AnyGift, Gift, UniqueGift

OFFERED = "unique"                 # which library new offers come from: "old" | "unique"


@lru_cache(maxsize=1)
def load_library() -> Library:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return Library(tuple(Gift.from_dict(g) for g in data["gifts"]), data["summary"])


@lru_cache(maxsize=1)
def unique_library() -> tuple[UniqueGift, ...]:
    data = json.loads(DATA_PATH.with_name("unique.json").read_text(encoding="utf-8"))
    return tuple(UniqueGift.from_dict(g) for g in data)


@lru_cache(maxsize=1)
def _by_id() -> dict[str, AnyGift]:
    return {g.id: g for g in (*load_library().gifts, *unique_library())}


def gift(gift_id: str) -> AnyGift:
    try:
        return _by_id()[gift_id]
    except KeyError:
        raise GiftError(f"There's no Gift '{gift_id}' in the library.") from None


@lru_cache(maxsize=1)
def _tricks() -> dict[str, str]:
    return {g.id: g.trick for g in unique_library()}


def holds(ch, trick: str) -> UniqueGift | None:
    """This character's Gift, when it is the unique one with this trick ("cats-landing"). `ch` may be None."""
    if ch is None or not ch.gift_id or _tricks().get(ch.gift_id) != trick:
        return None
    return gift(ch.gift_id)


def by_rank(rank: str) -> tuple[AnyGift, ...]:
    """The Gifts of a rank that can be offered."""
    return tuple(g for g in (unique_library() if OFFERED == "unique" else load_library().gifts) if g.rank == rank)


def find(name: str) -> AnyGift:
    for g in (*unique_library(), *load_library().gifts):
        if g.name.lower() == name.strip().lower():
            return g
    raise GiftError(f"There's no Gift called '{name}' in the library.")
