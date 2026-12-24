"""The new classes dry run: a Pugilist and an Iaijutsu Practitioner, from the White Void to a fight at level 5."""
from __future__ import annotations

import random

from isekai_dm.ai.client import DMRequest, DMResult, Usage, json_result, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to, worded
from isekai_dm.srd import load_srd

CLASSES_SEED = 8
FISTS = "Unarmed Strike"
WEEK = 7 * 86_400


def _spec(monster: str, squares: tuple[str, ...], reason: str) -> dict:
    return {"enemies": [{"monster": monster, "count": len(squares), "squares": list(squares)}], "size": [8, 8],
            "terrain": [], "party_start": ["A3", "A5"], "light": "bright", "surprise": "none", "reason": reason}


LANDING = _spec("Goblin Warrior", ("D3", "D5"), "Two goblins have found the ferry's rope, and are cutting it.")
MILL = _spec("Ogre", ("D3", "D5"), "Two ogres have moved into the old mill and do not mean to leave.")
TALES = ("Boots slide on wet boards; a fist lands, and a blade is out and gone again.", "Someone laughs. It is Rocco.",
         "The blade clicks home in its scabbard, and everyone hears it.")
# (player's name in the void, class, background, skills, name, look, life, ending, regret, the goddess's draft)
ROCCO = ("Rocco", "Pugilist", "Soldier", ("Perception", "Acrobatics"),
         ("Rocco", "Broad, a twice-broken nose, wrapped knuckles.", "I ran the door of a boxing gym.",
          "I pulled a kid out of the road and didn't make the kerb myself.", "I never told my brother he won fair."),
         {"backstory": "You kept a boxing gym's door and most of its secrets. One evening you pushed a child clear of "
                       "the road, and the light changed.",
          "goal": "Open a gym where anyone may train.", "unfinished": "A word owed to your brother."})
IRIS = ("Iris", "Iaijutsu Practitioner", "Criminal", ("Acrobatics", "Insight", "Persuasion"),
        ("Iris", "Tall, grey-eyed, never in a hurry.", "I repaired clocks.",
         "I fell asleep over the workbench and did not wake.", "One clock I promised was never finished."),
        {"backstory": "You mended clocks in a narrow shop and learned to wait for the one right moment. One night the "
                      "ticking went on without you.",
         "goal": "Find the smith who forged your blade.", "unfinished": "A clock still open on the bench."})


