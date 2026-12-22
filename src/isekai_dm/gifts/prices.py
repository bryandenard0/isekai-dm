"""What a Gift costs outside a fight, and what a unique Gift's standing price does to the DM's checks. In a fight the
engine applies prices itself (gifts/use.py)."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.gifts.model import UniqueGift
from isekai_dm.gifts.parts import MAX_GIFT_EXHAUSTION
from isekai_dm.rules.abilities import proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.rules.gift_uses import character_gift

BAD_ROLL = 5
EXHAUSTION_LESSENED = 10


def drags(ch: Character, kind: str, ability: str, skill: str | None) -> bool:
    """Whether a unique Gift's standing price gives this check or save Disadvantage."""
    g = character_gift(ch)
    if not isinstance(g, UniqueGift):
        return False
    if kind == "save":
        return g.price == "weak-ability" and g.price_arg == ability
    return g.price == "quirk" and skill is not None and g.price_arg == skill


def price_outside(ch: Character, rng: Rng) -> tuple[Character, str]:
    """The character after paying for one use in the story, and the line that says so ("" when nothing new)."""
    g = character_gift(ch)
    lessened = ch.gift_quest_done and g.rank in ("A", "S")
    if g.price == "next-check":
        return replace(ch, gift_unsteady=True), f"{ch.name}'s next ability check has Disadvantage."
    if g.price == "blood-price":
        cost = proficiency_bonus(ch.level) * (1 if lessened else 2)
        lost = max(0, min(cost, ch.current_hp - 1))
        return replace(ch, current_hp=ch.current_hp - lost), f"{ch.name} loses {lost} HP (HP {ch.current_hp - lost})."
    levels = 0
    if g.price == "exhaustion":
        levels = 1 if not lessened or rng.randint(1, 20) <= EXHAUSTION_LESSENED else 0
    elif g.price == "exhaustion-plus":
        levels = 1 if lessened else 1 + (rng.randint(1, 20) <= BAD_ROLL)
    else:
        return ch, ""
    now = max(ch.exhaustion, min(MAX_GIFT_EXHAUSTION, ch.exhaustion + levels))
    if now == ch.exhaustion:
        return ch, f"{ch.name}'s Exhaustion stays at {now}."
    gained = "a level" if now == ch.exhaustion + 1 else f"{now - ch.exhaustion} levels"
    return replace(ch, exhaustion=now), f"{ch.name} gains {gained} of Exhaustion (now {now})."
