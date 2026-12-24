"""The quest board (Plan 17): short adventures for graduates, alone or with up to three others.

A quest is a JSON record with a status: open (on the board), starting (its thread is being made), on, or ended. Its
players are a party record of their own, named by quest_name(), so sessions, fights and the DM work as they do for a
party (bot/parties.py says who is who). `secret` is for the DM alone."""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import replace

from isekai_dm.ai.quest_ai import BOSS_WORDS, QuestTextError, clean_boss, clean_quest
from isekai_dm.bot import BotError
from isekai_dm.bot.admin import month_totals
from isekai_dm.bot.parties import leave_group, member_names, party_of, quest_group, raid_seat, title_of
from isekai_dm.bot.profiles import load_profile
from isekai_dm.bot.rests import rest_between_sessions
from isekai_dm.bot.sessions import close_session
from isekai_dm.bot.store import QUEST_MARK
from isekai_dm.rules import gear
from isekai_dm.rules.items import Item, coins, item_name
from isekai_dm.rules.quests import can_die, quest_reward
from isekai_dm.rules.treasure import share
from isekai_dm.srd import Srd

RAID = "raid"
BOARD = {"solo": ("easy", "normal", "hard", "deadly"), "adventure": ("easy", "normal", "normal", "hard"),
         RAID: ("hard",)}
SEATS = {"solo": (1, 1), "adventure": (2, 4), RAID: (5, 8)}       # the fewest and the most players
RESTOCK, RETRY = 86400.0, 3600.0                    # seconds until the board may be filled again; after a failed call
EXPIRES, FORGOTTEN = 14 * 86400.0, 90 * 86400.0     # an open quest nobody takes; an ended one's record
RAID_REST, RAID_EXPIRES = 7 * 86400.0, 30 * 86400.0  # after one raid ends, before the next; one nobody joins
BOSS_KINDS = tuple(BOSS_WORDS)                       # raids take these in turn
QUEST_STOP = 0.8                                    # of the month's AI limit: past it no quest starts and none is written
LEAST_POSTS = {"success": 25, "failure": 6}         # the players' messages before the DM may end it so
THREAD_WAIT = 60.0                                  # seconds a quest waits for its thread
KIND_NAMES = {"solo": "A solo quest", "adventure": "An adventure", RAID: "A raid"}
TITLES_TOLD = 30                                    # how many past titles the writer is told not to repeat


def quest_name(quest_id: str) -> str:
    """The name its group, session, fight and log are stored under."""
    return f"{QUEST_MARK}{quest_id}"


def group_of(store, server: str, quest_id: str) -> dict | None:
    return store.load_party(server, quest_name(quest_id))


def stopped(store, server: str, settings, now: float) -> bool:
    """Quests have had their part of the month's AI limit; the rest is the campaign's."""
    return month_totals(store, server, now)["ai"][0] >= QUEST_STOP * 100 * settings.ai_cap_usd


# --- what players read (never the goal or the secret) ------------------------------------------------------
def headline(quest: dict) -> str:
    """"Adventure · Hard", with a skull for a Deadly one."""
    if quest["kind"] == RAID:
        return "⚔️ Raid"
    line = f"{quest['kind'].title()} · {quest['difficulty'].title()}"
    return f"☠ {line}" if quest["difficulty"] == "deadly" else line


def danger(quest: dict) -> str:
    if quest["kind"] == RAID:
        return "You can die here only if the whole raid falls (a house rule)."
    return "You can die here." if can_die(quest) else "You can't die here."


def seats_text(store, server: str, quest: dict) -> str:
    fewest, most = SEATS[quest["kind"]]
    if most == 1:
        return "1 player"
    n = len((group_of(store, server, quest["id"]) or {"members": []})["members"])
    return f"{n} of {most} here · {fewest} can start"