class ClassesClient:
    """The demo's scripted AI: the goddess's two drafts, the DM's turns, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            json_result(ROCCO[-1], Usage(700, 110)), json_result(IRIS[-1], Usage(700, 110)),
            text_result("Morning at the ferry landing. The rope hums; someone is sawing at it.", COLD),
            tool_result("", ("f1", LANDING, "start_fight"), usage=WARM),
            text_result("Two goblins look up from the rope, knives out.", WARM),
            text_result("The rope holds. The ferryman offers you the crossing for free, for life.", WARM),
            text_result("A month on, the landing has a new rope and a sign with your names on it.", WARM),
            tool_result("", ("m1", {"reason": "The river road is safe."}, "milestone"), usage=WARM),
            text_result("You have each found your own way to fight. People here have begun to copy it.", WARM),
            text_result("The old mill stands black against the snow. Something large is snoring in it.", WARM),
            tool_result("", ("m2", {"reason": "The valley's last raiders are gone."}, "milestone"), usage=WARM),
            text_result("The snoring stops.", WARM),
            tool_result("", ("f2", MILL, "start_fight"), usage=WARM),
            text_result("Two ogres duck out under the lintel, one still holding its blanket.", WARM),
            text_result("The mill is yours. By spring it could be a gym, or a clock tower, or both.", WARM)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def classes_dry_run(seed: int = CLASSES_SEED) -> None:
    from isekai_dm.bot.fights import load_fight
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, senpai=(), rng=random.Random(seed), client=ClassesClient())
    who = {"u1": "Rocco", "u2": "Iris"}
    void: dict = {"replies": [], "player": "u1"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel == THREAD else "   ")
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

    # --- the White Void ------------------------------------------------------------------------------------------
    def in_void(replies: list[Reply], *, quiet: bool = True) -> None:
        if any(r.buttons for r in replies):
            void["replies"] = replies
        if not quiet:
            show([r for r in replies if r.buttons])

    def press(label: str, *, quiet: bool = True) -> None:
        button = next(b for r in void["replies"] for b in r.buttons if b.label == label)
        print(f"{who[void['player']]}'s player presses [{label}]")
        in_void(core.button(SERVER, void["player"], button.custom_id), quiet=quiet)

    def create(player: str, script: tuple, *, first: bool) -> None:
        name, cls, background, skills, answers, _draft = script
        void["player"], thread = player, f"void-{player}"
        print(f"{name}'s player: /reincarnate")
        core.command(SERVER, player, "reincarnate", display=name)
        in_void(core.void_thread_created(SERVER, player, thread), quiet=not first)
        press(cls)
        press(background)
        press("Human")
        press("Non-binary")
        press("Use this")
        for skill in skills:
            press(skill)
        press("Done", quiet=False)                                          # the kit
        press("Take it")
        for text in answers:
            in_void(core.message(SERVER, player, thread, text))
        clock.now += 5
        in_void(core.tick([SERVER]))
        press("Keep it")
        press(next(b.label for r in void["replies"] for b in r.buttons))    # the Gift, last
        who[player] = core.store.character_of(SERVER, player).name
        print(f"   {who[player]} wakes in Aetheris.")
        cmd(player, "status", "status")

    # --- fights --------------------------------------------------------------------------------------------------
    def turn(player: str, *before: str, after: tuple[str, ...] = (), grab: bool = False,
             weapon: str | None = None) -> None:
        """Close in on an enemy and attack it (or grab it first), with abilities before or after. The two take different
        enemies while there are two, and save the extras for an enemy who will still be standing."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        if fight is None or not fight.enc.combatants[who[player]].conscious:
            return
        me, board = fight.enc.combatants[who[player]], fight.enc.board
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        foe = sorted(foes, key=lambda c: c.name)[0 if player == "u1" else -1]
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if not spot:
                cmd(player, "do", "do dodge", action="dodge")
                return
            cmd(player, "move", f"move {spot}", square=spot)
        for name in before:
            cmd(player, "ability", f"ability {name}", name=name)
        if grab:
            cmd(player, "do", f"do grapple {foe.name}", action="grapple", target=foe.name)
        cmd(player, "attack", f"attack {foe.name}" + (f" weapon:{weapon}" if weapon else ""), target=foe.name,
            weapon=weapon)
        for name in after:
            if name == "Sheathe" or foe.hp > 2 * me.character.level + 5:
                cmd(player, "ability", f"ability {name}", name=name)

    def moxie() -> int:
        from isekai_dm.rules.features import uses_left
        fight = load_fight(core.store, SERVER, "Lanterns")
        return uses_left(core.srd, fight.enc.combatants[who["u1"]].character).get("moxie", 0) if fight else 0

    def held() -> bool:
        """Whether Rocco has hold of someone who is still standing, or has only one enemy left."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        return len(foes) < 2 or any("grappled" in c.conditions for c in foes)

    def fighting() -> bool:
        return load_fight(core.store, SERVER, "Lanterns") is not None

    def session() -> None:
        core.command(SERVER, "u2", "here")
        cmd("u1", "session_start", "session start")
        wait(1)

    def level_quietly() -> None:
        """One level without the ceremony, so the demo shows only the levels that matter."""
        for player in who:
            ch, _picks = apply_level_up(core.srd, core.store.character_of(SERVER, player))
            core.store.save_character(SERVER, player, ch)

    print("=== Two new classes in the White Void ===")
    create("u1", ROCCO, first=True)
    print()
    create("u2", IRIS, first=False)
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    print()
    print("=== Level 1: the ferry landing ===")
    session()
    say("u1", "Hey! Leave the rope alone!")
    wait()
    turn("u1", after=("Bonus Punch",))
    turn("u2")
    wait(20)
    cmd("u2", "ability", "ability Sheathe", name="Sheathe")
    cmd("u2", "status", "status")
    for _ in range(10):
        if not fighting():
            break
        turn("u1", after=("Bonus Punch",))
        turn("u2")
        wait(20)
    core.command(SERVER, "u1", "session_end")
    print()
    print("=== Level 3: a subclass each ===")
    print("(Scripted for the demo: a month of small jobs brings both to level 2.)")
    level_quietly()
    clock.now += WEEK
    session()
    say("u2", "The river road is clear. We checked twice.")
    wait()
    cmd("u2", "pick", "character pick choice:subclass", choice="subclass")
    cmd("u2", "pick", "character pick choice:subclass value:School of Patience", choice="subclass",
        value="School of Patience")
    core.command(SERVER, "u1", "session_end")
    print()
    print("=== Level 5: the old mill ===")
    print("(Scripted for the demo: both finish the tutorial, and a season brings them to level 4.)")
    level_quietly()
    for name in who.values():
        change_profile(core.store, SERVER, name, lambda p: p.update(graduated=True))
    clock.now += WEEK
    session()
    say("u1", "That was the last of the raiders. What's in the mill?")
    wait()
    cmd("u1", "ability", "ability")
    say("u2", "I knock. Politely.")
    wait()
    turn("u1", "Dig Deep", grab=True, weapon=FISTS)
    cmd("u2", "ability", "ability Concentrated Blow", name="Concentrated Blow")
    wait(20)
    for _ in range(12):
        if not fighting():
            break
        left = moxie()
        if not held():
            turn("u1", grab=True, weapon=FISTS)
            turn("u2", after=("Sheathe",))
            wait(20)
            continue
        extra = ("Haymaker", "One-Two Punch") if left > 1 else ("One-Two Punch",) if left else ("Bonus Punch",)
        turn("u1", after=extra, weapon=FISTS)
        turn("u2", after=("Sheathe",))
        wait(20)
    print()
    cmd("u1", "status", "status")
