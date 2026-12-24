"""The tutorial for one player: a party of one, with a Senpai, until they graduate."""
from __future__ import annotations

from isekai_dm.bot import BotError, sessions
from isekai_dm.bot.parties import NAME_MAX, create_party, party_of
from isekai_dm.bot.senpai import newcomers
from isekai_dm.rules.quests import PAIR_XP

OPENING = 30.0               # seconds a new thread may take before /tutorial asks for it again
GRADUATED = ("You've graduated, so the tutorial is behind you. On your own you can play quests: /quest board. A campaign "
             "needs 2 or more players: /party create.")
OPENING_NOW = "Your story's thread is being made. Give it a moment."
HOW_TO = ("{who} This is your story. Write what your character does or says, in your own words, and the DM answers. "
          "Your Senpai is with you, and nobody dies in the tutorial.\n"
          "`/session end` stops for now and `/tutorial` goes on. `/party invite` brings a friend in at any time.")
HOW_TO_BEGIN = ("🧭 **How do you want to begin?**\nStart the tutorial on your own, with a Senpai at your side: friends can "
                "join you later. Or find a party to start with.")
FIND_A_PARTY = ("Look in #{finder}, make your own with /party create, or ask a leader for an invite. If you'd rather "
                "start on your own after all: /tutorial.")


def alone(store, server: str, party: dict) -> bool:
    """One player, still in the tutorial: they may play a campaign's sessions by themselves."""
    return len(party["members"]) < sessions.FEWEST and "quest" not in party and bool(newcomers(store, server, party))


def undecided(store, server: str, player: str) -> bool:
    """A new character who has no one to play with, and hasn't started alone."""
    party = party_of(store, server, player)
    return party is None or (len(party["members"]) == 1 and store.load_session(server, party["name"]) is None)


def _name(store, server: str, who: str) -> str:
    taken, n = {p["name"].casefold() for p in store.parties(server)}, 1
    while True:
        tail = "'s Tale" if n == 1 else f"'s Tale {n}"
        name = who[:NAME_MAX - len(tail)] + tail
        if name.casefold() not in taken:
            return name
        n += 1


def party_for(store, server: str, player: str) -> dict:
    """The party of one they play the tutorial in, made if they have none. Raises BotError."""
    ch = store.character_of(server, player)
    if ch is None or ch.dead:
        raise BotError("You need a character first: /reincarnate.")
    if not newcomers(store, server, {"members": [player]}):
        raise BotError(GRADUATED)
    party = party_of(store, server, player)
    if party is None:
        return create_party(store, server, player, _name(store, server, ch.name))
    if len(party["members"]) > 1:
        raise BotError(f"You're in {party['name']} with others. Its leader starts with /session start.")
    if sessions.active_session(store, server, party["name"]) is not None:
        raise BotError(f"Your story is already going on in {place(party)}.")
    return party


def place(party: dict) -> str:
    return f"<#{party['thread']}>" if party.get("thread") else party["name"]


def note(level: int) -> str:
    """What the DM is told."""
    fights = ("one enemy at a time" if level < 2 else
              f"one enemy at a time, or two worth {PAIR_XP} XP or less together")
    return ("One person plays here, in their tutorial, with only their Senpai beside them. Give them people to talk to: "
            "the Senpai, and whoever they meet. Never set a problem that takes two characters. When they're stuck, the "
            "Senpai asks a question or gives a hint, but the choice stays theirs. The engine allows "
            f"{fights}. After a hard fight, offer a rest.")
