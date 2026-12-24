"""The solo dry run: one player begins the tutorial alone, meets a fair fight, plays on another day and is joined by a
friend."""
from __future__ import annotations

import random

from isekai_dm.ai.client import DMRequest, DMResult, text_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, SERVER, WARM, DemoClock, worded
from isekai_dm.srd import load_srd

SOLO_SEED = 3
WHO = {"u1": "Kaito", "u2": "Mira"}
THREAD, TALE = "thread-tale", "Kaito's Tale"
SCENE = "Rain drums on a mill roof. Your Senpai nods at the open door: something in there is breathing."


class SoloClient:
    """The demo's scripted DM."""

    def respond(self, request: DMRequest) -> DMResult:
        return text_result(SCENE, WARM)


def _ambush(count: int) -> dict:
    return {"size": [10, 8], "terrain": [], "light": "bright", "surprise": "none", "reason": "A goblin in the mill!",
            "enemies": [{"monster": "Goblin Minion", "count": count, "squares": ["H4", "H5"][:count]}],
            "party_start": ["B4"]}


def solo_dry_run(seed: int = SOLO_SEED) -> None:
    from isekai_dm.bot.fights import FightError, start_fight
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=SoloClient())

    def show(replies: list[Reply]) -> None:
        for r in replies:
            text = worded(r).replace(f"<#{THREAD}>", f"#{TALE}")
            for player, name in WHO.items():
                text = text.replace(f"<@{player}>", f"@{name}")
            for i, line in enumerate(text.split("\n") if text else []):
                print(f"   {f'[#{TALE}] ' if r.channel == THREAD and i == 0 else ''}{line}")
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral:
                print("   (only the player sees this)")
            if r.thread:
                print(f"   🧵 A thread named {r.thread} opens under #adventures.")
                show(core.thread_created(SERVER, r.thread, THREAD))

    def cmd(player: str, command: str, label: str, /, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, **args))

    def fight(count: int) -> None:
        try:
            start_fight(core.srd, core.store, SERVER, TALE, _ambush(count), core.rng, clock.now, players={"u1"})
            print("   A fight is allowed: Kaito and their Senpai against one goblin.")
        except FightError as e:
            print(f"   The engine tells the DM: {e}")

    for player, name in WHO.items():
        core.command(SERVER, player, "pregen", name=name)
    print("=== One player ===")
    cmd("u1", "tutorial", "tutorial")
    clock.now += 5
    show(core.tick([SERVER]))
    print("(Scripted for the demo: the DM asks for two goblins, then for one.)")
    fight(2)
    fight(1)
    core.store.delete_fight(SERVER, TALE)
    cmd("u1", "session_end", "session end")
    print()
    print("=== Another day ===")
    clock.now += 86400
    cmd("u1", "tutorial", "tutorial")
    core.command(SERVER, "u1", "session_end")
    cmd("u1", "party_invite", "party invite @Mira", invitee="u2")
    cmd("u2", "party_join", f"party join {TALE}", name=TALE)
    cmd("u1", "session_start", "session start")
