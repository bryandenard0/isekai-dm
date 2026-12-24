"""Calling a raid together, and what the world remembers of it (Plan 18). Its raiders wait on the board, some for
weeks, so one of them calls: whoever answers within 15 minutes goes, if there are 5. The call is kept with the raid's
group, so a restart settles it all the same."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.bible import NAME_MAX, TEXT_WORDS, record_fact
from isekai_dm.bot.parties import leave_group, member_names, quest_group, raid_seat
from isekai_dm.bot.quests import RAID, SEATS, group_of, rejoin, why_not_free

CALL_SECONDS, CALL_AGAIN = 900.0, 3600.0           # how long a call lasts; from one call to the next
FEWEST = SEATS[RAID][0]


def why_not_here(store, server: str, player: str, quest_id: str) -> str | None:
    """What keeps this raider from setting out now, or None. Waiting for another quest doesn't."""
    on = quest_group(store, server, player)
    if on is not None and on["quest"] != quest_id and store.load_quest(server, on["quest"])["status"] != "open":
        return f"{member_names(store, server, {'members': [player]})[0]} is on a quest, {on['title']}"
    return why_not_free(store, server, player)


def _named(store, server: str, players: list[str]) -> str:
    names = member_names(store, server, {"members": players})
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else "".join(names)


def call_raid(store, server: str, player: str, now: float, closed: str = "") -> dict:
    """One of the raiders calls the others. `closed` is why no quest may start now, or "". Returns the group. Raises
    BotError."""
    with store.locked():
        group = raid_seat(store, server, player)
        if group is None:
            raise BotError("Only someone who has joined the raid can call it. Press Join first.")
        if closed:
            raise BotError(f"No quest can start right now: {closed}.")
        if group.get("call"):
            raise BotError("The raid is already being called. Press I'm here.")
        if len(group["members"]) < FEWEST:
            raise BotError(f"A raid needs {FEWEST} players, and {len(group['members'])} have joined.")
        wait = group.get("called", float("-inf")) + CALL_AGAIN - now
        if wait > 0:
            raise BotError(f"The raid was called a short while ago. Try again in {-int(-wait // 60)} minutes.")
        why = why_not_here(store, server, player, group["quest"])
        if why:
            raise BotError(f"You can't call it yet: {why}.")
        group.update(call={"at": now, "by": player, "here": [player], "message": None}, called=now, call_over=None)
        store.save_party(server, group)
        return group


def answer_call(store, server: str, player: str, quest_id: str, now: float) -> tuple[dict, bool]:
    """A raider is here. Returns (the group, whether everyone is). Raises BotError."""
    with store.locked():
        group = group_of(store, server, quest_id)
        if group is None or player not in group["members"]:
            raise BotError("You haven't joined this raid.")
        if not group.get("call"):
            raise BotError("That call is over.")
        why = why_not_here(store, server, player, quest_id)
        if why:
            raise BotError(f"You can't come yet: {why}. Press I'm here again once that's over.")
        if player not in group["call"]["here"]:
            group["call"]["here"].append(player)
            store.save_party(server, group)
        return group, everyone_here(group)


def everyone_here(group: dict) -> bool:
    """Nobody is left to wait for."""
    return bool(group.get("call")) and set(group["members"]) <= set(group["call"]["here"])


def call_ran_out(group: dict, now: float) -> bool:
    return bool(group.get("call")) and now >= group["call"]["at"] + CALL_SECONDS


def settle_call(store, server: str, quest_id: str, now: float) -> list[str] | None:
    """End the call: who goes, or None if it's called off and everyone keeps their seat. [] if there's no call to end,
    so presses that cross settle it once. Those who go are let go from any other quest they wait for; the others lose
    their seats, unless the thread can't be made (raid_abandoned)."""
    with store.locked():
        quest, group = store.load_quest(server, quest_id), group_of(store, server, quest_id)
        if quest is None or quest["status"] != "open" or group is None or not group.get("call"):
            return []
        call = group["call"]
        going = [p for p in group["members"] if p in call["here"] and not why_not_here(store, server, p, quest_id)]
        left = [p for p in group["members"] if p not in going]
        if len(going) < FEWEST:
            _over(group, f"📣 The call for **{quest['title']}** is called off: {len(going)} of the {FEWEST} it needs "
                         "were here. Everyone keeps their seat.")
            store.save_party(server, group)
            return None
        gave_up = {}
        for p in going:
            other = quest_group(store, server, p)
            if other is not None:
                gave_up[p] = other["quest"]
                if not leave_group(store, server, other, p)["members"]:
                    store.delete_party(server, other["name"])
        without = f", without {_named(store, server, left)}" if left else ""
        _over(group, f"⚔️ {_named(store, server, going)} set out for **{quest['title']}**{without}.")
        group.update(members=going, stayed=left, gave_up=gave_up, rejoined=[])
        if group["leader"] not in going:
            group["leader"] = going[0]
        store.save_party(server, group)
        store.save_quest(server, {**quest, "status": "starting", "since": now})
        return going


