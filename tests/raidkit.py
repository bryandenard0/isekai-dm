"""Eight graduates and a raid, for the tests of Plan 18."""
import random
from dataclasses import replace

import pytest
import test_quest_play as play
from test_bot_quests import G, graduate
from test_quest_play import Talker, opened, status

from isekai_dm.bot import quests as qs
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import start_boss_fight, start_fight
from isekai_dm.bot.store import SqliteStore

DAY = 86400.0
clock = play.clock                               # a fixture
WHO = ("Kaito", "Mira", "Sora", "Rin", "Goro", "Mei", "Lin", "Fen")   # the last two are from conftest
RAIDERS = [str(101 + i) for i in range(8)]
NEWCOMER = "199"


def raid_text(title="The Quarry King", **more):
    return {"title": title, "giver": "Old Wen", "place": "Saltmere", "hook": "Something big has taken the quarry.",
            "goal": "Bring down Old Grist.", "secret": "Wen's brother let him in.", "boss_name": "Old Grist", **more}


@pytest.fixture
def core(srd, clock, lin, fen):
    core = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(7), primer="Aetheris.",
                   client=Talker([]))
    for p, who in zip(RAIDERS, WHO, strict=True):
        if who in ("Lin", "Fen"):
            core.store.save_character(G, p, lin if who == "Lin" else fen)
        else:
            core.command(G, p, "pregen", name=who)
        graduate(core, p)
    return core


def raid(core, title="The Quarry King", boss="giant", **more):
    return qs.add_quest(core.store, G, {**raid_text(title, **more), "kind": "raid", "difficulty": "hard", "boss": boss},
                        "board", core.clock())["id"]


def press(core, player, n, choice="join"):
    """A button on the raid's posts. Joining has already been asked "are you sure?"."""
    choice = f"sure:{player}" if choice == "join" else choice
    return core.button(G, player, f"isekai:quest:{G}:{n}:{choice}")


def seated(core, count, **kw):
    n = raid(core, **kw)
    for p in RAIDERS[:count]:
        press(core, p, n)
    return n


def members(core, n):
    return (core.store.load_party(G, f"❖{n}") or {"members": []})["members"]


def called(core, count=6, **kw):
    """A raid of this many, and the first of them has just called it."""
    n = seated(core, count, **kw)
    return n, press(core, RAIDERS[0], n, "call")


def here(core, n, *players):
    out = []
    for p in players:
        out += press(core, p, n, "here")
    return out


def group_of(core, n):
    return core.store.load_party(G, f"❖{n}")


# --- in its fights ---
SQUARES = [f"{c}{r}" for r in (1, 2) for c in "ABCDEFGH"]
SPEC = {"reason": "The king of the quarry wakes.", "boss_square": "F10", "terrain": [], "light": "bright",
        "follower_squares": ["D11", "E11", "G11", "H11", "I11"], "party_start": SQUARES}
GUARDS = {"reason": "Guards.", "enemies": [{"monster": "Goblin Warrior", "count": 3, "squares": ["A9", "B9", "C9"]}],
          "size": [12, 12], "terrain": [], "party_start": SQUARES, "light": "bright", "surprise": "none"}


def under_way(core, count=5, **kw):
    """A raid of this many level 3 graduates, in its thread."""
    for p in RAIDERS[:count]:
        core.store.update_character(G, p, lambda ch: replace(ch, level=max(ch.level, 3)))
    n, out = called(core, count, **kw)
    out = here(core, n, *RAIDERS[1:count])
    opened(core, out)
    core.tick([G])                               # the DM opens the scene
    assert status(core, n)[0] == "on"
    return n


def boss_fight(core, n, **more):
    return start_boss_fight(core.srd, core.store, G, f"❖{n}", {**SPEC, **more}, random.Random(3), core.clock(),
                            set(core.store.load_party(G, f"❖{n}")["members"]))


def guards(core, n, **more):
    return start_fight(core.srd, core.store, G, f"❖{n}", {**GUARDS, **more}, random.Random(3), core.clock(),
                       players=set(core.store.load_party(G, f"❖{n}")["members"]))
