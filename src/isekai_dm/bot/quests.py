"""The quest board (Plan 17): short adventures for graduates, alone or with up to three others.

A quest is a JSON record with a status: open (on the board), starting (its thread is being made), on, or ended. Its
players are a party record of their own, named by quest_name(), so sessions, fights and the DM work as they do for a
party (bot/parties.py says who is who). `secret` is for the DM alone."""
from __future__ import annotations

from collections import Counter

from isekai_dm.ai.quest_ai import QuestTextError, clean_quest
from isekai_dm.bot import BotError
from isekai_dm.bot.admin import month_totals
from isekai_dm.bot.parties import member_names
from isekai_dm.bot.store import QUEST_MARK
from isekai_dm.rules.quests import can_die

BOARD = {"solo": ("easy", "normal", "hard", "deadly"), "adventure": ("easy", "normal", "normal", "hard")}
SEATS = {"solo": (1, 1), "adventure": (2, 4)}       # the fewest and the most players
RESTOCK, RETRY = 86400.0, 3600.0                    # seconds until the board may be filled again; after a failed call
EXPIRES, FORGOTTEN = 14 * 86400.0, 90 * 86400.0     # an open quest nobody takes; an ended one's record
QUEST_STOP = 0.8                                    # of the month's AI limit: past it no quest starts and none is written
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
    line = f"{quest['kind'].title()} · {quest['difficulty'].title()}"
    return f"☠ {line}" if quest["difficulty"] == "deadly" else line


def danger(quest: dict) -> str:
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
    return (f"{head} · {seats_text(store, server, quest)}\n{quest['giver']}, {quest['place']}: {quest['hook']}\n"
            f"{danger(quest)}{here}")


# --- the board -------------------------------------------------------------------------------------------
def on_board(store, server: str) -> list[dict]:
    return [q for q in store.quests(server) if q["status"] == "open"]


def wanted(store, server: str) -> list[tuple[str, str]]:
    """The board's empty places, as (kind, difficulty). Quests an admin added take none."""
    full = Counter((kind, d) for kind, ds in BOARD.items() for d in ds)
    full.subtract((q["kind"], q["difficulty"]) for q in on_board(store, server) if q["by"] == "board")
    return [place for place, n in full.items() for _ in range(n)]


def titles(store, server: str) -> list[str]:
    return [q["title"] for q in store.quests(server)][-TITLES_TOLD:]


def expire(store, server: str, now: float) -> list[dict]:
    """End the open quests nobody has taken in 14 days, and forget long-ended ones. Returns those just ended."""
    gone = []
    with store.locked():
        for q in store.quests(server):
            if q["status"] == "ended" and now - q["at"] > FORGOTTEN:
                store.delete_quest(server, q["id"])
            elif q["status"] == "open" and now - q["at"] > EXPIRES and group_of(store, server, q["id"]) is None:
                q.update(status="ended", outcome="expired", at=now)
                store.save_quest(server, q)
                gone.append(q)
    return gone


def needs_restock(store, server: str, now: float) -> bool:
    return now >= store.load_board(server)["next"] and bool(wanted(store, server))


def claim_restock(store, server: str, now: float) -> list[tuple[str, str]]:
    """The places to fill, or [] when it isn't time. Only one caller gets them."""
    with store.locked():
        if not needs_restock(store, server, now):
            return []
        store.update_board(server, lambda b: b.update(next=now + RESTOCK))
        return wanted(store, server)


def restock_failed(store, server: str, now: float) -> None:
    store.update_board(server, lambda b: b.update(next=now + RETRY))


def add_quest(store, server: str, quest: dict, by: str, now: float) -> dict:
    """Put a quest on the board, whoever wrote it. Raises BotError."""
    kind, difficulty = quest.get("kind"), quest.get("difficulty")
    if kind not in BOARD:
        raise BotError("A quest is solo or an adventure.")
    if difficulty not in BOARD[kind]:
        raise BotError(f"{'A solo quest' if kind == 'solo' else 'An adventure'} is {', '.join(dict.fromkeys(BOARD[kind]))}.")
    try:
        text = clean_quest(quest)
    except QuestTextError as e:
        raise BotError(str(e)) from e
    with store.locked():
        if any(q["title"].casefold() == text["title"].casefold() for q in store.quests(server) if q["status"] != "ended"):
            raise BotError(f"There's already a quest called {text['title']}.")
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
