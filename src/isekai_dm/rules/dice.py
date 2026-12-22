"""Dice: parse expressions like '1d20+5', roll them with an injected random source."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class DiceError(ValueError):
    """A dice expression could not be understood or rolled."""


class Rng(Protocol):
    def randint(self, a: int, b: int) -> int: ...


class FixedRng:
    """Returns preset values in order. For tests and replays."""

    def __init__(self, values: list[int]):
        self._values = list(values)

    def randint(self, a: int, b: int) -> int:
        assert self._values, "FixedRng ran out of values"
        value = self._values.pop(0)
        assert a <= value <= b, f"FixedRng value {value} is outside {a}..{b}"
        return value


class RollMode(Enum):
    NORMAL = "normal"
    ADVANTAGE = "advantage"
    DISADVANTAGE = "disadvantage"


def combine_modes(advantage: bool, disadvantage: bool) -> RollMode:
    """Advantage and disadvantage together cancel out."""
    if advantage and not disadvantage:
        return RollMode.ADVANTAGE
    if disadvantage and not advantage:
        return RollMode.DISADVANTAGE
    return RollMode.NORMAL


@dataclass(frozen=True)
class DiceExpr:
    count: int
    sides: int
    modifier: int = 0

    def __str__(self) -> str:
        mod = f"{self.modifier:+d}" if self.modifier else ""
        return f"{self.count}d{self.sides}{mod}"


_PATTERN = re.compile(r"^\s*(\d{0,3})\s*d\s*(\d{1,3})\s*(?:([+-])\s*(\d{1,4}))?\s*$", re.IGNORECASE)


def parse(expr: str) -> DiceExpr:
    if not isinstance(expr, str):
        raise DiceError(f"{expr!r} is not a dice expression like 1d20+5.")
    match = _PATTERN.match(expr)
    if not match:
        raise DiceError(f"'{expr}' is not a dice expression like 1d20+5.")
    count = int(match.group(1)) if match.group(1) else 1
    sides = int(match.group(2))
    if not 1 <= count <= 100:
        raise DiceError(f"'{expr}': roll between 1 and 100 dice.")
    if not 2 <= sides <= 100:
        raise DiceError(f"'{expr}': dice need between 2 and 100 sides.")
    modifier = int(match.group(4) or 0) * (-1 if match.group(3) == "-" else 1)
    return DiceExpr(count, sides, modifier)


@dataclass(frozen=True)
class RollResult:
    expr: DiceExpr
    rolls: tuple[int, ...]
    kept: tuple[int, ...]
    modifier: int
    total: int
    natural: int | None
    mode: RollMode = RollMode.NORMAL


def best_roll(expr: str | DiceExpr, extra_dice: int = 0) -> RollResult:
    """Every die at its highest, without rolling."""
    e = parse(expr) if isinstance(expr, str) else expr
    rolls = (e.sides,) * (e.count + extra_dice)
    return RollResult(expr=e, rolls=rolls, kept=rolls, modifier=e.modifier, total=sum(rolls) + e.modifier, natural=None,
                      mode=RollMode.NORMAL)


def roll(expr: str | DiceExpr, rng: Rng, mode: RollMode = RollMode.NORMAL, extra_dice: int = 0) -> RollResult:
    e = parse(expr) if isinstance(expr, str) else expr
    single_d20 = e.count == 1 and e.sides == 20 and extra_dice == 0
    if mode is not RollMode.NORMAL:
        if not single_d20:
            raise DiceError(f"Advantage and disadvantage only apply to a single d20, not {e}.")
        rolls = (rng.randint(1, 20), rng.randint(1, 20))
        kept = (max(rolls),) if mode is RollMode.ADVANTAGE else (min(rolls),)
    else:
        rolls = tuple(rng.randint(1, e.sides) for _ in range(e.count + extra_dice))
        kept = rolls
    return RollResult(
        expr=e, rolls=rolls, kept=kept, modifier=e.modifier,
        total=sum(kept) + e.modifier, natural=kept[0] if single_d20 else None, mode=mode,
    )
