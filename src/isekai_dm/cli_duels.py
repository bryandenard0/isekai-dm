"""The duels dry run: a friendly four-way duel, two fights to the death, and a bracket where friends meet."""
from __future__ import annotations

import random

from isekai_dm.ai.client import DMRequest, DMResult, text_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, HELPER, SERVER, WARM, DemoClock, _next_to
from isekai_dm.srd import load_srd

DUEL_SEEDS = (2, 11, 6, 2)               # one for each scene
WHO = {"u1": "Kaito", "u2": "Mira", "u3": "Rin", "u4": "Sora", "a1": "The admin"}
BLADES = {"Kaito": "Kunai", "Mira": "Katana"}
CANTRIPS = {"Rin": "Fire Bolt", "Sora": "Sacred Flame"}
LANTERNS = "thread-lanterns"
TALES = ("Sand turns under their boots.", "Neither of them blinks first.", "Somebody in the crowd stops chewing.",
         "Steel, breath, steel again.", "It is very quiet, for a fight.")


class DuelsClient:
    """The demo's scripted AI: a narration for every round, and the DM's word after a tournament match."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = ["Banners snap over Saltmere. A crier waves you to the lists.",
                   "The sand is raked flat for the last match. The crier reads two names from the same party, and grins.",
                   "They shake hands on the sand, and the crowd likes that better than the fight."]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return text_result(self.dm.pop(0), WARM)


def duels_dry_run(seeds: tuple[int, ...] = DUEL_SEEDS) -> None:
    from isekai_dm.bot.fights import can_plan, fight_of
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.bot.tournament import (
        load_tournament,
        make_divisions,
        match_over,
        next_match,
        open_tournament,
        save_tournament,
    )
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(), client=DuelsClient())
    srd, store = core.srd, core.store
    threads = {LANTERNS: "#Lanterns thread"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            where = (f"[only {WHO[r.dm]} sees this, by direct message] " if r.dm else "[#admins] " if r.admin
                     else f"[{threads[r.channel]}] " if r.channel in threads else "[edited] " if r.edit else "")
            for i, line in enumerate(r.text.split("\n") if r.text else []):
                print(f"   {where if i == 0 else ''}{line}")
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")
            if r.thread and r.duel:
                thread = f"thread-{r.duel}"
                threads[thread] = f"{r.duel} thread"
                print(f"   (a thread opens: {r.thread})")
                show(core.duel_thread_created(SERVER, r.duel, thread))

    def cmd(player: str, command: str, label: str, /, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, **args))

    def press(player: str, label: str, custom_id: str, **kw) -> None:
        print(f"{WHO[player]} presses [{label}]")
        show(core.button(SERVER, player, custom_id, **kw))

    def duel_press(player: str, label: str, what: str) -> None:
        [duel] = store.duels(SERVER)
        press(player, label, f"isekai:duel:{SERVER}:{duel['id']}:{what}")

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def turn(player: str) -> None:
        fight = fight_of(store, SERVER, player, clock.now)
        if fight is None or not can_plan(fight, WHO[player]):
            return
        enc, me = fight.enc, fight.enc.combatants[WHO[player]]
        foe = min((c for c in enc.combatants.values() if c.side != me.side and c.conscious),
                  key=lambda c: (enc.board.distance_between(me.id, c.id), c.name))
        if me.name in CANTRIPS:
            spell = CANTRIPS[me.name]
            cmd(player, "cast", f"cast {spell} target:{foe.name}", spell=spell, target=foe.name)
            return
        if enc.board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            step = spot or _nearer(fight, me, foe)
            if step is not None:
                cmd(player, "move", f"move {step}", square=step)
            if spot is None:
                cmd(player, "do", "do dodge", action="dodge")
                return
        cmd(player, "attack", f"attack {foe.name} {BLADES[me.name]}", target=foe.name, weapon=BLADES[me.name])

    def play(*players: str) -> None:
        wait()
        for _ in range(25):
            if all(fight_of(store, SERVER, p, clock.now) is None for p in players) or any(
                    d["status"] == "choice" for d in store.duels(SERVER)):
                break
            for player in players:
                turn(player)
            wait(125)
        wait()

    def scene(n: int, title: str) -> None:
        core.rng.seed(seeds[n])
        print(f"=== {title} ===")

    def to_the_death(reason: str, answer: str) -> None:
        cmd("u1", "duel_lethal", f"duel lethal player:Mira reason:{reason}", player="u2", reason=reason)
        cmd("u2", "duel_answer", f"duel answer {answer}", text=answer)
        request = store.requests(SERVER)[-1]["id"]
        press("a1", "Approve", f"isekai:approve:{SERVER}:{request}", is_admin=True)
        duel_press("u1", "Ready", "ready")
        duel_press("u2", "Ready", "ready")
        play("u1", "u2")

    scene(0, "Four friends and a sandpit")
    for player in ("u1", "u2", "u3", "u4"):
        core.command(SERVER, player, "pregen", name=WHO[player])
    before = {p: store.character_of(SERVER, p) for p in ("u1", "u2", "u3", "u4")}
    cmd("u1", "duel_challenge", "duel challenge Mira Rin Sora", player="u2", player2="u3", player3="u4")
    for player in ("u2", "u3", "u4"):
        duel_press(player, "Accept", "accept")
    play("u1", "u2", "u3", "u4")
    for player, was in before.items():
        now = store.character_of(SERVER, player)
        same = (now.current_hp, now.pack, now.copper) == (was.current_hp, was.pack, was.copper)
        print(f"({was.name}'s own character: {now.current_hp} HP, {'exactly as before the duel' if same else 'CHANGED'}.)")
    print()

    scene(1, "A fight to the death, and mercy")
    print("(Scripted for the demo: Kaito and Mira have finished the tutorial.)")
    for name in ("Kaito", "Mira"):
        change_profile(store, SERVER, name, lambda p: p.update(graduated=True))
    to_the_death("Mira sold my brother's sword", "It was my sword first.")
    winner, loser = _winner(store)
    duel_press(winner, f"Spare {WHO[loser]}", "spare")
    print(f"({WHO[loser]}'s own character: {store.character_of(SERVER, loser).current_hp} HP.)")
    print()

    scene(2, "The second time")
    print("(A week later. Scripted for the demo: both have rested.)")
    clock.now += 7 * 86_400
    for player in ("u1", "u2"):
        store.save_character(SERVER, player, before[player])
    to_the_death("I should have finished it the first time", "Then come and try.")
    winner, loser = _winner(store)
    duel_press(winner, f"Finish {WHO[loser]}", "finish")
    fallen = f"{WHO[loser]} (fallen)"
    cmd(loser, "journal", f"journal {fallen}", name=fallen)
    print()

    scene(3, "Against each other")
    print("(Scripted for the demo: Rin and Sora are level 3, and their DM opens a tournament.)")
    core.command(SERVER, "u3", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", LANTERNS)
    core.command(SERVER, "u3", "party_invite", invitee="u4")
    core.command(SERVER, "u4", "party_join", name="Lanterns")
    for player in ("u3", "u4"):
        ch = store.character_of(SERVER, player)
        for _ in range(2):
            ch, _picks = apply_level_up(srd, ch)
        store.save_character(SERVER, player, ch)
        core.command(SERVER, player, "here")
    core.command(SERVER, "u3", "session_start")
    open_tournament(store, SERVER, "Lanterns", "the Ember Cup", "the arena at Saltmere", seeds[3])
    wait()
    press("u3", "Against each other", f"isekai:tourney:{SERVER}:Lanterns:rivals")
    print("(Scripted for the demo: Sora votes the same, and both win their first three matches.)")
    cup = load_tournament(store, SERVER, "Lanterns")
    cup.fmt = "rivals"
    make_divisions(cup, [("u3", "Rin"), ("u4", "Sora")])
    while len(next_match(cup).players) == 1:
        match_over(cup, True)
    save_tournament(store, SERVER, cup)
    print("Rin in #Lanterns thread: No hard feelings?")
    show(core.message(SERVER, "u3", LANTERNS, "No hard feelings?"))
    play("u3", "u4")


def _winner(store) -> tuple[str, str]:
    """The players who won and lost the duel that waits for the winner's choice."""
    [duel] = store.duels(SERVER)
    winner = next(p for p, n in duel["players"].items() if n == duel["winner"])
    return winner, next(p for p in duel["players"] if p != winner)


def _nearer(fight, me, foe) -> str | None:
    """The square within this turn's walk that is closest to `foe`, or None if that's where they stand."""
    from isekai_dm.combat.board import Square, shortest_path
    board, best = fight.enc.board, None
    here = board.positions[me.id]
    for col in range(board.width):
        for row in range(board.height):
            sq = Square(col, row)
            if board.occupant(sq) is not None or board.terrain_at(sq) == "wall":
                continue
            found = shortest_path(board, here, sq, blocked=fight.enc._enemy_squares(me))
            if found and found[0] <= me.speed:
                there = board.positions[foe.id]
                key = (max(abs(there.col - col), abs(there.row - row)), found[0], str(sq))
                best = key if best is None or key < best else best
    return best[2] if best else None