def post_text(store, server: str, quest: dict) -> str:
    """A quest's post in the guild's channel."""
    head = f"📜 **{quest['title']}**\n{headline(quest)}"
    if quest["status"] == "ended":
        said = {"success": "Done.", "failure": "It ended badly.", "expired": "Nobody took it.",
                "removed": "Taken down."}.get(quest["outcome"], "Left unfinished.")
        return f"{head}\n{said}"
    if quest["status"] != "open":
        group = group_of(store, server, quest["id"]) or {"members": []}
        return f"{head}\nTaken by {', '.join(member_names(store, server, group)) or 'nobody now'}."
    waiting = member_names(store, server, group_of(store, server, quest["id"]) or {"members": []})
    here = f"\nHere: {', '.join(waiting)}" if waiting else ""
    foe = f"👑 {quest['boss_name']}, {BOSS_WORDS[quest['boss']]}. " if quest["kind"] == RAID else ""
    return (f"{head} · {seats_text(store, server, quest)}\n{quest['giver']}, {quest['place']}: {quest['hook']}\n"
            f"{foe}{danger(quest)}{here}")


# --- the board -------------------------------------------------------------------------------------------
def on_board(store, server: str) -> list[dict]:
    return [q for q in store.quests(server) if q["status"] == "open"]


def wanted(store, server: str, now: float) -> list[tuple[str, str]]:
    """The board's empty places, as (kind, difficulty). Quests an admin added take none, but there's one raid at a time,
    whoever wrote it."""
    full = Counter((kind, d) for kind, ds in BOARD.items() if kind != RAID for d in ds)
    full.subtract((q["kind"], q["difficulty"]) for q in on_board(store, server)
                  if q["by"] == "board" and q["kind"] != RAID)
    resting = any(q["status"] != "ended" or now - q["at"] < RAID_REST
                  for q in store.quests(server) if q["kind"] == RAID)
    return [place for place, n in full.items() for _ in range(n)] + ([] if resting else [(RAID, *BOARD[RAID])])


def next_boss(store, server: str) -> str:
    """The kind of boss after the last raid's."""
    last = store.load_board(server).get("boss")
    return BOSS_KINDS[(BOSS_KINDS.index(last) + 1) % len(BOSS_KINDS)] if last in BOSS_KINDS else BOSS_KINDS[0]


def titles(store, server: str) -> list[str]:
    return [q["title"] for q in store.quests(server)][-TITLES_TOLD:]


def expire(store, server: str, now: float) -> list[dict]:
    """End the open quests nobody has taken in 14 days (a raid, in 30), and forget long-ended ones. Returns those just
    ended."""
    gone = []
    with store.locked():
        for q in store.quests(server):
            if q["status"] == "ended" and now - q["at"] > FORGOTTEN:
                store.delete_quest(server, q["id"])
            elif q["status"] == "open" and now - q["at"] > (RAID_EXPIRES if q["kind"] == RAID else EXPIRES) \
                    and group_of(store, server, q["id"]) is None:
                q.update(status="ended", outcome="expired", at=now)
                store.save_quest(server, q)
                gone.append(q)
    return gone


def needs_restock(store, server: str, now: float) -> bool:
    return now >= store.load_board(server)["next"] and bool(wanted(store, server, now))


def claim_restock(store, server: str, now: float) -> list[tuple[str, str]]:
    """The places to fill, or [] when it isn't time. Only one caller gets them."""
    with store.locked():
        if not needs_restock(store, server, now):
            return []
        store.update_board(server, lambda b: b.update(next=now + RESTOCK))
        return wanted(store, server, now)


def restock_failed(store, server: str, now: float) -> None:
    store.update_board(server, lambda b: b.update(next=now + RETRY))


def add_quest(store, server: str, quest: dict, by: str, now: float) -> dict:
    """Put a quest on the board, whoever wrote it. Raises BotError."""
    kind, difficulty = quest.get("kind"), quest.get("difficulty")
    if kind not in BOARD:
        raise BotError("A quest is solo, an adventure or a raid.")
    if difficulty not in BOARD[kind]:
        raise BotError(f"{KIND_NAMES[kind]} is {', '.join(dict.fromkeys(BOARD[kind]))}.")
    try:
        text = clean_quest(quest)
        if kind == RAID:
            text |= clean_boss(quest, quest.get("boss") or "")
    except QuestTextError as e:
        raise BotError(str(e)) from e
    with store.locked():
        if any(q["title"].casefold() == text["title"].casefold() for q in store.quests(server) if q["status"] != "ended"):
            raise BotError(f"There's already a quest called {text['title']}.")
        if kind == RAID:
            if any(q["kind"] == RAID and q["status"] != "ended" for q in store.quests(server)):
                raise BotError("There's one raid at a time, and one is already up.")
            store.update_board(server, lambda b: b.update(boss=text["boss"]))
        made = {"id": store.next_quest_id(server), **text, "kind": kind, "difficulty": difficulty, "status": "open",
                "by": by, "at": now, "message": None, "fights": 0, "outcome": None, "owed": {}}
        store.save_quest(server, made)
        return made


