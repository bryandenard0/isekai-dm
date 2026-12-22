"""What each unique Gift does in a fight. Gifts a player uses have a `run`; the others answer moments of the fight by
themselves (hooks.py). `run(enc, srd, me, g, step)` checks everything and returns what then happens, as a function that
gives the lines: a refusal raises ActionError, so nothing is spent before the Gift is sure to work."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.character import Character

MOMENTS = ("always", "fight_start", "turn_start", "turn_end", "bonus", "free", "hit", "miss", "kill", "save", "attacked",
           "hurt", "ally_hurt", "ally_attacked", "down", "ally_down")


@dataclass(frozen=True)
class Trick:
    key: str
    moment: str
    run: Callable | None = None              # None: it answers by itself
    target: str | None = None                # "ally" or "foe" when it needs someone named
    square: str | None = None                # "needed" or "optional"
    options: tuple[str, ...] = ()
    option_needed: bool = False
    amount: bool = False
    next_attack: bool = False                # planned before an attack, and spent only if that attack needs it
    late_price: bool = False                 # the price comes when the effect does, not when it is used


def gift_dc(ch: Character) -> int:
    """8 + Proficiency Bonus + the holder's best ability modifier."""
    return 8 + proficiency_bonus(ch.level) + max(modifier(n) for n in ch.ability_scores.values())


@lru_cache(maxsize=1)
def all_tricks() -> dict[str, Trick]:
    from isekai_dm.gifts.tricks import actions, answers, passive, strikes  # they import the combat modules
    return {t.key: t for t in (*passive.TRICKS, *actions.TRICKS, *strikes.TRICKS, *answers.TRICKS)}


def trick(key: str) -> Trick:
    return all_tricks()[key]
