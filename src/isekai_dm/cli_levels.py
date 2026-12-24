"""The levels dry run: three graduates reach levels 4 and 5, their Gifts awaken, a pick is changed, and they rest."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.ai.client import DMRequest, DMResult, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to, pictured, worded
from isekai_dm.srd import load_srd

LEVELS_SEED = 39
WEEK = 7 * 86_400
SPEC = {
    "enemies": [{"monster": "Ogre", "count": 3, "squares": ["J3", "J4", "J5"]}], "size": [12, 8],
    "terrain": [], "party_start": ["A3", "A4", "A5"], "light": "bright", "surprise": "none",
    "reason": "Three ogres have made the salt pass theirs, and they have heard the cart bells."}
TALES = ("The pass fills with light, then with smoke.", "The ogres' line breaks around you.",
         "Stone chips fly; one of them is slower to rise.")


class LevelsClient:
    """The demo's scripted DM, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            text_result("Autumn has come to Saltmere. The guild's new chapter opens with a letter in black wax.", COLD),
            tool_result("", ("m1", {"reason": "The smugglers' ring is broken."}, "milestone"), usage=WARM),
            text_result("The last lantern on the quay goes out by itself. In the dark, something in each of you wakes "
                        "and looks around.", WARM),
            text_result("A week of clean beds. The road to the salt pass is white with frost.", WARM),
            tool_result("", ("m2", {"reason": "The black-wax letters are answered."}, "milestone"), usage=WARM),
            text_result("You burn the last letter. The flame leans toward you, as if it knew your names.", WARM),
            tool_result("", ("f1", SPEC, "start_fight"), usage=WARM),
            text_result("The first ogre sets down the cart it was eating from, and grins.", WARM),
            text_result("The pass is quiet. Behind the ogres' cave is a spring, and a wall to put your backs to.", WARM),
            tool_result("", ("r1", {"kind": "short", "reason": "A breather by the spring."}, "rest"), usage=WARM),
            text_result("Cold water, bread, an hour without anyone shouting.", WARM)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def _party(srd) -> dict:
    """Mira, Lin and Rin at level 3, each holding a Gift."""
    from isekai_dm.bot.kits import build_from_choices, class_skill_options, suggested_increase
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.pregens import build_pregen
    from isekai_dm.gifts.library import find
    scores = {"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12}
    count, options, known = class_skill_options(srd, "monk", "sage")
    lin = build_from_choices(srd, "Lin", cls="monk", background="sage", species="human", scores=scores,
                             increase=suggested_increase(srd, "sage", scores),
                             skills=[o for o in options if o not in known][:count])
    party = {"u1": build_pregen(srd, "mira"), "u2": lin, "u3": build_pregen(srd, "rin")}
    for player, ch in party.items():
        for _ in range(2):
            ch, _picks = apply_level_up(srd, ch)
        party[player] = ch
    party["u1"] = replace(party["u1"], gift_id=find("Ember Veins").id)
    return party


def levels_dry_run(seed: int = LEVELS_SEED) -> None:
    from isekai_dm.bot.fights import load_fight
    from isekai_dm.bot.profiles import change_profile
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=LevelsClient())
    who = {"u1": "Mira", "u2": "Lin", "u3": "Rin"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                lines.append(pictured(r))
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, **args) -> None:
        print(f"{who[player]}: /{label}")
        show(core.command(SERVER, player, command, **args))

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{who[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def session() -> None:
        for player in ("u2", "u3"):
            core.command(SERVER, player, "here")
        cmd("u1", "session_start", "session start")
        wait(1)

    def swing(player: str) -> None:
        """Close in on the nearest enemy and attack it; Lin adds Stunning Strike."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        if fight is None:
            return
        me, board = fight.enc.combatants[who[player]], fight.enc.board
        if not me.conscious:
            return
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.name))
        if player == "u3":
            cmd(player, "cast", f"cast Fire Bolt {foe.name}", spell="Fire Bolt", target=foe.name)
            return
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if not spot:
                cmd(player, "do", "do dodge", action="dodge")
                return
            cmd(player, "move", f"move {spot}", square=spot)
        cmd(player, "attack", f"attack {foe.name}", target=foe.name)
        if player == "u2" and me.character.resources_spent.get("focus", 0) < me.character.level:
            cmd(player, "ability", "ability Stunning Strike", name="Stunning Strike")

    print("=== Three graduates, level 3 ===")
    for player, ch in _party(core.srd).items():
        core.store.save_character(SERVER, player, ch)
        change_profile(core.store, SERVER, ch.name, lambda p: p.update(graduated=True))
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    for player in ("u2", "u3"):
        core.command(SERVER, "u1", "party_invite", invitee=player)
        core.command(SERVER, player, "party_join", name="Lanterns")
    print("(The Lanterns: Mira, a Fighter with a Gift; Lin, a Monk; Rin, a Wizard. All three finished the tutorial.)")
    print()
    print("=== A chapter ends: level 4 ===")
    session()
    say("u1", "We hand the smugglers' ledger to the harbormaster.")
    wait()
    print()
    print("=== Rin changes a pick ===")
    cmd("u3", "pick", "character pick")
    cmd("u3", "pick", "character pick choice:cantrip value:Shocking Grasp", choice="cantrip", value="Shocking Grasp")
    print("(Scripted for the demo: the smugglers' friends catch them on the way home. Everyone loses 9 hit points.)")
    for player in who:
        ch = core.store.character_of(SERVER, player)
        core.store.save_character(SERVER, player, replace(ch, current_hp=ch.current_hp - 9))
    core.command(SERVER, "u1", "session_end")
    clock.now += WEEK
    print()
    print("=== A week later: a night's rest, and level 5 ===")
    session()
    say("u2", "We answer the last of the black-wax letters.")
    wait()
    print()
    print("=== The salt pass ===")
    say("u1", "We take the cart up the pass.")
    wait()
    cmd("u3", "cast", "cast Fireball square:J4", spell="Fireball", square="J4")
    for player in ("u1", "u2"):
        cmd(player, "do", "do dodge", action="dodge")
    wait(20)
    for _ in range(12):
        if load_fight(core.store, SERVER, "Lanterns") is None:
            break
        for player in who:
            swing(player)
        wait(20)
    print()
    print("=== A breather ===")
    say("u1", "Is anyone hurt? Let's sit down for an hour.")
    wait()