def restock(store, server: str, written: list[dict], now: float) -> list[dict]:
    """Put the writer's quests on the board."""
    out = []
    for quest in written:
        try:
            out.append(add_quest(store, server, quest, "board", now))
        except BotError:                            # a title an admin used while the writer wrote
            continue
    return out


# --- joining and starting ----------------------------------------------------------------------------------
def named(store, server: str, title: str) -> dict:
    """The quest on the board with this title. Raises BotError."""
    want = " ".join(title.split()).casefold()
    found = next((q for q in on_board(store, server) if q["title"].casefold() == want), None)
    if found is None:
        raise BotError(f"There's no quest called {title.strip()[:60]} on the board. See /quest board.")
    return found


def why_not_free(store, server: str, player: str) -> str | None:
    """What keeps this player from starting a quest now, or None. One adventure at a time: a level gained in one could be
    lost when a fight in the other ends."""
    from isekai_dm.bot.fights import fighting, to_the_death
    who = member_names(store, server, {"members": [player]})[0]
    party = party_of(store, server, player)
    if party and store.load_session(server, party["name"]) is not None:
        return f"{title_of(party)}, {who}'s party, is in a session"
    if to_the_death(store, server, player):
        return f"{who} is in a fight to the death"
    if fighting(store, server, player):
        return f"{who} is still in a fight"
    return None


def _may_start(store, server: str, players: list[str], closed: str) -> None:
    if closed:
        raise BotError(f"No quest can start right now: {closed}.")
    whys = [why for p in players if (why := why_not_free(store, server, p))]
    if whys:
        raise BotError(f"The quest can't start yet: {'; '.join(whys)}.")


def may_join(store, server: str, player: str, quest_id: str) -> dict:
    """The open quest this player could join. Raises BotError with the reason they can't."""
    quest = store.load_quest(server, quest_id)
    if quest is None or quest["status"] != "open":
        raise BotError("That quest has left the board. See what's open with /quest board.")
    ch = store.character_of(server, player)
    if ch is None:
        raise BotError("You need a character first: /reincarnate, or /character pregen for a ready-made one.")
    if not load_profile(store, server, ch.name).get("graduated"):
        raise BotError(f"Quests are for graduates. {ch.name} graduates at the tournament, once the party reaches level 3 "
                       "in the campaign.")
    if quest["kind"] == RAID:                        # a seat in one waits beside other quests
        group = group_of(store, server, quest_id) or {"members": []}
        if player in group["members"]:
            raise BotError("You're already in this raid. /quest leave gives up your seat.")
        if group.get("call"):
            raise BotError("The raid is being called together right now. Look again in a few minutes.")
        if len(group["members"]) >= SEATS[RAID][1]:
            raise BotError(f"The raid is full: {SEATS[RAID][1]} have joined. Look again later, in case someone leaves.")
        return quest
    mine = quest_group(store, server, player)
    if mine is not None:
        here = "You're already waiting for this one" if mine["quest"] == quest_id else f"You already have a quest, {mine['title']}"
        raise BotError(f"{here}. One at a time: /quest leave gives it up.")
    return quest


def _starting(store, server: str, quest: dict, now: float) -> None:
    store.save_quest(server, {**quest, "status": "starting", "since": now})


def _new_group(quest: dict, leader: str) -> dict:
    return {"name": quest_name(quest["id"]), "quest": quest["id"], "title": quest["title"], "leader": leader,
            "members": [], "invites": [], "thread": None}


