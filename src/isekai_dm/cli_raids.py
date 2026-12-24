"""The raids dry run: a raid goes up, six join from two parties and beyond, a call that five answer, guards, a boss who
acts between turns, a raider who falls and is healed, the reward and the world's memory of it, then a raid that is lost.
Scripted: no key, and no cost."""
from __future__ import annotations

import random
import re

from isekai_dm.ai.client import DMRequest, DMResult, json_result, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, HELPER, SERVER, WARM, DemoClock, _next_to
from isekai_dm.srd import load_srd

SEED = 2
WHO = {"u1": "Kaito", "u2": "Mira", "u3": "Sora", "u4": "Rin", "u5": "Goro", "u6": "Mei"}
PARTIES = {"Lanterns": ("u1", "u2", "u3"), "Foxes": ("u4", "u5", "u6")}
WEAPONS = {"Kaito": "Katana", "Mira": "Katana", "Goro": "Nodachi", "Mei": "Kunai"}
SPELLS = {"Sora": "Sacred Flame", "Rin": "Fire Bolt"}
FIRST = {"title": "The Quarry King", "giver": "Old Wen, a lamplighter", "place": "Saltmere",
         "hook": "Something as big as a house has taken the quarry, and the stonecutters with it.",
         "goal": "Bring down Old Grist and free the stonecutters.", "secret": "Wen's brother let him in.",
         "boss": "giant", "boss_name": "Old Grist"}
SECOND = {"title": "The Drowned Choir", "giver": "Tess, a net mender", "place": "Saltmere",
          "hook": "On still nights the chapel under the bay sings, and boats row toward it.",
          "goal": "Silence the Choirmaster.", "secret": "Tess's mother sings in it.",
          "boss": "undead", "boss_name": "The Choirmaster"}
STARTS = [f"{c}{r}" for r in (2, 3) for c in "CDEFGH"]
LOUD = ("👑", "falls", "regains", "Healing Word", "The fight is over", "💀", "✝", "💰")      # what a short round shows


class RaidClient:
    """The demo's scripted AI: a line for each turn, a round's telling, and the chronicler."""

    def __init__(self) -> None:
        self.script: list[DMResult] = []
        self.lines = iter(("The way down is dark, and wide enough for a cart.",
                           "The goblins scatter. Below the gate, something turns over in its sleep.",
                           "Old Grist lies still. Somewhere behind the last gate, people are calling.",
                           "The bay is flat tonight. Under it, someone is singing."))

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if request.output_schema:
            return json_result({"summary": "The raid went down into the quarry and came back up without its king.",
                                "journals": [], "facts": [], "spotlight": ["Kaito"], "leads": []}, HELPER)
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            return text_result("Stone dust, shouting, and something very large turning round.", HELPER,
                               model="claude-sonnet-5-5")
        return self.script.pop(0) if self.script else text_result(next(self.lines, "Nobody speaks."), WARM)


