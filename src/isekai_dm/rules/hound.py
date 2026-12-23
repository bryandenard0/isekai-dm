"""The dog of a Pugilist with the Dog and Hound subclass, between fights: `Character.hound` is
{"name", "hp", "dice_spent", "fallen"}, and "gone" once it is too late to bring a fallen one back. The numbers it fights
with are in combat/hound.py."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.srd import Srd

DOG_AND_HOUND = "dog-and-hound"
DEFAULT_NAME = "Biscuit"
HP_PER_LEVEL = 5
HIT_DIE = 8
CON = 3                              # what its Constitution counts as
REVIVE_COST = 2                      # Moxie Points
WASTE = 4                            # a Hit Die is spent once at least this much is missing


def hound_max_hp(ch: Character) -> int:
    return 5 + HP_PER_LEVEL * ch.level


def hound_ac(ch: Character) -> int:
    return 12 + modifier(ch.ability_scores["con"])


def new_hound(ch: Character, name: str) -> dict:
    return {"name": name, "hp": hound_max_hp(ch), "dice_spent": 0, "fallen": False}


def revive(srd: Srd, ch: Character) -> Character:
    """A minute's work and 2 Moxie Points bring a fallen hound back with all its HP. Raises ActionError."""
    dog = ch.hound
    if dog is None:
        raise ActionError(f"{ch.name} has no hound.")
    if not dog["fallen"]:
        raise ActionError(f"{dog['name']} is alive and well enough.")
    if dog.get("gone"):
        raise ActionError(f"It's too late to bring {dog['name']} back. After a Long Rest, a new dog finds {ch.name}.")
    left = uses_left(srd, ch).get("moxie", 0)
    if left < REVIVE_COST:
        raise ActionError(f"Bringing {dog['name']} back costs {REVIVE_COST} Moxie Points; {ch.name} has {left}.")
    return replace(spend(srd, ch, "moxie", REVIVE_COST), hound=new_hound(ch, dog["name"]))


def rest_hound(ch: Character, dice: int, rng: Rng, *, keep_below: int = 1) -> tuple[dict | None, str]:
    """A Short Rest: the hound spends its own Hit Dice, up to `dice` of them. (the hound afterwards, a note)."""
    dog = ch.hound
    if dog is None:
        return None, ""
    if dog["fallen"]:
        return {**dog, "gone": True}, ""
    top, hp, spent = hound_max_hp(ch), dog["hp"], dog["dice_spent"]
    while spent < ch.level and spent - dog["dice_spent"] < dice and top - hp >= min(keep_below, WASTE):
        hp = min(top, hp + rng.randint(1, HIT_DIE) + CON)
        spent += 1
    note = f"{dog['name']} the hound: +{hp - dog['hp']} HP." if hp > dog["hp"] else ""
    return {**dog, "hp": hp, "dice_spent": spent}, note
