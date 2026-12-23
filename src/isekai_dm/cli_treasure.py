"""The treasure dry run: what bandits leave behind, a potion, a scroll, a shop, a diamond well spent and a prize."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.ai.client import DMRequest, DMResult, json_result, text_result, tool_result
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import COLD, DM_START, HELPER, SERVER, THREAD, WARM, DemoClock, _next_to
from isekai_dm.cli_casters import _hero, _spec
from isekai_dm.rules import gear
from isekai_dm.rules.items import GP, Item, item_name
from isekai_dm.srd import load_srd

TREASURE_SEEDS = (1, 88, 0, 43, 0)             # one for each scene
WHO = {"u1": "Mira", "u2": "Sora", "u3": "Rin"}
ROAD = _spec("The toll on this road went up, says the man with the axe.", ["B3", "B4", "A5"], Bandit_Captain="F4",
             Berserker="F6")
BRIDGE = _spec("Something large lives under the bridge, with company.", ["B3", "B4", "B5"], Ogre="F4", Bugbear_Warrior="F5",
               Goblin_Boss="G6")
TOLLHOUSE = _spec("The rest of the gang is home, and Rin has the lamp.", ["B4", "B3", "D4"], Ogre="E5", Berserker="E3")
SHOP = {"name": "The Gilded Newt", "place": "Saltmere, by the harbor steps", "size": "city"}
TALES = ("The road is suddenly very loud.", "Somebody drops a purse, and somebody else drops.",
         "Boots slide in the mud. Nobody is laughing now.", "The bridge shakes, and so do a few people on it.",
         "Light, then heat, then a moment with no sound in it at all.", "Water runs on underneath, not taking sides.",
         "Chairs go over. A lamp goes out.", "Mira does not look round. She can't afford to.")


class TreasureClient:
    """The demo's scripted AI: the DM's turns, and a narration for every round."""

    def __init__(self) -> None:
        self.rounds = 0
        self.dm = [
            text_result("The coast road runs on toward Saltmere. There is a log across it.", COLD),
            tool_result("", ("c1", ROAD, "start_fight"), usage=WARM),
            text_result("\"Toll,\" he says, and then he counts you, and smiles.", WARM),
            text_result("The purses are heavier than honest work would make them.", WARM),
            tool_result("", ("c2", {"kind": "short", "reason": "The bandits' own fire is still warm."}, "rest"),
                        usage=WARM),
            text_result("An hour by a dead man's fire. The kettle is quite good.", WARM),
            tool_result("", ("c3", BRIDGE, "start_fight"), usage=WARM),
            text_result("A hand the size of a door comes up over the rail.", WARM),
            text_result("The bridge is yours. So is the smell.", WARM),
            tool_result("", ("c4", SHOP, "open_shop"), usage=WARM),
            text_result("A bell rings. Behind the counter, a woman with ink on her cuffs looks up. \"Touch what you "
                        "like. I count everything.\"", WARM),
            tool_result("", ("c5", TOLLHOUSE, "start_fight"), usage=WARM),
            text_result("The door was not locked. That should have been a warning.", WARM),
            text_result("Rin sits up and asks what page they were on.", WARM),
            json_result({"summary": "The Lanterns beat the toll gang on the coast road, crossed the ogre's bridge and "
                                    "cleared the tollhouse, where Rin died and Sora's diamond brought them back.",
                         "journals": [{"character": "Rin", "journal": "Rin died in a tollhouse, briefly."}],
                         "facts": [{"kind": "place", "name": "The Gilded Newt",
                                    "text": "A shop by Saltmere's harbor steps. Its owner counts everything."}],
                         "spotlight": ["Rin"]}, HELPER),
            text_result("A rider in the Cup's colors is waiting at the gate.", WARM)]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(TALES[(self.rounds - 1) % len(TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


def treasure_dry_run(seeds: tuple[int, ...] = TREASURE_SEEDS) -> None:
    from isekai_dm.bot.fights import can_plan, load_fight
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.bot.tournament import Tournament, make_divisions, match_over, save_tournament
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(),
                   client=TreasureClient())
    srd, store = core.srd, core.store

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {WHO[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel == THREAD else "   ")
            lines = r.text.split("\n") if r.text else []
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
        return load_fight(store, SERVER, "Lanterns")

    def change(player: str, what) -> None:
        store.update_character(SERVER, player, what)

    def close_in(player: str, foe) -> bool:
        """Next to them, or moving there; False if they're out of reach this turn."""
        fight = fighting()
        me = fight.enc.combatants[WHO[player]]
        if fight.enc.board.distance_between(me.id, foe.id) <= 5:
            return True
        spot = _next_to(fight, me, foe)
        if spot is not None:
            cmd(player, "move", f"move {spot}", square=spot)
        return spot is not None

    def use(player: str, item: str, **args) -> None:
        cmd(player, "item_use", " ".join([f"item use {item}", *(f"{k}:{v}" for k, v in args.items())]), item=item,
            **args)

    def turn(player: str) -> None:
        fight = fighting()
        if fight is None or player not in fight.fighters or not can_plan(fight, WHO[player]):
            return
        me, enc = fight.enc.combatants[WHO[player]], fight.enc
        foes = [c for c in enc.combatants.values() if c.side == "enemy" and c.conscious]
        foe = min(foes, key=lambda c: (enc.board.distance_between(me.id, c.id), c.name))
        packed = {item_name(srd, i) for i in gear.items_of(srd, me.character)}
        rin = enc.combatants["Rin"]
        if player == "u2":
            if rin.hp == 0 and not rin.dead and "Potion of Healing" in packed and close_in(player, rin):
                use(player, "Potion of Healing", target="Rin")
            cmd(player, "cast", f"cast Sacred Flame target:{foe.name}", spell="Sacred Flame", target=foe.name)
        elif player == "u3":
            if "Spell Scroll of Fireball" in packed:
                use(player, "Spell Scroll of Fireball", square="H5")
            else:
                cmd(player, "cast", f"cast Fire Bolt target:{foe.name}", spell="Fire Bolt", target=foe.name)
        elif close_in(player, foe):
            cmd(player, "attack", f"attack {foe.name}", target=foe.name)
        else:
            cmd(player, "do", "do dodge", action="dodge")

    def play(who: str, says: str) -> None:
        say(who, says)
        wait()
        for _ in range(14):
            if fighting() is None:
                break
            for player in WHO:
                turn(player)
            wait(150)                              # nobody waits for someone who is down
        wait()
        print()

    def scene(n: int, title: str) -> None:
        core.rng.seed(seeds[n])
        print(f"=== {title} ===")

    def hurt(player: str, hp: int) -> None:
        change(player, lambda ch: replace(ch, current_hp=hp))

    scene(0, "What the bandits had")
    print("(Scripted for the demo: Mira, Sora and Rin are level 5 and have finished the tutorial.)")
    for player, name in WHO.items():
        store.save_character(SERVER, player, _hero(srd, name))
        change_profile(store, SERVER, name, lambda p: p.update(graduated=True))
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    for player in ("u2", "u3"):
        core.command(SERVER, "u1", "party_invite", invitee=player)
        core.command(SERVER, player, "party_join", name="Lanterns")
        core.command(SERVER, player, "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    play("u1", "\"We don't pay tolls.\"")
    for player, name in WHO.items():
        ch = store.character_of(SERVER, player)
        found = next((i for i in gear.items_of(srd, ch) if i.magic and i.magic.attune), None)
        if found:
            cmd(player, "inventory", "inventory")
            cmd(player, "item_attune", f"item attune {item_name(srd, found)}", item=item_name(srd, found))
            if found.magic.slot:
                cmd(player, "item_wear", f"item wear {item_name(srd, found)}", item=item_name(srd, found))
            break
    say("u2", "Can we sit down for an hour?")
    wait()
    print()

    scene(1, "The potion and the scroll")
    print("(Scripted for the demo: Sora carries a Potion of Healing, Rin a Spell Scroll of Fireball and few hit points.)")
    change("u2", lambda ch: gear.add(srd, ch, Item("", "potion-of-healing")))
    change("u3", lambda ch: gear.add(srd, ch, Item("", "spell-scroll", spell="fireball")))
    hurt("u3", 4)
    play("u1", "Over the bridge, then. Quietly.")

    scene(2, "The shop")
    print("(Scripted for the demo: Sora has 350 gp, and Rin 60.)")
    for player, gold in (("u2", 350), ("u3", 60)):
        change(player, lambda ch, gold=gold: replace(ch, copper=gold * GP))
    say("u2", "Is there anyone in Saltmere who sells diamonds?")
    wait()
    cmd("u2", "shop", "shop")
    cmd("u2", "buy", "buy Diamond", item="Diamond")
    cmd("u3", "buy", "buy Plate Armor", item="Plate Armor")
    print()

    scene(3, "One diamond")
    print("(Scripted for the demo: Rin is hurt, and Sora has no potion left.)")
    change("u2", lambda ch: gear.with_items(srd, ch, [i for i in gear.items_of(srd, ch) if "potion" not in i.key]))
    hurt("u3", 1)
    play("u3", "Their house is dark. I have the lamp, so I go first.")

    scene(4, "A champion's prize")
    print("(The next session. Scripted for the demo: the Lanterns won the Ember Cup before there were prizes.)")
    cup = Tournament("Lanterns", "the Ember Cup", "the arena at Saltmere", fmt="team", seed=seeds[4])
    make_divisions(cup, list(WHO.items()))
    while not cup.done:
        match_over(cup, True)
    save_tournament(store, SERVER, cup)
    core.command(SERVER, "u1", "session_end")
    wait()
    clock.now += 7 * 86_400
    for player in ("u2", "u3"):
        core.command(SERVER, player, "here")
    cmd("u1", "session_start", "session start")
    wait(1)
