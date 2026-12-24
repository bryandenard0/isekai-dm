"""The quests dry run: the board, a safe solo with its reward and lead, a Deadly one's warning, an adventure for two, a
campaign that waits, a quest left in silence, and the campaign hearing of the lead. Scripted: no key, and no cost."""
from __future__ import annotations

import random

from isekai_dm.ai.client import DMRequest, DMResult, Usage, json_result, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, HELPER, SERVER, WARM, DemoClock, _next_to
from isekai_dm.srd import load_srd

SEED = 5
WHO = {"u1": "Kaito", "u2": "Mira", "u3": "Goro"}
WEAPONS = {"Kaito": "Kunai", "Mira": "Katana"}
BOARD_USAGE = Usage(4_000, 1_600)
# title, giver, place, hook, goal, secret: in the order the board asks for them
QUESTS = (
    ("The Lamp on Pier Nine", "Old Wen, a lamplighter", "Saltmere",
     "Every night one harbor lamp goes out, and someone leaves a coin on its post.", "Find who puts out the lamp, and why.", "Wen's daughter signals a boat that never comes."),
    ("The Bell Under the Quay", "Tess, a net mender", "Saltmere", "A bell rings below the water at low tide. The fish have gone.",
     "Silence the bell, or learn whom it calls.", "The bell keeps a drowned crew asleep."),
    ("Nine Knots", "A sailor with no name", "Saltmere", "He'll pay whoever unties the ninth knot in his rope.",
     "Untie the knot and face what it holds.", "The knot holds a storm, and his guilt."),
    ("The Last Ferry", "Marrow, a ferryman", "Saltmere", "Nobody who took last night's ferry has come home.",
     "Bring back one passenger.", "The ferryman chose to stay away himself."),
    ("Salt for the Wolves", "Hanne, a shepherd", "Saltmere", "Something walks with the wolves on the marsh road, and they obey it.",
     "Make the marsh road safe again.", "It is Hanne's own lost dog."),
    ("The Locked Orchard", "Pell, a cider maker", "Saltmere", "His orchard has locked itself, with the harvest inside.",
     "Open the orchard.", "The trees want an apology."),
    ("A Wedding in the Fog", "Two brides", "Saltmere", "The guests are here. The road to the chapel is not.",
     "Get the wedding to the chapel.", "A jealous guest hired the fog."),
    ("The Quiet Mill", "Brigid, a miller", "Saltmere", "The mill grinds at night with nobody in it, and the flour is black.",
     "Stop the mill.", "It grinds what the town regrets."),
)


def _turn(outcome: str, ending: str) -> list[DMResult]:
    return [tool_result("", ("t", {"outcome": outcome, "what": "It ended."}, "finish_quest"), usage=WARM),
            text_result(ending, WARM)]


class QuestClient:
    """The demo's scripted AI: the board, a line for each turn, a round's telling, and the chronicler."""

    def __init__(self) -> None:
        self.script: list[DMResult] = []

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        text = request.messages[0]["content"]
        if request.output_schema and "quests" in request.output_schema["properties"]:
            keys = ("title", "giver", "place", "hook", "goal", "secret")
            return json_result({"quests": [dict(zip(keys, q, strict=True)) for q in QUESTS]}, BOARD_USAGE)
        if request.output_schema:
            solo = "The Lamp on Pier Nine" in text.split("\n")[0]
            return json_result({
                "summary": ("Kaito followed the lamp's light and found a daughter waiting for a boat." if solo else
                            "Kaito and Mira cleared the marsh road and sent a lost dog home."),
                "journals": [{"character": "Kaito", "journal": "Kaito sat with Wen's daughter until the lamp was lit again."}]
                if solo else [], "facts": [], "spotlight": ["Kaito"],
                "leads": [{"character": "Kaito", "kind": "contact",
                           "text": "Wen's daughter knows every boat in Saltmere, and owes Kaito a night's watch."}]
                if solo else []}, HELPER)
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            return text_result("Mud, teeth and a bad moment on the marsh road.", HELPER, model="claude-sonnet-5-5")
        return self.script.pop(0) if self.script else text_result("The harbor holds its breath.", WARM)


