"""A character's Gift uses: how many per rest, spending one, and what a rest gives back."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import Gift, max_uses, recharge
from isekai_dm.rules.character import Character

GIFT_KEY = "gift"  # the key in Character.resources_spent


def character_gift(ch: Character) -> Gift | None:
    return gift(ch.gift_id) if ch.gift_id else None


def gift_max_uses(ch: Character) -> int | None:
    """Uses per rest at the character's level; None for no Gift or an always-on one."""
    g = character_gift(ch)
    return None if g is None else max_uses(g, ch.level)


def gift_uses_left(ch: Character) -> int | None:
    top = gift_max_uses(ch)
    return None if top is None else max(0, top - ch.resources_spent.get(GIFT_KEY, 0))


def gift_recharge(ch: Character) -> str | None:
    g = character_gift(ch)
    return None if g is None else recharge(g)


def spend_gift_use(ch: Character) -> Character:
    g = character_gift(ch)
    if g is None:
        raise GiftError(f"{ch.name} has no Gift.")
    left = gift_uses_left(ch)
    if left is None:
        return ch  # always on: nothing to spend
    if left < 1:
        raise GiftError(f"{g.name} has no uses left until a {recharge(g)}.")
    spent = dict(ch.resources_spent)
    spent[GIFT_KEY] = spent.get(GIFT_KEY, 0) + 1
    return replace(ch, resources_spent=spent)