def join_quest(store, server: str, player: str, quest_id: str, now: float, closed: str = "") -> tuple[dict, bool]:
    """(the group, whether that filled it: its thread is wanted now). `closed` is why no quest may start now, or "".
    Raises BotError."""
    with store.locked():
        quest = may_join(store, server, player, quest_id)
        group = group_of(store, server, quest_id) or _new_group(quest, player)
        players = [*group["members"], player]
        full = quest["kind"] != RAID and len(players) >= SEATS[quest["kind"]][1]     # a raid is called together
        if full:
            _may_start(store, server, players, closed)
        group["members"] = players
        store.save_party(server, group)
        if full:
            _starting(store, server, quest, now)
        return group, full


def rejoin(store, server: str, player: str, quest_id: str) -> bool:
    """Their seat in a waiting adventure again, given up for a raid that couldn't start. False if it's gone. It never
    starts the adventure, not even by filling it: anyone in it can press Start."""
    with store.locked():
        quest, group = store.load_quest(server, quest_id), group_of(store, server, quest_id)
        if quest is None or quest["status"] != "open" or store.character_of(server, player) is None \
                or quest_group(store, server, player) is not None:
            return False
        group = group or _new_group(quest, player)
        if len(group["members"]) >= SEATS[quest["kind"]][1]:
            return False
        group["members"].append(player)
        store.save_party(server, group)
        return True


def start_group(store, server: str, player: str, now: float, closed: str = "") -> dict:
    """Someone who has joined an adventure starts it before it's full. Raises BotError."""
    with store.locked():
        group = quest_group(store, server, player)
        quest = store.load_quest(server, group["quest"]) if group else None
        if quest is None:
            raise BotError("You're not waiting for a quest. Join one first: /quest board.")
        if quest["status"] != "open":
            raise BotError(f"{quest['title']} has already started.")
        fewest = SEATS[quest["kind"]][0]
        if len(group["members"]) < fewest:
            raise BotError(f"An adventure needs {fewest} players. Wait for one more, or take a solo quest.")
        _may_start(store, server, group["members"], closed)
        _starting(store, server, quest, now)
        return group


def begin_quest(store, server: str, quest_id: str, thread: str, now: float, rng=None) -> list[str] | None:
    """The thread is there: the quest is on, with a session of its own and everyone rested. The thread's first lines, or
    None if it isn't waiting to start, or can't any more (it's back on the board)."""
    with store.locked():
        quest, group = store.load_quest(server, quest_id), group_of(store, server, quest_id)
        if quest is None or group is None or quest["status"] != "starting":
            return None
        if not group["members"] or any(why_not_free(store, server, p) for p in group["members"]):
            quest_abandoned(store, server, quest_id)
            return None
        group["thread"] = thread
        store.save_party(server, group)
        store.save_session(server, group["name"], {"started": now, "last": now, "players": list(group["members"]),
                                                   "messages": 0, "names": {p: store.character_of(server, p).name
                                                                            for p in group["members"]}})
        raiders = {p: store.character_of(server, p).name for p in group["members"]} if quest["kind"] == RAID else {}
        store.save_quest(server, {**quest, "status": "on", "began": now, **({"raiders": raiders} if raiders else {})})
        names = ", ".join(member_names(store, server, group))
        store.append_log(server, group["name"], now, "session", "bot", f"The quest {quest['title']} begins with {names}.")
        rested = rest_between_sessions(store, server, group["name"], rng)
    calls = " ".join(f"<@{p}>" for p in group["members"])
    return [(f"{calls}\n📜 **{quest['title']}** · {headline(quest)}\n{quest['hook']}\n"
             f"{danger(quest)} Write what you do here; the DM opens the scene. /quest leave gives it up."), *rested]


def quest_abandoned(store, server: str, quest_id: str) -> None:
    """Its thread couldn't be made: back on the board. An adventure's group stays together and can start again."""
    with store.locked():
        quest = store.load_quest(server, quest_id)
        if quest is None or quest["status"] != "starting":
            return
        store.save_quest(server, {**quest, "status": "open"})
        if quest["kind"] == "solo" or not (group_of(store, server, quest_id) or {"members": []})["members"]:
            store.delete_party(server, quest_name(quest_id))
        if quest["kind"] == RAID:
            from isekai_dm.bot.raids import raid_abandoned
            raid_abandoned(store, server, quest_id)


