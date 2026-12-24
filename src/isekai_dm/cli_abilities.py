"""The class abilities dry run: a Barbarian, a Paladin and a Monk use what makes them who they are in a Discord fight."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.ai.client import DMRequest, DMResult, json_result, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to, _step, worded
from isekai_dm.srd import load_srd

ABILITIES_SEED = 80
SPEC = {
    "enemies": [{"monster": "Hobgoblin Warrior", "count": 4, "squares": ["D3", "D4", "D5", "D6"]}], "size": [10, 8],
    "terrain": [], "party_start": ["A3", "A4", "A5"], "light": "bright", "surprise": "none",
    "reason": "Four hobgoblins bar the mill road and name a toll no one can pay."}
TALES = ("The mill road turns to shouting and steel.", "Dust, sparks, and the crack of a shield giving way.",
         "The line of hobgoblins buckles, but does not break.")


class AbilitiesClient:
    """The demo's scripted AI: the DM's turns, one message read into a plan, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            text_result("The mill road, noon. Four hobgoblins stand across it, shields locked.", COLD),
            tool_result("", ("f1", SPEC, "start_fight"), usage=WARM),
            text_result("\"Toll,\" says the tallest. Then the shields come up.", WARM),
            text_result("The road is quiet again. The miller peers out, and starts to clap.", WARM)]
        self.plans = [json_result({"steps": [_step("ability", ability="Rage"), _step("move", square="C4"),
                                             _step("ability", ability="Reckless Attack"),
                                             _step("attack", target="Hobgoblin Warrior 2")]}, HELPER)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ACTION_SCHEMA, ROUND_RULES
        if request.output_schema == ACTION_SCHEMA:
            return self.plans.pop(0)
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def _party(srd) -> dict:
    """Goro, Aria and Lin at level 3; Aria holds a Gift."""
    from isekai_dm.bot.kits import build_from_choices, class_skill_options, suggested_increase
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.pregens import build_pregen
    from isekai_dm.gifts.library import find

    def make(name: str, cls: str, background: str, scores: tuple[int, ...]):
        s = dict(zip(("str", "dex", "con", "int", "wis", "cha"), scores, strict=True))
        count, options, known = class_skill_options(srd, cls, background)
        return build_from_choices(srd, name, cls=cls, background=background, species="human", scores=s,
                                  increase=suggested_increase(srd, background, s),
                                  skills=[o for o in options if o not in known][:count])
    party = {"u1": build_pregen(srd, "goro"), "u2": make("Aria", "paladin", "acolyte", (15, 10, 13, 8, 12, 14)),
             "u3": make("Lin", "monk", "sage", (10, 15, 13, 8, 14, 12))}
    for player, ch in party.items():
        for _ in range(2):
            ch, _picks = apply_level_up(srd, ch)
        party[player] = ch
    party["u2"] = replace(party["u2"], gift_id=find("Ember Veins").id)
    return party


def abilities_dry_run(seed: int = ABILITIES_SEED) -> None:
    from isekai_dm.bot.fights import load_fight
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, senpai=(), rng=random.Random(seed),
                   client=AbilitiesClient())
    who = {"u1": "Goro", "u2": "Aria", "u3": "Lin"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                lines.append("🖼️ [the board, as an image]")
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

    def fight_on(player: str, *abilities: tuple[str, str | None]) -> None:
        """Close in on the nearest enemy, attack it, then add the abilities."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        me, board = fight.enc.combatants[who[player]], fight.enc.board
        if not me.conscious:
            return
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.name))
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if spot:
                cmd(player, "move", f"move {spot}", square=spot)
        cmd(player, "attack", f"attack {foe.name}", target=foe.name)
        for name, option in abilities:
            cmd(player, "ability", f"ability {name}" + (f" option:{option}" if option else ""), name=name, option=option)

    print("=== Three classes, three lists ===")
    for player, ch in _party(core.srd).items():
        core.store.save_character(SERVER, player, ch)
        cmd(player, "ability", "ability")
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    for player in ("u2", "u3"):
        core.command(SERVER, "u1", "party_invite", invitee=player)
        core.command(SERVER, player, "party_join", name="Lanterns")
        core.command(SERVER, player, "here")
    print()
    print("=== The mill road ===")
    cmd("u1", "session_start", "session start")
    wait(1)
    say("u1", "We're not paying. Step aside.")
    wait()
    print()
    print("=== Round 1: in words, and by command ===")
    say("u1", "I fly into a rage and swing at the second one with everything I've got!")
    wait(1)
    fight_on("u2", ("Divine Smite", None))
    fight_on("u3", ("Flurry of Blows", "topple"))
    wait(1)
    print()
    print("=== The rest of the fight ===")
    for turn in range(12):
        if load_fight(core.store, SERVER, "Lanterns") is None:
            break
        fight_on("u1")
        fight_on("u2", ("Ember Veins", None) if turn % 2 == 0 else ("Divine Smite", None))
        fight_on("u3", ("Unarmed Strike", None))
        wait(1)
    wait(1)
    print()
    print("=== After the fight ===")
    cmd("u2", "ability", "ability")
