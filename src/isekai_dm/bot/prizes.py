"""The champion's prize: one lasting Rare item, theirs to use or give away but never to sell. Champions from before there
were prizes get theirs when their next session starts."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.bot.fights import fighting
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.tournament import Tournament, champion_players, champions
from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.items import CATALOGUE, Item, item_name
from isekai_dm.rules.treasure import random_item
from isekai_dm.rules.words import counted
from isekai_dm.srd import Srd

LASTING = tuple(k for k, m in CATALOGUE.items() if not m.consumable)


def prize_for(srd: Srd, ch: Character, rng: random.Random) -> Item:
    """A lasting Rare item this character can use. Bracers of Defense only for someone who wears no armor."""
    keys = [k for k in LASTING if k != gear.DEFENSE or ch.armor is None]
    return replace(random_item(srd, "Rare", [ch], rng, keys), prize=True)


def award(srd: Srd, store, server: str, player: str, tournament: str, rng: random.Random,
          given: list[Item] | None = None) -> str:
    """Give the player's character the prize and return its name. It is recorded first, so a crash can't pay twice.
    The item is added to `given`."""
    with store.locked():
        ch = store.character_of(server, player)
        item = prize_for(srd, ch, rng)
        change_profile(store, server, ch.name, lambda p: p["prizes"].append(tournament))
        store.update_character(server, player, lambda now: gear.add(srd, now, item))
    if given is not None:
        given.append(item)
    return item_name(srd, item)


def prize_line(name: str, prize: str) -> str:
    return f"🎁 {name}'s prize: {counted(prize)}. It can be given away, but never sold."


def owed_prize(store, server: str, player: str) -> str | None:
    """The tournament the player's character won without getting a prize, or None. The old records name a team's players,
    not its characters, so a player who has lost or retired a graduate since is owed nothing: that one won it."""
    ch = store.character_of(server, player)
    if ch is None:
        return None
    profile = load_profile(store, server, ch.name)
    if not profile.get("graduated"):
        return None
    if any(load_profile(store, server, c.name).get("graduated") for c in store.fallen_of(server, player)):
        return None
    for t in map(Tournament.from_doc, store.tournaments(server)):
        mine = player in champion_players(t) and (t.fmt == "team" or ch.name in champions(t))
        if t.done and mine and t.name not in profile["prizes"]:
            return t.name
    return None


def pay_owed(srd: Srd, store, server: str, players: list[str], rng: random.Random,
             given: list[Item] | None = None) -> list[str]:
    """Every prize these players are still owed, one line each, after a line for the tournament. Anyone in a
    fight waits: it would save their character without the prize."""
    won_by: dict[str, list[str]] = {}
    for p in players:
        with store.locked():
            won = None if fighting(store, server, p) else owed_prize(store, server, p)
            if won:
                prize = award(srd, store, server, p, won, rng, given)
                won_by.setdefault(won, []).append(prize_line(store.character_of(server, p).name, prize))
    return [line for won, prizes in won_by.items() for line in
            (f"🏆 A messenger from {won} is here, with what a champion is owed.", *prizes)]