def lapse_starting(store, server: str, now: float) -> list[dict]:
    """Quests whose thread never came (a restart): back on the board. Returns them."""
    late = [q for q in store.quests(server) if q["status"] == "starting" and now - q["since"] > THREAD_WAIT]
    for q in late:
        quest_abandoned(store, server, q["id"])
    return late


def leave_raid(store, server: str, player: str) -> dict:
    """Give up a seat in the raid that hasn't started. Returns the raid. Raises BotError."""
    with store.locked():
        group = raid_seat(store, server, player)
        if group is None:
            raise BotError("You're not on a quest.")
        if not leave_group(store, server, group, player)["members"]:
            store.delete_party(server, group["name"])
        return store.load_quest(server, group["quest"])


def leave_quest(store, server: str, player: str, now: float) -> dict:
    """Give up the quest they wait for or are on or, without one, their seat in a raid. Returns it as it was. Raises
    BotError: not while dying."""
    from isekai_dm.bot.fights import step_out
    with store.locked():
        group = quest_group(store, server, player)
        if group is None:
            return leave_raid(store, server, player)
        quest = store.load_quest(server, group["quest"])
        if quest["status"] == "starting":
            raise BotError(f"{quest['title']} is just starting. Try again in a moment.")
        if quest["status"] == "on":
            step_out(store, server, player, group["name"], now)
            who = member_names(store, server, {"members": [player]})[0]
            store.append_log(server, group["name"], now, "note", "bot", f"{who} left the quest.")
            if quest["kind"] == RAID:
                quest["raiders"].pop(player, None)
                store.save_quest(server, quest)
        group = leave_group(store, server, group, player)
        if not group["members"] and quest["status"] == "open":
            store.delete_party(server, group["name"])
        return quest


# --- the ending --------------------------------------------------------------------------------------------
def quest_on(store, server: str, party_name: str) -> dict | None:
    """The quest that is being played under this name, or None for a campaign party."""
    if not party_name.startswith(QUEST_MARK):
        return None
    quest = store.load_quest(server, party_name.removeprefix(QUEST_MARK))
    return quest if quest and quest["status"] == "on" else None


def finish_refusal(store, server: str, party_name: str, outcome, *, last: bool = False) -> str | None:
    """Why the DM can't end the quest so now, or None. `last`: it's out of time, so it need not have run long."""
    quest = quest_on(store, server, party_name)
    if quest is None:
        return "This is the campaign, not a quest."
    if quest["outcome"]:
        return "The quest is already over. Narrate the ending."
    if outcome not in LEAST_POSTS:
        return "The outcome is success or failure."
    if store.load_fight(server, party_name) is not None:
        return "Not during a fight. Let it play out first."
    if quest["kind"] == "raid" and outcome == "success":
        return None if quest.get("boss_fight") == "won" else (
            f"{quest['boss_name']} isn't beaten yet. That takes the fight you start with start_boss_fight.")
    posts, least = (store.load_session(server, party_name) or {"messages": 0})["messages"], LEAST_POSTS[outcome]
    if posts < least and not last:
        return (f"Too soon: the players have posted {posts} messages, and a {outcome} needs at least {least}. Something "
                "stands in the way: a scene about one of the characters, a hard choice, or a new trouble.")
    return None


def out_of_time(store, server: str, quest_id: str) -> str:
    """How a quest ends whose time is up, when the DM hasn't said: that isn't the players' failure. But only a raid that
    beat its boss has won."""
    quest = store.load_quest(server, quest_id)
    return "success" if quest["kind"] != "raid" or quest.get("boss_fight") == "won" else "unfinished"


