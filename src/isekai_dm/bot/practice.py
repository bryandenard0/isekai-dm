"""A practice fight: one player, whenever they like, against one monster. It is kept as a duel with a `foe` and no other
player, so it needs no party or session. A fresh copy fights (a house rule): the real character never changes."""
from __future__ import annotations

import random

from isekai_dm.bot import BotError
from isekai_dm.bot.duels import check_free, duel_of, give_up, leavers, practice_copy
from isekai_dm.bot.fights import LIGHT, Fight, open_fight
from isekai_dm.bot.tournament import ARENA
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd

KIND = "practice"
SPOTS = ("B4", "I4")            # the player's square and the foe's
# By the character's level. The simplest play beats each of them more often than not (tests/test_practice_balance.py)
FOES = {1: ("Goblin Minion", "Kobold Warrior", "Bandit", "Zombie"),
        2: ("Goblin Warrior", "Wolf", "Zombie", "Boar"),
        3: ("Skeleton", "Scout", "Black Bear", "Crocodile"),
        4: ("Brown Bear", "Gnoll Warrior", "Tough", "Lion"),
        5: ("Dire Wolf", "Bugbear Warrior", "Ghoul", "Bandit Captain")}
NONE = "You're not in a practice fight."


def ask(store, server: str, player: str, rng: random.Random, now: float) -> dict:
    """The record of a practice fight that waits for its thread. Raises BotError."""
    with store.locked():
        name = check_free(store, server, player, now, me=True)
        level = store.character_of(server, player).level
        duel = {"id": store.next_duel_id(server), "lethal": False, "status": "waiting", "players": {player: name},
                "ready": {player: now}, "missed": {}, "asked_by": player, "reason": "", "answer": "", "thread": "",
                "channel": "", "at": now, "yielding": [], "out": [], "foe": rng.choice(FOES[min(level, max(FOES))])}
        store.save_duel(server, duel)
    return duel


def start(srd: Srd, store, server: str, duel: dict, rng: random.Random, now: float) -> Fight:
    """The fight begins in its thread. Raises FightError."""
    [(player, name)] = duel["players"].items()
    foe = from_monster(srd, duel["foe"], combatant_id="foe")
    layout = {"size": ARENA["size"], "positions": {"foe": SPOTS[1]}, "party_start": [SPOTS[0]],
              "terrain": {t["kind"]: t["squares"] for t in ARENA["terrain"]}}
    with store.locked():
        me = from_character(srd, practice_copy(srd, store.character_of(server, player)), protected=True)
        return open_fight(srd, store, server, duel["id"], duel["thread"], [me], [foe], layout, LIGHT[ARENA["light"]],
                          duel["players"], f"{name} practices against {a_or_an(foe.name)}.", rng, now, kind=KIND,
                          nonlethal=True, duel=duel["id"], practice=True)


def stop(store, server: str, player: str) -> dict:
    """The player has had enough. Returns the record as it was; the core ends the fight when no round is being played."""
    with store.locked():
        duel = duel_of(store, server, player)
        if duel is None or not duel.get("foe"):
            raise BotError(NONE)
        if player in duel["yielding"]:
            raise BotError("It's already ending.")
        return give_up(store, server, player)


def ending(store, server: str, duel: dict, fight: Fight, over: str | None, longest: int) -> str | None:
    """How the fight ends now, or None while it goes on. `over` is the side that won the round just played."""
    [(player, name)] = fight.fighters.items()
    if over is None and leavers(store, server, duel, fight):
        why = "" if player in duel["yielding"] else " Nobody is playing it." if duel["missed"].get(player) else ""
        return f"🏁 The practice fight ends.{why}"
    over = over or fight.enc.is_over()
    if over is None and fight.enc.round <= longest:
        return None
    winner = {"party": name, "enemy": f"The {duel['foe']}"}.get(over)
    return f"🏁 {winner} wins the practice fight!" if winner else "🏁 Time is up: nobody wins the practice fight."
