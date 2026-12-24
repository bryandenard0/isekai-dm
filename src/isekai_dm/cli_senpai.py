"""The Senpai dry run: two parties each get their own, one holds back in a fight until someone falls, and a late joiner
has a tournament and a goodbye."""
from __future__ import annotations

import random

from isekai_dm.ai.client import DMRequest, DMResult, text_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, HELPER, SERVER, WARM, DemoClock, _next_to
from isekai_dm.srd import load_srd

SENPAI_SEEDS = (3, 6, 5)                 # one for each scene
WHO = {"u1": "Kaito", "u2": "Mira", "u3": "Goro", "u4": "Rin", "u5": "Sora"}
WEAPONS = {"Kaito": "Kunai", "Mira": "Katana"}
THREADS = {"thread-lanterns": "#Lanterns thread", "thread-foxes": "#Foxes thread"}
AMBUSH = {"size": [10, 8], "terrain": [], "light": "bright", "surprise": "none",
          "reason": "Goblins on the road to Saltmere!",
          "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["G4"]},
                      {"monster": "Goblin Minion", "count": 1, "squares": ["G5"]}],
          "party_start": ["F4", "F5"]}
TALES = ("Dust, and a goblin's grin.", "Someone shouts a name.", "The road goes very quiet.")


class SenpaiClient:
    """The demo's scripted AI: a line for each round, and one for each of the DM's turns."""

    def __init__(self) -> None:
        self.rounds = 0

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return text_result("The road to Saltmere hums with crickets.", WARM)


def senpai_dry_run(seeds: tuple[int, ...] = SENPAI_SEEDS) -> None:
    from isekai_dm.bot.fights import fight_of, save_fight, start_fight
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.bot.tournament import load_tournament, match_over, open_tournament, save_tournament
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(), client=SenpaiClient())
    srd, store = core.srd, core.store

    def show(replies: list[Reply]) -> None:
        for r in replies:
            where = f"[{THREADS[r.channel]}] " if r.channel in THREADS else ""
            for i, line in enumerate(r.text.split("\n") if r.text else []):
                print(f"   {where if i == 0 else ''}{line}")
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, /, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, **args))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def scene(n: int, title: str) -> None:
        core.rng.seed(seeds[n])
        print(f"=== {title} ===")

    def found(leader: str, name: str, *others: str) -> None:
        core.command(SERVER, leader, "party_create", name=name)
        core.thread_created(SERVER, name, f"thread-{name.lower()}")
        for player in others:
            core.command(SERVER, leader, "party_invite", invitee=player)
            core.command(SERVER, player, "party_join", name=name)
            core.command(SERVER, player, "here")

    def to_level_3(*players: str) -> None:
        for player in players:
            ch = store.character_of(SERVER, player)
            while ch.level < 3:
                ch, _picks = apply_level_up(srd, ch)
            store.save_character(SERVER, player, ch)

    def turn(player: str) -> None:
        fight = fight_of(store, SERVER, player, clock.now)
        me = fight.enc.combatants[WHO[player]] if fight else None
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious] if fight else []
        if me is None or not me.conscious or not foes:
            return
        board = fight.enc.board
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.name))
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if spot is None:
                cmd(player, "do", "do dodge", action="dodge")
                return
            cmd(player, "move", f"move {spot}", square=spot)
        weapon = WEAPONS[me.name]
        cmd(player, "attack", f"attack {foe.name} {weapon}", target=foe.name, weapon=weapon)

    scene(0, "Two parties, two Senpai")
    for player, name in WHO.items():
        core.command(SERVER, player, "pregen", name=name)
    found("u1", "Lanterns", "u2")
    found("u4", "Foxes", "u5")
    cmd("u1", "session_start", "session start")
    cmd("u4", "session_start", "session start")
    cmd("u2", "senpai", "senpai")
    cmd("u1", "senpai", "senpai swap:True", swap=True)
    wait()
    core.command(SERVER, "u4", "session_end")
    print()

    scene(1, "Holding back")
    print("(Scripted for the demo: the DM starts a fight, and Mira is already hurt.)")
    fight = start_fight(srd, store, SERVER, "Lanterns", AMBUSH, core.rng, clock.now, players={"u1", "u2"})
    fight.enc.combatants["Mira"].hp = 1
    save_fight(store, SERVER, fight)
    show(core._round_prompt(SERVER, "Lanterns", "thread-lanterns"))
    for _ in range(15):
        if store.load_fight(SERVER, "Lanterns") is None:
            break
        for player in ("u1", "u2"):
            turn(player)
        wait(125)
    wait()
    print()

    scene(2, "The late joiner")
    print("(Months later. Scripted for the demo: Kaito and Mira won the Ember Cup and graduated. Goro has joined since, "
          "and reached level 3.)")
    to_level_3("u1", "u2")
    open_tournament(store, SERVER, "Lanterns", "the Ember Cup", "the arena at Saltmere", seeds[2])
    cup = load_tournament(store, SERVER, "Lanterns")
    cup.fmt, cup.done = "team", True
    save_tournament(store, SERVER, cup)
    for name in ("Kaito", "Mira"):
        change_profile(store, SERVER, name, lambda p: p.update(graduated=True))
    core.command(SERVER, "u1", "party_invite", invitee="u3")
    core.command(SERVER, "u3", "party_join", name="Lanterns")
    core.command(SERVER, "u3", "here")
    to_level_3("u3")
    print("(The DM opens a second tournament. Only Goro enters: Kaito, Mira and the Senpai watch from the stands.)")
    open_tournament(store, SERVER, "Lanterns", "the Frost Cup", "the frozen lake", seeds[2])
    print("Goro in #Lanterns thread: Wish me luck!")
    show(core.message(SERVER, "u3", "thread-lanterns", "Wish me luck!"))
    wait(30)
    print("(Scripted for the demo: Goro wins the first three matches, and this is the final.)")
    cup = load_tournament(store, SERVER, "Lanterns")
    for _ in range(3):
        match_over(cup, True)
    save_tournament(store, SERVER, cup)
    fight = fight_of(store, SERVER, "u3", clock.now)
    for c in fight.enc.combatants.values():
        if c.side == "enemy":
            c.hp = 0
    show(core._fight_over(SERVER, fight, "party"))
    wait()
