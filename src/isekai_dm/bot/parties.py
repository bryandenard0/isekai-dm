"""Parties of 1 to 8 players. The creator leads and invites; a leaver leaves the roster and the quorum.

A party is a JSON record: name, leader, members (player ids in join order), invites, and its thread id. A quest's
group (Plan 17) is stored the same way, under a name no party can have, with the quest's id and title."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.store import DUEL_MARK, QUEST_MARK

PARTY_CAP = 8
NAME_MAX = 40


def party_of(store, server: str, player: str) -> dict | None:
    """The player's campaign party."""
    return next((p for p in store.parties(server) if player in p["members"] and "quest" not in p), None)


def _quest_groups(store, server: str, player: str) -> list[tuple[dict, bool]]:
    """(group, whether it's a raid that hasn't started) for each quest of theirs that hasn't ended."""
    out = []
    for p in store.parties(server):
        if "quest" in p and player in p["members"]:
            quest = store.load_quest(server, p["quest"])
            if quest is not None and quest["status"] != "ended":
                out.append((p, quest["kind"] == "raid" and quest["status"] == "open"))
    return out


def quest_group(store, server: str, player: str) -> dict | None:
    """The group of the quest they wait for or are on, until the quest has ended. A raid counts once it starts: a seat
    in one keeps nobody from other quests."""
    return next((g for g, seat in _quest_groups(store, server, player) if not seat), None)


def raid_seat(store, server: str, player: str) -> dict | None:
    """The group of the raid they wait for."""
    return next((g for g, seat in _quest_groups(store, server, player) if seat), None)


def on_quest(store, server: str, player: str) -> dict | None:
    """The group of the quest they are on: it has started."""
    group = quest_group(store, server, player)
    return group if group and store.load_quest(server, group["quest"])["status"] == "on" else None


def bound_to_quest(store, server: str, player: str) -> bool:
    """On a quest, or its thread is being made: nothing else may start for them."""
    group = quest_group(store, server, player)
    return group is not None and store.load_quest(server, group["quest"])["status"] != "open"


def playing_with(store, server: str, player: str) -> dict | None:
    """Whom they adventure with now: the group of a quest that is on, else their campaign party."""
    return on_quest(store, server, player) or party_of(store, server, player)


def title_of(party: dict) -> str:
    """What players are shown: a quest's title, a party's name."""
    return party.get("title") or party["name"]


def party_by_thread(store, server: str, thread_id: str) -> dict | None:
    return next((p for p in store.parties(server) if p.get("thread") == thread_id), None)


def _character(store, server: str, player: str):
    ch = store.character_of(server, player)
    if ch is None:
        raise BotError("You need a character first: take a ready-made character with /character pregen.")
    return ch


def _load(store, server: str, name: str) -> dict:
    party = store.load_party(server, name)
    if party is None:
        raise BotError(f"There's no party called {name.strip()}.")
    return party


def create_party(store, server: str, player: str, name: str) -> dict:
    name = " ".join(name.split())
    if not name or len(name) > NAME_MAX:
        raise BotError(f"A party name needs 1 to {NAME_MAX} characters.")
    if name.startswith(DUEL_MARK):
        raise BotError(f"A party name can't start with {DUEL_MARK}: that marks a duel.")
    if QUEST_MARK in name:
        raise BotError(f"A party name can't have {QUEST_MARK} in it: that marks a quest.")
    _character(store, server, player)
    current = party_of(store, server, player)
    if current is not None:
        raise BotError(f"You're already in {current['name']}. Leave it first with /party leave.")
    existing = store.load_party(server, name)
    if existing is not None:
        raise BotError(f"There's already a party called {existing['name']} on this server.")
    party = {"name": name, "leader": player, "members": [player], "invites": [], "thread": None}
    store.save_party(server, party)
    return party


