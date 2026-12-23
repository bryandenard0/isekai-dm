"""Short and Long Rests (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.rules import gear
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.rules.features import short_rest_resources
from isekai_dm.rules.gift_uses import GIFT_KEY, character_gift, gift_recharge
from isekai_dm.rules.hound import new_hound, rest_hound
from isekai_dm.srd import Srd, load_srd


@dataclass(frozen=True)
class RestResult:
    character: Character
    healed: int
    rolls: tuple[int, ...]
    notes: tuple[str, ...]


def _alive(ch: Character) -> None:
    if ch.dead:
        raise ValueError(f"{ch.name} is dead and can't rest.")


def short_rest(srd: Srd, ch: Character, dice: int, rng: Rng, *, keep_below: int = 1) -> RestResult:
    """Spend up to `dice` Hit Point Dice, each healing its roll + Con modifier (minimum 0), stopping at full HP, or
    once fewer than `keep_below` hit points are missing."""
    _alive(ch)
    die = srd.cls(ch.class_index)["hit_die"]
    con = modifier(ch.ability_scores["con"])
    available = max(0, ch.level - ch.hit_dice_spent)
    hp, spent, rolls = ch.current_hp, ch.hit_dice_spent, []
    for _ in range(min(max(0, dice), available)):
        if ch.max_hp - hp < keep_below:
            break
        roll = rng.randint(1, die)
        rolls.append(roll)
        hp = min(ch.max_hp, hp + max(0, roll + con) * (2 if gear.PERIAPT in gear.active(ch) else 1))
        spent += 1
    notes = (f"Spent {len(rolls)} Hit Point Dice (d{die}); {available - len(rolls)} left.",)
    slots = ch.slots_expended
    if ch.class_index == "warlock" and slots:
        slots = {}
        notes += ("Pact Magic spell slots restored.",)
    resources, restored = short_rest_resources(srd, ch)
    notes += tuple(restored)
    if resources.get(GIFT_KEY) and gift_recharge(ch) == "Short Rest":
        del resources[GIFT_KEY]
        notes += (f"🌀 {character_gift(ch).name}: uses restored.",)
    dog, said = rest_hound(ch, dice, rng, keep_below=keep_below)
    if said:
        notes += (said,)
    new = replace(ch, hound=dog, current_hp=hp, hit_dice_spent=spent, slots_expended=slots, resources_spent=resources)
    if ch.class_index == "pugilist":        # Brace Up lasts 10 minutes, Bloodied But Unbowed until a Short Rest
        new = replace(new, temp_hp=0)
    new, attuned = gear.finish_focus(srd, new)
    if attuned:
        notes += (attuned,)
    return RestResult(new, hp - ch.current_hp, tuple(rolls), notes)


def long_rest(ch: Character, rng: Rng | None = None) -> RestResult:
    """All HP and spent Hit Point Dice back, one Exhaustion level removed, Temporary HP end. `rng` rolls for the charges
    wands regain; without it they regain the average."""
    _alive(ch)
    new = replace(ch, current_hp=ch.max_hp, temp_hp=0, hit_dice_spent=0, exhaustion=max(0, ch.exhaustion - 1),
                  slots_expended={}, resources_spent={}, created_slots={}, gift_unsteady=False)
    if ch.hound is not None:                    # healed, or a new dog has found them
        new = replace(new, hound=new_hound(ch, ch.hound["name"]))
    if ch.familiar_source == "wild-companion":  # the Fey spirit leaves at the end of a Long Rest
        new = replace(new, familiar=None, familiar_source=None)
    notes = ("Hit points and Hit Point Dice fully restored.",)
    if ch.slots_expended:
        notes += ("Spell slots restored.",)
    if any(v for k, v in ch.resources_spent.items() if k != GIFT_KEY):
        notes += ("Class features restored.",)
    if ch.resources_spent.get(GIFT_KEY):
        notes += (f"🌀 {character_gift(ch).name}: uses restored.",)
    if ch.hound is not None and ch.hound["fallen"]:
        notes += (f"A new dog has found {ch.name}, and answers to {ch.hound['name']}.",)
    if ch.exhaustion:
        notes += (f"Exhaustion drops to level {new.exhaustion}.",)
    new, charged = gear.recharge(load_srd(), new, rng)
    notes += tuple(charged)
    new, attuned = gear.finish_focus(load_srd(), new)
    if attuned:
        notes += (attuned,)
    return RestResult(new, ch.max_hp - ch.current_hp, (), notes)
