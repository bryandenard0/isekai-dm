"""Players against each other (Plan 14): a duel's life, from the challenge to the result. The fight itself is an ordinary
Fight, stored under the duel's id where a party's fight uses the party's name.

A friendly duel is practice (a house rule): fresh copies fight, and the real characters never change."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.bot.fights import LIGHT, Fight, open_fight
from isekai_dm.bot.tournament import ARENA
from isekai_dm.combat.combatant import from_character
from isekai_dm.combat.encounter import DRAW
from isekai_dm.combat.stealth import SIDES
from isekai_dm.rules.character import Character
from isekai_dm.rules.gear import items_of, with_items
from isekai_dm.rules.rest import long_rest
from isekai_dm.srd import Srd

SQUARES = ("A4", "J5", "E8", "F1")


def practice_copy(srd: Srd, ch: Character) -> Character:
    """The character at their best: full HP, every slot, use and charge back, no Exhaustion."""
    ready = with_items(srd, ch, [replace(i, spent=0) for i in items_of(srd, ch)])
    return long_rest(replace(ready, exhaustion=0, focus=None)).character


def side_of(name: str) -> str:
    """A duelist's side is their name, unless the engine uses that word for something else."""
    return f"{name}'s side" if name in (*SIDES, DRAW) else name


def start_bout(srd: Srd, store, server: str, key: str, thread: str, fighters: dict[str, str], reason: str,
               rng: random.Random, now: float, *, practice: bool, kind: str = "duel", duel: str | None = None) -> Fight:
    """These players, each on their own side, in the arena. Raises FightError."""
    real = {p: store.character_of(server, p) for p in fighters}
    sides = [from_character(srd, practice_copy(srd, ch) if practice else ch, side=side_of(ch.name), protected=practice)
             for ch in real.values()]
    places = dict(zip(fighters.values(), SQUARES, strict=False))
    layout = {"size": ARENA["size"], "positions": places,
              "terrain": {t["kind"]: t["squares"] for t in ARENA["terrain"]}}
    return open_fight(srd, store, server, key, thread, sides, [], layout, LIGHT[ARENA["light"]], fighters, reason, rng,
                      now, kind=kind, nonlethal=practice, duel=duel, practice=practice)


def start_duel(srd: Srd, store, server: str, duel: dict, rng: random.Random, now: float) -> Fight:
    """The duel's fight begins in its thread."""
    names = list(duel["players"].values())
    how = "to the death" if duel["lethal"] else "for practice"
    who = f"{', '.join(names[:-1])} and {names[-1]}"
    with store.locked():
        return start_bout(srd, store, server, duel["id"], duel["thread"], duel["players"], f"{who} fight {how}.", rng, now,
                          practice=not duel["lethal"], duel=duel["id"])