def invite(store, server: str, leader: str, invitee: str) -> dict:
    party = party_of(store, server, leader)
    if party is None or party["leader"] != leader:
        raise BotError("Only the leader of a party can invite.")
    if invitee in party["members"]:
        raise BotError("They're already in your party.")
    if invitee in party["invites"]:
        raise BotError("They're already invited.")
    if len(party["members"]) + len(party["invites"]) >= PARTY_CAP:
        raise BotError(f"A party holds at most {PARTY_CAP} players, counting pending invites.")
    party["invites"].append(invitee)
    store.save_party(server, party)
    return party


def join(store, server: str, player: str, name: str) -> dict:
    party = _load(store, server, name)
    if player not in party["invites"]:
        raise BotError(f"You aren't invited to {party['name']}. Ask its leader for a /party invite.")
    _character(store, server, player)
    current = party_of(store, server, player)
    if current is not None:
        raise BotError(f"You're already in {current['name']}. Leave it first with /party leave.")
    fight = store.load_fight(server, party["name"])
    if fight is not None and fight["fighters"].get(player) == store.character_of(server, player).name:
        raise BotError(f"{party['name']} is still in the fight you left. Join again when it's over.")
    from isekai_dm.bot.fights import to_the_death
    if to_the_death(store, server, player):
        raise BotError("You're in a fight to the death. Join once it's over.")
    if bound_to_quest(store, server, player) and store.load_session(server, party["name"]) is not None:
        raise BotError(f"You're on a quest, and {party['name']} has a session running. Join once one of them is over.")
    party["invites"].remove(player)
    party["members"].append(player)
    store.save_party(server, party)
    return party


def leave(store, server: str, player: str) -> tuple[dict | None, str]:
    """Leave the roster and the quorum. The lead passes to the longest-standing member; the last one out disbands."""
    party = party_of(store, server, player)
    if party is None:
        raise BotError("You're not in a party.")
    party["members"].remove(player)
    if not party["members"]:
        store.delete_party(server, party["name"])
        store.delete_session(server, party["name"])
        store.delete_fight(server, party["name"])
        return None, f"{party['name']} has disbanded."
    note = f"You left {party['name']}."
    if party["leader"] == player:
        party["leader"] = party["members"][0]
        ch = store.character_of(server, party["leader"])
        note += f" {ch.name if ch else 'The longest-standing member'} now leads {party['name']}."
    store.save_party(server, party)
    return party, note


def leave_group(store, server: str, group: dict, player: str) -> dict:
    """Out of a quest's group. The record stays, even empty: the quest's ending needs it."""
    group = store.load_party(server, group["name"]) or group
    group["members"] = [p for p in group["members"] if p != player]
    if group["leader"] == player and group["members"]:
        group["leader"] = group["members"][0]
    store.save_party(server, group)
    return group


def set_thread(store, server: str, name: str, thread_id: str) -> dict:
    party = _load(store, server, name)
    party["thread"] = thread_id
    store.save_party(server, party)
    return party


def member_names(store, server: str, party: dict) -> list[str]:
    out = []
    for p in party["members"]:
        ch = store.character_of(server, p)
        out.append(ch.name if ch else p)
    return out


def roster_lines(store, server: str, party: dict) -> list[str]:
    from isekai_dm.srd import load_srd

    srd = load_srd()
    lines = [f"🏮 {party['name']} ({len(party['members'])} of {PARTY_CAP})"]
    for p in party["members"]:
        ch = store.character_of(server, p)
        mark = "👑" if p == party["leader"] else "·"
        who = f"{ch.name} · Lv {ch.level} {srd.cls(ch.class_index)['name']}" if ch else p
        lines.append(f"{mark} {who}")
    if party.get("senpai"):
        from isekai_dm.bot.senpai import title
        lines.append(f"🌸 {title(party['senpai']['name'])}, your Senpai")
    if party["invites"]:
        n = len(party["invites"])
        lines.append(f"✉️ {n} invite{'s' if n != 1 else ''} pending")
    return lines
