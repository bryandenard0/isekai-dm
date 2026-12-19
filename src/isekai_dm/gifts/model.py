"""A Gift: one assembled set of parts, with a name. Fixed data the rules engine reads."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from isekai_dm.gifts.parts import DRAWBACKS, EFFECTS, STORY_HEAT, THEMES, TRIGGERS
from isekai_dm.rules.abilities import ABILITY_NAMES, proficiency_bonus

_DICE = re.compile(r"^(\d+)d(\d+)$")
USE_WORDS = {"long": "Long Rest", "short": "Short Rest", "pb": "Long Rest"}


@dataclass(frozen=True)
class Gift:
    id: str
    name: str
    rank: str
    effect: str
    magnitude: int
    trigger: str
    theme: str
    drawback: str
    power: int
    flavor: str
    quest: str | None = None  # A and S Gifts: the personal quest hook

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Gift:
        return cls(**d)

    @property
    def heat(self) -> bool:
        return DRAWBACKS[self.drawback].heat


def growth_steps(level: int) -> int:
    """A Gift grows at levels 3 and 5 (level 1 is its base)."""
    return (level >= 3) + (level >= 5)


def effect_value(gift: Gift, level: int = 1) -> str:
    """The effect's value at this level: dice effects gain one die at levels 3 and 5."""
    effect = EFFECTS[gift.effect]
    value = effect.magnitudes[gift.magnitude - 1][0]
    m = _DICE.match(value)
    if effect.grows == "dice" and m:
        return f"{int(m.group(1)) + growth_steps(level)}d{m.group(2)}"
    return value


def sense_bonus(gift: Gift, level: int) -> int:
    """Sense Gifts grow by +1 to their checks at levels 3 and 5."""
    return growth_steps(level) if EFFECTS[gift.effect].grows == "bonus" else 0


def max_uses(gift: Gift, level: int) -> int | None:
    """Uses per rest at this level (None: always on). Non-dice effects gain a use at levels 3 and 5."""
    trigger = TRIGGERS[gift.trigger]
    if trigger.uses == "always":
        return None
    base = proficiency_bonus(level) if trigger.uses == "pb" else 1
    return base + (growth_steps(level) if EFFECTS[gift.effect].grows == "uses" else 0)


def recharge(gift: Gift) -> str | None:
    """'Long Rest' or 'Short Rest': when its uses come back."""
    return USE_WORDS.get(TRIGGERS[gift.trigger].uses)


def power_text(gift: Gift, level: int = 1) -> str:
    effect, trigger, theme = EFFECTS[gift.effect], TRIGGERS[gift.trigger], THEMES[gift.theme]
    what = effect.text.format(value=effect_value(gift, level), type=theme.damage)
    bonus = sense_bonus(gift, level)
    if bonus:
        what += f", and +{bonus} to them"
    uses = max_uses(gift, level)
    if uses is not None and trigger.uses == "pb":
        when = f"{trigger.text.split(', Proficiency Bonus')[0]}, {uses} times per Long Rest"
    elif uses is not None and uses > 1:
        when = f"{trigger.text.rsplit(', once', 1)[0]}, {uses} times per {USE_WORDS[trigger.uses]}"
    else:
        when = trigger.text
    return f"{when}: {what}."


def drawback_text(gift: Gift, lessened: bool = False) -> str:
    d, theme = DRAWBACKS[gift.drawback], THEMES[gift.theme]
    text = d.lessened if lessened and d.lessened else d.text
    return text.format(opposite=theme.opposite, ability=ABILITY_NAMES[theme.weak_save])


def heat_text(gift: Gift) -> str | None:
    return STORY_HEAT if gift.heat else None
