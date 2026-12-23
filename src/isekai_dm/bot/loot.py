"""What a fight's end puts in the packs: treasure from the enemies, and what fallen allies carried."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from isekai_dm.bot.fights import Fight
from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.items import Item, coins, item_name
from isekai_dm.rules.treasure import Treasure, roll_treasure, share
from isekai_dm.srd import Srd

HEAD = "💰 **Treasure** (house rule)"


def defeated(srd: Srd, fight: Fight) -> list[dict]:
    """The enemies that were beaten. One that ran off took its purse along."""
    return [srd.monster(c.monster_index) for c in fight.enc.combatants.values()
            if c.side == "enemy" and c.monster_index and not c.left and (c.dead or c.hp == 0)]


def spoils(srd: Srd, fight: Fight, winner: str,
           characters: dict[str, Character]) -> tuple[dict[str, Character], list[str], str]:
    """(the fighters by name with their winnings, the thread's lines, the note for the DM). Only a won fight outside a
    tournament gives anything. The dice are the fight's own, so playing its end again finds the same things."""
    alive = [ch for name, ch in characters.items() if not fight.enc.combatants[name].dead]
    if winner != "party" or fight.kind == "tournament" or not alive:
        return characters, [], ""
    before, new, lines, rng = {ch.name: ch for ch in alive}, dict(characters), [], fight.enc.rng
    beaten = defeated(srd, fight)
    if beaten:
        won, lines = share(srd, roll_treasure(srd, beaten, alive, rng, common_only=fight.kind == "tutorial"), alive, rng)
        new.update(won)
    for name, ch in characters.items():
        left = tuple(gear.items_of(srd, ch))
        if not fight.enc.combatants[name].dead or not (left or ch.copper):
            continue
        things = [replace(i, worn=False, attuned=False) for i in left]
        won, said = share(srd, Treasure(ch.copper, tuple(things)), [new[a.name] for a in alive], rng)
        new.update(won)
        new[name] = gear.with_items(srd, replace(ch, copper=0), [])
        lines += [f"🕯️ What {name} carried goes to the party:", *said]
    return new, [HEAD, *lines] if lines else [], _note(srd, before, new) if lines else ""


def _gained(srd: Srd, was: Character, now: Character) -> list[Item]:
    """What the pack holds now that it didn't: new things go at its end."""
    return gear.items_of(srd, now)[len(gear.items_of(srd, was)):]


def _note(srd: Srd, before: dict[str, Character], new: dict[str, Character]) -> str:
    """Who has what now, for the DM."""
    got = []
    for name, was in before.items():
        things = [item_name(srd, i) for i in _gained(srd, was, new[name])]
        money = new[name].copper - was.copper
        bits = ([coins(money)] if money else []) + things
        if bits:
            got.append(f"{name}: {', '.join(bits)}")
    return (f"What they found, already in their packs: {'; '.join(got)}. Describe finding exactly this, and add "
            "nothing to it.")


def spoils_of(srd: Srd, fight: Fight, winner: str, told: list) -> Callable[[dict[str, Character]], dict[str, Character]]:
    """`spoils` in the shape end_fight takes: it adds (lines, note, the magic items
    found) to `told`."""
    def add(characters: dict[str, Character]) -> dict[str, Character]:
        new, lines, note = spoils(srd, fight, winner, characters)
        magic = [i for name, ch in characters.items() if not fight.enc.combatants[name].dead
                 for i in _gained(srd, ch, new[name]) if i.magic] if lines else []
        told.append((lines, note, magic))
        return new
    return add
