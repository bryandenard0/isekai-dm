"""Short and Long Rests (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.srd import Srd


@dataclass(frozen=True)
class RestResult:
    character: Character
    healed: int
    rolls: tuple[int, ...]
    notes: tuple[str, ...]


def _alive(ch: Character) -> None:
    if ch.dead:
        raise ValueError(f"{ch.name} is dead and can't rest.")


def short_rest(srd: Srd, ch: Character, dice: int, rng: Rng) -> RestResult:
    """Spend up to `dice` Hit Point Dice, each healing its roll + Con modifier (minimum 0), stopping at full HP."""
    _alive(ch)
    die = srd.cls(ch.class_index)["hit_die"]
    con = modifier(ch.ability_scores["con"])
    available = max(0, ch.level - ch.hit_dice_spent)
    hp, spent, rolls = ch.current_hp, ch.hit_dice_spent, []
    for _ in range(min(max(0, dice), available)):
        if hp >= ch.max_hp:
            break
        roll = rng.randint(1, die)
        rolls.append(roll)
        hp = min(ch.max_hp, hp + max(0, roll + con))
        spent += 1
    notes = (f"Spent {len(rolls)} Hit Point Dice (d{die}); {available - len(rolls)} left.",)
    return RestResult(replace(ch, current_hp=hp, hit_dice_spent=spent), hp - ch.current_hp, tuple(rolls), notes)


def long_rest(ch: Character) -> RestResult:
    """All HP and spent Hit Point Dice back, one Exhaustion level removed, Temporary HP end."""
    _alive(ch)
    new = replace(ch, current_hp=ch.max_hp, temp_hp=0, hit_dice_spent=0, exhaustion=max(0, ch.exhaustion - 1))
    notes = ("Hit points and Hit Point Dice fully restored.",)
    if ch.exhaustion:
        notes += (f"Exhaustion drops to level {new.exhaustion}.",)
    return RestResult(new, ch.max_hp - ch.current_hp, (), notes)