def raids_dry_run(seed: int = SEED) -> None:
    from isekai_dm.bot.fights import load_fight, save_fight, start_boss_fight, start_fight
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.bot.rests import breather
    from isekai_dm.combat.hp import apply_damage
    clock, client = DemoClock(), RaidClient()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client,
                   senpai=())
    srd, store = core.srd, core.store
    threads: dict[str, str] = {}

    def line_of(text: str) -> str:
        for pid, name in WHO.items():
            text = text.replace(f"<@{pid}>", f"@{name}")

        def left(m) -> str:
            seconds = int(m[1]) - int(clock.now)
            return f"in {seconds // 60} minutes" if seconds >= 60 else f"in {seconds} seconds"
        return re.sub(r"<t:(\d+):R>", left, text)

    def buttons(r: Reply) -> str:
        return "".join(f" [{b.label}]" for b in r.buttons)

    def show(replies: list[Reply], *, short: bool = False, pressed: bool = True) -> None:
        for r in replies:
            if r.dm:
                continue
            if r.board or r.call:
                print(f"   [#adventurers-guild, {'edited' if r.message_id else 'new post'}] "
                      + line_of(r.text).replace("\n", "\n      ") + buttons(r))
                if not r.message_id and r.board:
                    core.quest_posted(SERVER, r.board, f"post-{r.board}")
                elif not r.message_id:
                    core.call_posted(SERVER, r.call, f"call-{r.call}")
                continue
            where = f"[{threads[r.channel]}] " if r.channel in threads else ""
            lines = [x for x in (r.text.split("\n") if r.text else []) if not short or any(w in x for w in LOUD)]
            for i, line in enumerate(lines if pressed or not r.ephemeral else ()):
                print(f"   {where if i == 0 else ''}{line_of(line)}")
            if r.buttons and not short:
                print("  " + buttons(r))
            if r.ephemeral and pressed:
                print("   (only the player sees this)")
            if r.thread and r.quest:
                threads[f"thread-{r.quest}"] = f"“{r.thread}” thread"
                show(core.quest_thread_created(SERVER, r.quest, f"thread-{r.quest}"))

    def cmd(player: str, command: str, label: str, /, admin: bool = False, **args) -> None:
        print(f"{WHO[player]}: /{label}")
        show(core.command(SERVER, player, command, is_admin=admin, **args))

    def quest_of(title: str) -> dict:
        return next(q for q in store.quests(SERVER) if q["title"] == title)

    def press(player: str, title: str, label: str, choice: str) -> None:
        print(f"{WHO[player]} presses [{label}]")
        show(core.button(SERVER, player, f"isekai:quest:{SERVER}:{quest_of(title)['id']}:{choice}"))

    def quietly(player: str, title: str, choice: str) -> None:
        for r in core.button(SERVER, player, f"isekai:quest:{SERVER}:{quest_of(title)['id']}:{choice}"):
            if r.board and not r.message_id:
                core.quest_posted(SERVER, r.board, f"post-{r.board}")
            elif r.call and not r.message_id:
                core.call_posted(SERVER, r.call, f"call-{r.call}")

    def wait(seconds: float = 5, *, short: bool = False) -> None:
        clock.now += seconds
        show(core.tick([SERVER]), short=short, pressed=False)

    def fight_in(key: str):
        return load_fight(store, SERVER, key, clock.now)

    def plan(key: str, *leave_out: str) -> None:
        """Everyone who can walks up to the nearest enemy and swings, or casts from where they stand. No two of them
        make for the same square."""
        taken: set[str] = set()
        for player in store.load_party(SERVER, key)["members"]:
            fight = fight_in(key)
            if fight is None:
                return
            me, board = fight.enc.combatants[WHO[player]], fight.enc.board
            foes = sorted((c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious),
                          key=lambda c: (board.distance_between(me.id, c.id), c.id))
            if not me.conscious or not foes or player in leave_out:
                continue
            if me.name in SPELLS:
                core.command(SERVER, player, "cast", spell=SPELLS[me.name], target=foes[0].name)
                continue
            if board.distance_between(me.id, foes[0].id) > 5 and (
                    spot := _next_to(fight, me, foes[0], taken)):
                taken.add(spot)
                core.command(SERVER, player, "move", square=spot)
            core.command(SERVER, player, "attack", target=foes[0].name, weapon=WEAPONS[me.name])

    def play_out(key: str) -> None:
        """The rest of the fight, short: what the boss does, who falls and who gets up."""
        for _ in range(20):
            if fight_in(key) is None:
                return
            plan(key)
            wait(125, short=True)

    def meet_the_boss(key: str, reason: str, followers: list[str]) -> None:
        print("(Scripted for the demo: the DM calls start_boss_fight. Code picks the monster and its numbers, and sees "
              "to a rest.)")
        for line in breather(srd, store, SERVER, key, core.rng):
            print(f"   [{threads[f'thread-{key[1:]}']}] {line}")
        start_boss_fight(srd, store, SERVER, key, {
            "reason": reason, "boss_square": "F9", "follower_squares": followers, "terrain": [], "light": "bright",
            "party_start": STARTS}, core.rng, clock.now, set(store.load_party(SERVER, key)["members"]))
        show(core._round_prompt(SERVER, key, f"thread-{key[1:]}"))

    for player, name in WHO.items():
        core.command(SERVER, player, "pregen", name=name)
        ch = store.character_of(SERVER, player)
        while ch.level < 3:
            ch, _picks = apply_level_up(srd, ch)
        store.save_character(SERVER, player, ch)
        change_profile(store, SERVER, name, lambda p: p.update(graduated=True))
    for party, (leader, *others) in PARTIES.items():
        core.command(SERVER, leader, "party_create", name=party)
        core.thread_created(SERVER, party, f"thread-{party}")
        threads[f"thread-{party}"] = f"#{party} thread"
        for player in others:
            core.command(SERVER, leader, "party_invite", invitee=player)
            core.command(SERVER, player, "party_join", name=party)
    print("(Six level 3 graduates. Kaito, Mira and Sora play in the Lanterns; Rin, Goro and Mei in the Foxes.)")
    print("(Each player's tips come by direct message, and aren't shown here.)")
    print()

    print("=== A raid goes up ===")
    cmd("u1", "admin_quest_add", "admin quest add kind:raid boss:giant …", admin=True, kind="raid", difficulty="hard",
        **FIRST)
    title = FIRST["title"]
    press("u1", title, "Join", "join")
    press("u1", title, "I'm sure", "sure:u1")
    print("(Mira, Sora, Rin and Goro join over the next few days.)")
    for player in ("u2", "u3", "u4", "u5"):
        clock.now += 40_000
        quietly(player, title, f"sure:{player}")
    press("u6", title, "I'm sure", "sure:u6")
    print()

    print("=== The call ===")
    press("u1", title, "Call everyone", "call")
    for player in ("u2", "u3", "u4"):
        quietly(player, title, "here")
    press("u5", title, "I'm here", "here")
    print("(Mei is away. 15 minutes pass.)")
    wait(900)
    wait()
    key = f"❖{quest_of(title)['id']}"
    print()

    print("=== Guards ===")
    print("(Scripted for the demo: the DM starts a fight at the gate.)")
    start_fight(srd, store, SERVER, key, {
        "reason": "Goblins at the quarry gate!", "size": [12, 12], "terrain": [], "light": "bright", "surprise": "none",
        "enemies": [{"monster": "Goblin Warrior", "count": 3, "squares": ["D8", "F8", "H8"]}],
        "party_start": STARTS}, core.rng, clock.now, players=set(store.load_party(SERVER, key)["members"]))
    show(core._round_prompt(SERVER, key, f"thread-{key[1:]}"))
    print("(Everyone plans but Goro. A minute and a half later:)")
    plan(key, "u5")
    wait(95)
    wait(30, short=True)
    play_out(key)
    wait()
    print()

    print("=== The boss ===")
    meet_the_boss(key, "Old Grist gets up, and keeps getting up.", ["D10", "E11", "G11", "H10", "I10"])
    plan(key)
    print("(A round, in full.)")
    wait(125)
    fight = fight_in(key)
    kaito = fight.enc.combatants["Kaito"]
    if kaito.conscious:
        print("(Scripted for the demo: Old Grist's club finds Kaito, who falls.)")
        apply_damage(kaito, kaito.hp, "bludgeoning")
        save_fight(store, SERVER, fight)
    plan(key, "u3")
    cmd("u3", "cast", "cast Healing Word Kaito", spell="Healing Word", target="Kaito")
    wait(125, short=True)
    play_out(key)
    wait()
    print()

    print("=== What it wins ===")
    store.update_session(SERVER, key, lambda s: s.update(messages=30, last=clock.now))
    client.script = [tool_result("", ("t", {"outcome": "success", "what": "The stonecutters walked out singing."},
                                      "finish_quest"), usage=WARM),
                     text_result("Someone starts the old cutting song. By the gate, everyone knows the words.", WARM)]
    core.message(SERVER, "u5", f"thread-{key[1:]}", "I put my shoulder to the last gate.")
    wait()
    wait()
    print()

    print("=== What the world remembers ===")
    cmd("u1", "admin_lore_show", f"admin lore show {title}", admin=True, name=title)
    print()

    print("=== A raid that is lost ===")
    print("(A week later there's another. Five join, and all five answer the call.)")
    clock.now += 8 * 86400
    core.command(SERVER, "u1", "admin_quest_add", is_admin=True, kind="raid", difficulty="hard", **SECOND)
    title = SECOND["title"]
    for player in ("u1", "u2", "u4", "u5", "u6"):
        quietly(player, title, f"sure:{player}")
    quietly("u1", title, "call")
    for player in ("u2", "u4", "u5"):
        quietly(player, title, "here")
    press("u6", title, "I'm here", "here")
    wait()
    key = f"❖{quest_of(title)['id']}"
    meet_the_boss(key, "The Choirmaster raises one hand, and the singing stops.", ["D10", "E11", "G11", "H10", "I10"])
    print("(Scripted for the demo: a bad night. By the end of the round nobody is standing.)")
    fight = fight_in(key)
    for name in fight.fighters.values():
        apply_damage(fight.enc.combatants[name], fight.enc.combatants[name].hp, "necrotic")
    save_fight(store, SERVER, fight)
    wait(125)
    client.script = [text_result("The tide carries the living back. The rest have joined the song.", WARM)]
    wait()
    wait()
    cmd("u1", "admin_lore_show", f"admin lore show {title}", admin=True, name=title)
    print()

    print("=== The month's spend, at real prices ===")
    cmd("u1", "admin_spend", "admin spend", admin=True)
    alive = [f"{ch.name} is level {ch.level}" for p in WHO if (ch := store.character_of(SERVER, p))]
    print(f"   ({', '.join(alive)}, as before: raids never give a level.)")
