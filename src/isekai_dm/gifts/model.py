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

    @property
    def opposite(self) -> str:
        return THEMES[self.theme].opposite

    @property
    def weak_save(self) -> str:
        return THEMES[self.theme].weak_save

    @property
    def when(self) -> str:
        return TRIGGERS[self.trigger].when


@dataclass(frozen=True)
class UniqueGift:
    """One of the 120 hand-designed Gifts: a trick no other Gift has. `{x}` in its text is the number that grows."""
    id: str
    name: str
    rank: str
    where: str                  # "fight" | "story"
    when: str                   # "always" (fires by itself) | "bonus" | "free" | "hit" | "miss" | "story"
    text: str
    uses: int | None            # at level 1; None for always on
    per: str                    # "long" | "short" | "fight" | "always"
    grows: str                  # "uses" | "late" (one use, at level 5) | "number" | "more"
    base: int
    step: int
    more: tuple[str, ...]       # "more": the sentence added at level 3, and the one that replaces it at level 5
    price: str                  # a drawback's key, or "quirk"
    price_arg: str | None       # its damage type, save ability or skill
    flavor: str
    quest: str | None = None

    def to_dict(self) -> dict:
        return {**asdict(self), "more": list(self.more)}

    @classmethod
    def from_dict(cls, d: dict) -> UniqueGift:
        return cls(**{**d, "more": tuple(d["more"])})

    @property
    def trick(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower().replace("'", ""))

    @property
    def drawback(self) -> str:
        return self.price

    @property
    def opposite(self) -> str | None:
        return self.price_arg

    @property
    def weak_save(self) -> str | None:
        return self.price_arg

    @property
    def heat(self) -> bool:
        return self.rank == "S"

    def number(self, level: int) -> int:
        """The number that grows: dice, feet or a bonus."""
        return self.base + self.step * growth_steps(level)


AnyGift = Gift | UniqueGift


def for_the_story(g: AnyGift) -> bool:
    """A unique Gift that works outside fights only."""
    return isinstance(g, UniqueGift) and g.where == "story"


def where_text(g: AnyGift) -> str | None:
    """Where a unique Gift works, for the offer card. The old ones are all for fights."""
    if not isinstance(g, UniqueGift):
        return None
    return "📖 In the story" if g.where == "story" else "⚔️ In a fight"


def text_at(g: UniqueGift, level: int = 1) -> str:
    """What it does at this level, without its limit."""
    text = g.text.replace("{x}", str(g.number(level)))
    steps = growth_steps(level)
    return f"{text} {g.more[steps - 1]}" if g.more and steps else text


def limit_text(g: UniqueGift, level: int = 1) -> str:
    if g.per == "always":
        return "Always on."
    n = unique_uses(g, level)
    each = {"long": "per Long Rest", "short": "per Short Rest", "fight": "a fight"}[g.per]
    return f"{'Once' if n == 1 else f'{n} times'} {each}."


def unique_uses(g: UniqueGift, level: int) -> int | None:
    """Uses per rest or per fight."""
    if g.uses is None:
        return None
    return g.uses + (growth_steps(level) if g.grows == "uses" else (level >= 5) if g.grows == "late" else 0)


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


def max_uses(gift: AnyGift, level: int) -> int | None:
    """Uses per rest at this level (None: always on, or counted by the fight). Non-dice effects gain a use at levels 3
    and 5."""
    if isinstance(gift, UniqueGift):
        return None if gift.per == "fight" else unique_uses(gift, level)
    trigger = TRIGGERS[gift.trigger]
    if trigger.uses == "always":
        return None
    base = proficiency_bonus(level) if trigger.uses == "pb" else 1
    return base + (growth_steps(level) if EFFECTS[gift.effect].grows == "uses" else 0)


def recharge(gift: AnyGift) -> str | None:
    """'Long Rest' or 'Short Rest': when its uses come back."""
    if isinstance(gift, UniqueGift):
        return USE_WORDS.get(gift.per)
    return USE_WORDS.get(TRIGGERS[gift.trigger].uses)


def power_text(gift: AnyGift, level: int = 1) -> str:
    if isinstance(gift, UniqueGift):
        return f"{text_at(gift, level)} {limit_text(gift, level)}"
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


def drawback_text(gift: AnyGift, lessened: bool = False) -> str:
    if gift.drawback == "quirk":
        return f"Disadvantage on {gift.price_arg.replace('-', ' ').title().replace(' Of ', ' of ')} checks."
    d = DRAWBACKS[gift.drawback]
    text = d.lessened if lessened and d.lessened else d.text
    return text.format(opposite=gift.opposite, ability=ABILITY_NAMES.get(gift.weak_save))


def heat_text(gift: AnyGift) -> str | None:
    return STORY_HEAT if gift.heat else None
