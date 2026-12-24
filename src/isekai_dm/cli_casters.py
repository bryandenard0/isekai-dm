"""The casters dry run: a cult that holds and commands, a Priest with nothing left to lose, and a Dryad's vines."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.ai.client import DMRequest, DMResult, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to, worded
from isekai_dm.srd import load_srd

CASTERS_SEED = 126
WHO = {"u1": "Mira", "u2": "Sora", "u3": "Rin"}
SPELLS = {"Sora": ("bless", "cure-wounds", "guiding-bolt", "healing-word", "spiritual-weapon"),
          "Rin": ("counterspell", "magic-missile", "shield", "sleep", "thunderwave", "scorching-ray")}


def _spec(reason: str, starts: list[str], **foes: str) -> dict:
    return {"enemies": [{"monster": m.replace("_", " "), "count": 1, "squares": [sq]} for m, sq in foes.items()],
            "size": [10, 8], "terrain": [], "party_start": starts, "light": "bright", "surprise": "none", "reason": reason}


CELLAR = _spec("Two robed figures look up from a very secret meeting.", ["B4", "B5"], Cultist_Fanatic="F4",
               Cultist="F6")
CHAPEL = _spec("The Priest of the cellar chapel shuts the door behind him.", ["B4", "B5"], Priest="F4")
STAIRS = _spec("The last of the cult is waiting at the top of the stairs.", ["B4", "B5", "A3"], Cultist_Fanatic="G4",
               Cultist="H6")
GROVE = _spec("The grove has had enough of visitors.", ["B4", "B5", "A3"], Dryad="H4", Awakened_Tree="G6")
TALES = ("One word from under the hood, and Mira stops mid-swing, eyes wide open.",
         "Light falls on the cultist, the word breaks, and Mira's arm finishes what it started.",
         "The hood slips. Whoever is under it has stopped smiling.",
         "The cultist goes down among the candles, still trying to say something.",
         "Steel rings on the altar rail. The Priest hasn't raised his voice yet.",
         "Bleeding, he says the last prayer he has, and pale shapes begin to wheel around him.",
         "The shapes go out like lamps. So does he.",
         "A spell comes apart in the air like wet paper. Rin turns a page.",
         "The hood falls, and nobody is under orders any more.", "The stairs are clear.",
         "The ground takes hold of Sora and Rin, root by root. Something large leans over Mira.",
         "The Dryad flinches, and the vines forget what they were holding.",
         "The face goes out of the bark. The tree it was hiding behind has not finished.",
         "The last trunk comes down, slowly, the way trees do.")


class CastersClient:
    """The demo's scripted AI: the DM's turns, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            text_result("The trapdoor under the inn was locked from the inside.", COLD),
            tool_result("", ("c1", CELLAR, "start_fight"), usage=WARM),
            text_result("\"You're early,\" says one of them, and then sees your weapons.", WARM),
            text_result("The candles gutter. Behind the altar there is another door.", WARM),
            tool_result("", ("c2", CHAPEL, "start_fight"), usage=WARM),
            text_result("He doesn't shout. He just starts to pray.", WARM),
            text_result("The chapel is quiet, and the way out leads up into trees.", WARM),
            text_result("Rin is waiting at the foot of the stairs, with a book.", WARM),
            tool_result("", ("c3", STAIRS, "start_fight"), usage=WARM),
            text_result("A hood turns. A hand comes up.", WARM),
            text_result("Past the last step there are trees, and no birds at all.", WARM),
            tool_result("", ("c4", GROVE, "start_fight"), usage=WARM),
            text_result("The trees lean in. One of them has a face.", WARM),
            text_result("The grove breathes out. It bears you no grudge, it seems.", WARM)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def _hero(srd, name: str):
    """A ready-made character at level 5, with the suggested picks and the spells this scene needs."""
    from isekai_dm.bot.levelups import suggested_choices
    from isekai_dm.bot.pregens import build_pregen
    from isekai_dm.rules.levelup import level_up
    ch = build_pregen(srd, name.lower())
    while ch.level < 5:
        ch = level_up(srd, ch, **suggested_choices(srd, ch).kwargs)
    return replace(ch, gift_id=None, prepared_spells=SPELLS.get(name, ch.prepared_spells))


def casters_dry_run(seed: int = CASTERS_SEED) -> None:
    from isekai_dm.bot.fights import load_fight
    from isekai_dm.bot.profiles import change_profile
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=CastersClient())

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

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{WHO[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def fighting():
        return load_fight(core.store, SERVER, "Lanterns")

    def turn(player: str, first: bool) -> None:
        fight = fighting()
        if fight is None or player not in fight.fighters:
            return
        me, board = fight.enc.combatants[WHO[player]], fight.enc.board
        if not me.in_fight:                    # anyone only held posts a plan, in case someone frees them first
            return
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        if "vines" in me.effects:
            cmd(player, "do", "do escape", action="escape")
            return
        foe = min(foes, key=lambda c: (c.id not in fight.enc.concentration, board.distance_between(me.id, c.id), c.name))
        if player == "u2":
            if first:
                cmd(player, "cast", "cast Bless", spell="Bless")
            else:
                cmd(player, "cast", f"cast Sacred Flame target:{foe.name}", spell="Sacred Flame", target=foe.name)
        elif player == "u3":
            cmd(player, "cast", f"cast Fire Bolt target:{foe.name}", spell="Fire Bolt", target=foe.name)
        else:
            if board.distance_between(me.id, foe.id) > 5:
                spot = _next_to(fight, me, foe)
                if spot is None:
                    cmd(player, "do", "do dodge", action="dodge")
                    return
                cmd(player, "move", f"move {spot}", square=spot)
            cmd(player, "attack", f"attack {foe.name}", target=foe.name)

    def play(says: str) -> None:
        say("u1", says)
        wait()
        for n in range(14):
            if fighting() is None:
                break
            for player in WHO:
                turn(player, n == 0)
            wait(150)                          # nobody waits for someone who is held, but a plan may be missing
        wait()
        print()

    def join(player: str) -> None:
        core.store.save_character(SERVER, player, _hero(core.srd, WHO[player]))
        change_profile(core.store, SERVER, WHO[player], lambda p: p.update(graduated=True))
        if player != "u1":
            core.command(SERVER, "u1", "party_invite", invitee=player)
            core.command(SERVER, player, "party_join", name="Lanterns")
            core.command(SERVER, player, "here")

    print("=== Two against the cellar ===")
    print("(Scripted for the demo: Mira, Sora and Rin are level 5 and have finished the tutorial.)")
    core.store.save_character(SERVER, "u1", _hero(core.srd, "Mira"))
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    join("u1")
    join("u2")
    cmd("u1", "session_start", "session start")
    wait(1)
    play("I kick the door in.")
    print("=== The Priest's last word ===")
    play("Behind the altar. There's another door.")
    print("=== The top of the stairs ===")
    print("(The next session. Rin is here too, with Counterspell ready.)")
    core.command(SERVER, "u1", "session_end")
    wait()
    clock.now += 7 * 86_400
    join("u3")
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    play("Up the stairs, before anyone hears us.")
    print("=== The grove ===")
    play("We walk into the trees. Politely.")