def _over(group: dict, text: str) -> None:
    group["call_over"] = {"message": (group.get("call") or group.get("call_over") or {}).get("message"), "text": text}
    group["call"] = None


def raid_abandoned(store, server: str, quest_id: str) -> None:
    """The raid's thread couldn't be made, and it's back on the board: everyone has their seat again, also in the
    adventure they were waiting for if there's still room, and it can be called again at once."""
    with store.locked():
        group = group_of(store, server, quest_id)
        if group is None:
            return
        back = [p for p in group.pop("stayed", []) if store.character_of(server, p) and p not in group["members"]]
        group["members"] += back
        gave_up = group.pop("gave_up", {})
        group["rejoined"] = sorted({q for p, q in gave_up.items() if rejoin(store, server, p, q)})
        group.pop("called", None)
        _over(group, f"📣 The raid couldn't start: I couldn't open a thread for **{group['title']}**. Everyone has "
                     "their seat back.")
        store.save_party(server, group)


def call_posted(store, server: str, quest_id: str, message_id: str) -> None:
    """The call's post is up: remember it, to edit it as people answer."""
    with store.locked():
        group = group_of(store, server, quest_id)
        if group is not None and (call := group.get("call") or group.get("call_over")):
            call["message"] = message_id
            store.save_party(server, group)


def call_text(store, server: str, group: dict) -> str:
    call = group["call"]
    pings = " ".join(f"<@{p}>" for p in group["members"] if p != call["by"])
    here = [p for p in group["members"] if p in call["here"]]
    return (f"📣 {_named(store, server, [call['by']])} calls the raid **{group['title']}** together. {pings}\n"
            f"Press **I'm here** if you can play now. It sets out once everyone has, or <t:{int(call['at'] + CALL_SECONDS)}:R> with "
            f"whoever is here, if that's at least {FEWEST}. Whoever isn't loses their seat.\n"
            f"Here: {_named(store, server, here) or 'nobody yet'} ({len(here)} of {len(group['members'])})")


# --- what the world remembers ----------------------------------------------------------------------------------
_COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight")


def event_text(quest: dict, names: list[str], what: str | None, outcome: str) -> str:
    """The raid in the world's history: who, whom and where, then how it ended if the DM said, in at most 60 words."""
    rest = len(names) - 2
    if rest > 0:
        who = f"{names[0]}, {names[1]} and {_COUNT[rest]} other{'s' if rest > 1 else ''}"
    else:
        who = " and ".join(names) or "A raid"
    boss, place = quest["boss_name"], quest["place"]
    text = (f"{who} brought down {boss} at {place}." if outcome == "success" else
            f"{boss} threw back a raid on {place} by {who}.")
    return " ".join([*text.split(), *str(what or "").split()][:TEXT_WORDS])


def raid_event(store, server: str, quest: dict, names: list[str], what: str | None, outcome: str, now: float) -> None:
    """Write it as an event named after the raid, or "<title> (raid 12)" if that name is taken. Written again, after a
    crash, it replaces its own entry."""
    source, title = f"raid:{quest['id']}", quest["title"]
    mark = f" (raid {quest['id']})"
    text = event_text(quest, names, what, outcome)
    for name in (title, f"{title[:NAME_MAX - len(mark)].rstrip()}{mark}"):
        mine = store.load_entry(server, name)
        if mine is not None and mine["source"] == source:
            store.delete_entry(server, name)
        if record_fact(store, server, "event", name, text, source, now):
            return