def end_quest(srd: Srd, store, server: str, quest_id: str, outcome: str, now: float, rng: random.Random,
              what: str | None = None) -> list[str]:
    """Decide how it ended, with what each player is owed, in one step; pay_quest hands it over. A raid goes into the
    world's history, with `what` the DM says of it. The thread's lines, or [] if it was already decided."""
    from isekai_dm.bot import raids
    from isekai_dm.bot.fights import full_budget
    with store.locked():
        quest, group = store.load_quest(server, quest_id), group_of(store, server, quest_id)
        if quest is None or quest["status"] != "on" or quest["outcome"]:
            return []
        players = {p: ch for p in (group or {"members": []})["members"] if (ch := store.character_of(server, p))}
        owed, lines = {}, []
        if outcome == "success" and players:
            before = list(players.values())
            after, lines = share(srd, quest_reward(srd, quest, full_budget(before), before, rng), before, rng)
            for p, ch in players.items():
                had = len(gear.items_of(srd, ch))
                owed[p] = {"name": ch.name, "copper": after[ch.name].copper - ch.copper,
                           "items": [i.to_dict() for i in gear.items_of(srd, after[ch.name])[had:]]}
        if quest["kind"] == RAID and outcome != "unfinished":
            raids.raid_event(store, server, quest, list(quest.get("raiders", {}).values()), what, outcome, now)
        store.save_quest(server, {**quest, "outcome": outcome, "owed": owed, "decided": now})
        store.append_log(server, quest_name(quest_id), now, "note", "bot", f"The quest {quest['title']} ended: {outcome}.")
    return [f"💰 **Reward for {quest['title']}** (house rule)", *lines] if lines else []


def pay_quest(srd: Srd, store, server: str, quest_id: str, given: list[Item] | None = None) -> list[str]:
    """Hand over what is still owed, and say who got what. Each share is struck off first, so a crash can't pay twice.
    The things are added to `given`."""
    said = []
    for player in list((store.load_quest(server, quest_id) or {"owed": {}})["owed"]):
        with store.locked():
            quest = store.load_quest(server, quest_id)
            due = quest["owed"].pop(player, None)
            store.save_quest(server, quest)
            ch = store.character_of(server, player)
            if due is None or ch is None or ch.name != due["name"]:
                continue
            items = [Item.from_dict(d) for d in due["items"]]

            def hand(now, items=items, copper=due["copper"]):
                now = replace(now, copper=now.copper + copper)
                for i in items:
                    now = gear.add(srd, now, i)
                return now
            store.update_character(server, player, hand)
        if given is not None:
            given += items
        got = [*([coins(due["copper"])] if due["copper"] else []), *(item_name(srd, i) for i in items)]
        if got:
            said.append(f"{ch.name}: {', '.join(got)}")
    return said


def close_quest(store, server: str, quest_id: str, now: float) -> dict | None:
    """After its last words: everyone is free, and the wrap-up is due. The group's record stays until that has been
    written, for its thread. Returns the ended quest."""
    with store.locked():
        quest, name = store.load_quest(server, quest_id), quest_name(quest_id)
        if quest is None or quest["status"] != "on":
            return None
        quest = {**quest, "status": "ended", "outcome": quest["outcome"] or "unfinished", "at": now}
        store.save_quest(server, quest)
        store.delete_fight(server, name)
        group, session = group_of(store, server, quest_id), store.load_session(server, name)
        if group is not None and session is not None:
            close_session(store, server, group, session, now)
        return quest


def ending_text(quest: dict) -> str:
    end = {"success": "✅ Done", "failure": "💔 It ended badly"}.get(quest["outcome"], "🌙 Left unfinished")
    return f"{end}: **{quest['title']}**. Everyone is free for the next adventure."


def forget_groups(store, server: str) -> None:
    """Drop the groups of quests that have ended, once their wrap-up is written."""
    waiting = {job["party"] for job in store.wrapups(server)}
    for party in store.parties(server):
        if "quest" in party and party["name"] not in waiting:
            quest = store.load_quest(server, party["quest"])
            if quest is None or quest["status"] == "ended":
                store.delete_party(server, party["name"])
                store.delete_session(server, party["name"])


def remove_quest(store, server: str, title: str, now: float) -> dict:
    """An admin takes an open quest down. Anyone waiting for it is let go."""
    with store.locked():
        quest = next((q for q in store.quests(server) if q["status"] != "ended"
                      and q["title"].casefold() == " ".join(title.split()).casefold()), None)
        if quest is None:
            raise BotError(f"There's no quest called {title.strip()[:60]} on the board.")
        if quest["status"] != "open":
            raise BotError(f"{quest['title']} is being played. It can't be taken down.")
        quest = {**quest, "status": "ended", "outcome": "removed", "at": now}
        store.save_quest(server, quest)
        store.delete_party(server, quest_name(quest["id"]))
        return quest