def quests_dry_run(seed: int = SEED) -> None:
    from isekai_dm.bot.fights import fight_of, start_fight
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    clock, client = DemoClock(), QuestClient()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client, senpai=())
    srd, store = core.srd, core.store
    threads = {"thread-lanterns": "#Lanterns thread"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            if r.board:
                print(f"   [#adventurers-guild, {'edited' if r.message_id else 'new post'}] {r.text.split(chr(10))[0]} · "
                      f"{r.text.split(chr(10))[1]}" + "".join(f" [{b.label}]" for b in r.buttons))
                if not r.message_id:
                    core.quest_posted(SERVER, r.board, f"post-{r.board}")
                continue
            where = f"[{threads[r.channel]}] " if r.channel in threads else ""
            for i, line in enumerate(r.text.split("\n") if r.text else []):
                for pid, name in WHO.items():
                    line = line.replace(f"<@{pid}>", f"@{name}")
                print(f"   {where if i == 0 else ''}{line}")
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral:
                print("   (only the player sees this)")
            if r.thread and r.quest:
                threads[f"thread-{r.quest}"] = f"“{r.thread}” thread"
                show(core.quest_thread_created(SERVER, r.quest, f"thread-{r.quest}"))

    def cmd(player: str, command: str, label: str, /, admin: bool = False, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, is_admin=admin, **args))

    def press(player: str, title: str, label: str, choice: str) -> None:
        quest = next(q for q in store.quests(SERVER) if q["title"] == title)
        print(f"{WHO[player]} presses [{label}] on {title}")
        show(core.button(SERVER, player, f"isekai:quest:{SERVER}:{quest['id']}:{choice}"))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def say(player: str, title: str, text: str, *script: DMResult) -> None:
        quest = next(q for q in store.quests(SERVER) if q["title"] == title)
        client.script = list(script)
        print(f"{WHO[player]} in “{title}”: {text}")
        core.message(SERVER, player, f"thread-{quest['id']}", text)
        wait()

    def an_hour_passes(title: str) -> None:
        quest = next(q for q in store.quests(SERVER) if q["title"] == title)
        clock.now += 3600
        store.update_session(SERVER, f"❖{quest['id']}", lambda s: s.update(messages=30, last=clock.now))
        print("(An hour and 30 messages later.)")

    for player, name in WHO.items():
        core.command(SERVER, player, "pregen", name=name)
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", "thread-lanterns")
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    for player in ("u1", "u2"):
        ch = store.character_of(SERVER, player)
        while ch.level < 3:
            ch, _picks = apply_level_up(srd, ch)
        store.save_character(SERVER, player, ch)
        change_profile(store, SERVER, WHO[player], lambda p: p.update(graduated=True))
    print("(Kaito and Mira are level 3 graduates and play in the Lanterns. Goro is new.)")
    print()

    print("=== The board ===")
    cmd("u1", "quest_board", "quest board")
    wait()
    press("u3", "The Lamp on Pier Nine", "Join", "join")
    print()

    print("=== A solo quest ===")
    press("u1", "The Lamp on Pier Nine", "Join", "join")
    wait()
    say("u1", "The Lamp on Pier Nine", "I sit by the post and wait for whoever leaves the coins.",
        text_result("Near midnight a girl sets down a coin, sees you, and doesn't run. \"You came the long way too,\" she says.",
                    WARM))
    say("u1", "The Lamp on Pier Nine", "I tell her about the brother I never called.")
    an_hour_passes("The Lamp on Pier Nine")
    say("u1", "The Lamp on Pier Nine", "Then I light the lamp with her.",
        *_turn("success", "The lamp catches. Out past the bar, very small, another light answers."))
    wait()
    cmd("u1", "story", "character story")
    print()

    print("=== Deadly ===")
    press("u2", "The Last Ferry", "Join", "join")
    print("Mira presses [Not today]")
    show(core.button(SERVER, "u2", f"isekai:quest:{SERVER}:4:no:u2"))
    print()

    print("=== An adventure for two ===")
    press("u1", "Salt for the Wolves", "Join", "join")
    press("u2", "Salt for the Wolves", "Join", "join")
    press("u2", "Salt for the Wolves", "Start", "start")
    wait()
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    print("(Scripted for the demo: the DM starts a fight.)")
    start_fight(srd, store, SERVER, "❖5", {
        "size": [10, 8], "terrain": [], "light": "bright", "surprise": "none", "reason": "A wolf on the marsh road!",
        "enemies": [{"monster": "Wolf", "count": 1, "squares": ["G4"]}], "party_start": ["F4", "F5"]},
        core.rng, clock.now, players={"u1", "u2"})
    show(core._round_prompt(SERVER, "❖5", "thread-5"))
    for _ in range(12):
        fight = fight_of(store, SERVER, "u1", clock.now) or fight_of(store, SERVER, "u2", clock.now)
        if fight is None:
            break
        for player in ("u1", "u2"):
            me = fight.enc.combatants[WHO[player]]
            foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
            if not me.conscious or not foes:
                continue
            if fight.enc.board.distance_between(me.id, foes[0].id) > 5:
                spot = _next_to(fight, me, foes[0])
                if spot:
                    cmd(player, "move", f"move {spot}", square=spot)
            cmd(player, "attack", f"attack {foes[0].name} {WEAPONS[me.name]}", target=foes[0].name, weapon=WEAPONS[me.name])
        wait(125)
    wait()
    an_hour_passes("Salt for the Wolves")
    say("u2", "Salt for the Wolves", "I kneel and hold out my hand to the dog.",
        *_turn("success", "It remembers its name. The wolves look at each other and go."))
    wait()
    print()

    print("=== Left in silence ===")
    press("u2", "The Bell Under the Quay", "Join", "join")
    wait()
    print("(Mira is called away. 30 minutes pass.)")
    wait(30 * 60)
    wait()
    print()

    print("=== The campaign hears ===")
    for e in store.read_log(SERVER, "Lanterns"):
        if e.kind == "note" and "quest" in e.text:
            print(f"   (the Lanterns' DM reads:) {e.text}")
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    print()

    print("=== The month's spend, at real prices ===")
    cmd("u1", "admin_spend", "admin spend", admin=True)
    levels = ", ".join(f"{WHO[p]} is level {store.character_of(SERVER, p).level}" for p in ("u1", "u2"))
    print(f"   ({levels}, as before: quests never give a level.)")
