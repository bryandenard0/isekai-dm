"""The hound dry run: a Pugilist and a dog hold a bridge, the dog falls and gets up again, and the Hand of Dread's arm
changes in the dark."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.ai.client import DMRequest, DMResult, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to, worded
from isekai_dm.srd import load_srd

HOUND_SEED = 5
WHO = {"u1": "Rocco", "u2": "Nell"}
FISTS = "Unarmed Strike"
STYLES = {"u1": "Dog and Hound", "u2": "Hand of Dread"}


def _spec(monster: str, squares: tuple[str, ...], reason: str) -> dict:
    return {"enemies": [{"monster": monster, "count": len(squares), "squares": list(squares)}], "size": [8, 8],
            "terrain": [], "party_start": ["A3", "A5"], "light": "bright", "surprise": "none", "reason": reason}


BRIDGE = _spec("Ogre", ("D3", "D5"), "Two ogres have found that a bridge can be a business.")
CELLAR = _spec("Berserker", ("D3", "D5"), "The ogres' partners were waiting under the toll house.")
STURDY = 24
TALES = ("Planks jump. Somewhere under the shouting, a dog is having the time of its life.",
         "The bridge takes it all and holds.", "Nobody here is going to pay a toll.",
         "It is very dark, and something in the dark has claws. It is on Nell's side.",
         "The last lantern swings, and the cellar runs out of people who want to fight.")


class HoundClient:
    """The demo's scripted AI: the DM's turns, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            text_result("A stone bridge, a rope across it, and two ogres holding a hat out for coins.", COLD),
            tool_result("", ("f1", BRIDGE, "start_fight"), usage=WARM),
            text_result("\"Nice dog,\" says the bigger one. \"How much?\"", WARM),
            text_result("The rope comes down. The dog lies very still on the planks.", WARM),
            tool_result("", ("f2", CELLAR, "start_fight"), usage=WARM),
            text_result("The cellar door bangs open, and two shapes come out of the dark.", WARM),
            text_result("The cellar is quiet. Nell's hand is only a hand again, and nobody mentions it.", WARM)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def _pugilist(srd, name: str, style: str):
    """A level 5 Pugilist of this style, with the suggested picks."""
    from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, class_skill_options, suggested_increase
    from isekai_dm.bot.levelups import suggested_choices
    from isekai_dm.rules.levelup import level_up
    scores = ARRANGEMENTS["Pugilist"]
    count, options, known = class_skill_options(srd, "Pugilist", "Soldier")
    ch = build_from_choices(srd, name, cls="Pugilist", background="Soldier", species="Human", scores=scores,
                            increase=suggested_increase(srd, "Soldier", scores),
                            skills=[o for o in options if o not in known][:count])
    while ch.level < 5:
        ch = level_up(srd, ch, **suggested_choices(srd, ch, {"subclass": style} if ch.level == 2 else None).kwargs)
    return replace(ch, gift_id=None)


def hound_dry_run(seed: int = HOUND_SEED) -> None:
    from isekai_dm.bot.fights import load_fight
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.rules.features import uses_left
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=HoundClient())

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {WHO[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel == THREAD else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                lines.append("🖼️ [the board, as an image]")
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, **args))

    def ability(player: str, name: str, target: str | None = None, option: str | None = None) -> None:
        label = f"ability {name}" + (f" target:{target}" if target else "") + (f" option:{option}" if option else "")
        cmd(player, "ability", label, name=name, target=target, option=option)

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{WHO[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def fighting():
        return load_fight(core.store, SERVER, "Lanterns")

    def close_in(player: str):
        """(this fighter, the foe they go for) after a planned move next to it; None when there is nothing to do."""
        fight = fighting()
        if fight is None or not fight.enc.combatants[WHO[player]].conscious:
            return None
        me, board = fight.enc.combatants[WHO[player]], fight.enc.board
        foes = sorted((c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious),
                      key=lambda c: c.name)
        foe = foes[0 if player == "u1" else -1]
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if spot is None:
                cmd(player, "do", "do dodge", action="dodge")
                return None
            cmd(player, "move", f"move {spot}", square=spot)
        return me, foe

    def rocco(first: bool) -> None:
        """An order for the hound first; after that, a bite in place of one attack, and bites in the combination."""
        found = close_in("u1")
        if found is None:
            return
        me, foe = found
        hound = fighting().enc.hound_of(me.id)
        up = hound is not None and not hound.down
        cmd("u1", "attack", f"attack {foe.name} weapon:{FISTS}", target=foe.name, weapon=FISTS)
        if foe.hp <= STURDY:                         # the extras are for someone who will still be standing
            return
        if up:
            ability("u1", "Hound's Bite", foe.name)
        if first and up:
            ability("u1", "Hound", foe.name, "bite")
        elif uses_left(core.srd, me.character)["moxie"] > 2:            # two are kept for getting the dog back
            ability("u1", "One-Two Punch", foe.name, "two-bites" if up else None)
        else:
            ability("u1", "Bonus Punch", foe.name)

    def nell(first: bool, *, dark: bool) -> None:
        found = close_in("u2")
        if found is None:
            return
        _, foe = found
        if dark and first:
            cmd("u2", "cast", f"cast Hex target:{foe.name}", spell="Hex", target=foe.name)
        cmd("u2", "attack", f"attack {foe.name} weapon:{FISTS}", target=foe.name, weapon=FISTS)
        if dark and first:
            ability("u2", "Dread Hand")
        if not (dark and first) and foe.hp > STURDY:
            ability("u2", "Bonus Punch", foe.name)

    def play(*, dark: bool) -> None:
        for turn in range(12):
            if fighting() is None:
                break
            rocco(turn == 0)
            nell(turn == 0, dark=dark)
            wait(20)
        wait()

    print("=== A brawler and a hound ===")
    print("(Scripted for the demo: Rocco and Nell are Pugilists of level 5 who have finished the tutorial.)")
    for player, name in WHO.items():
        core.store.save_character(SERVER, player, _pugilist(core.srd, name, STYLES[player]))
        change_profile(core.store, SERVER, name, lambda p: p.update(graduated=True))
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    cmd("u1", "hound", "hound")
    cmd("u1", "hound", "hound name:Rex", name="Rex")
    cmd("u1", "status", "status")
    print()
    print("=== The toll bridge ===")
    cmd("u1", "session_start", "session start")
    wait(1)
    say("u1", "The dog's not for sale. Neither is the bridge.")
    wait()
    play(dark=False)
    print()
    print("=== A minute at its side ===")
    cmd("u1", "hound", "hound")
    cmd("u1", "hound", "hound action:revive", action="revive")
    print()
    print("=== The arm in the dark ===")
    cmd("u2", "ability", "ability")
    say("u2", "I kick the cellar door.")
    wait()
    play(dark=True)
    print()
    cmd("u1", "status", "status")
