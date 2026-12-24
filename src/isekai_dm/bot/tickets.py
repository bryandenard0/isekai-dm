"""Tickets (Plan 17b): a private thread between a player and the admins.

A ticket's record says who opened it, what kind it is, when, and whether it's open. What the player writes is never
given to this module or to the core: the Discord adapter puts it straight into the thread, and it stays there."""
from __future__ import annotations

from isekai_dm.bot import BotError

KINDS = {"broken": "Something's broken", "rules": "A rules question", "story": "My character or story",
         "private": "Something else (private)"}
MOST_OPEN = 3                      # for one player
THREAD_WAIT = 60.0                 # seconds a ticket waits for its thread
FORGOTTEN = 90 * 86400.0           # a closed ticket's record


class AlreadyClosed(BotError):
    pass


def tidy(store, server: str, now: float) -> None:
    """Forget tickets whose thread never came (a restart cut them short) and those closed long ago."""
    for t in store.tickets(server):
        if ((t["status"] == "opening" and now - t["opened"] >= THREAD_WAIT)
                or (t["status"] == "closed" and now - t["closed"] >= FORGOTTEN)):
            store.delete_ticket(server, t["id"])


def may_open(store, server: str, player: str, kind: str, now: float) -> None:
    """Raises BotError if this player can't open a ticket of this kind now."""
    if kind not in KINDS:
        raise BotError("There's no such kind of ticket.")
    tidy(store, server, now)
    mine = [t for t in store.tickets(server) if t["player"] == player and t["status"] != "closed"]
    if any(t["status"] == "opening" and t["kind"] == kind for t in mine):
        raise BotError("That ticket is being opened already. Give it a moment.")
    if len(mine) >= MOST_OPEN:
        links = ", ".join(f"{t['id']}: <#{t['thread']}>" for t in mine if t["thread"])
        raise BotError(f"You have {len(mine)} tickets open, and that's the most ({links or 'they are being opened'}). Write "
                       "in one of those, or close one first. If its thread is gone, use /ticket close number: with its number.")


def open_ticket(store, server: str, player: str, kind: str, now: float) -> dict:
    """A new ticket, waiting for its thread."""
    with store.locked():
        may_open(store, server, player, kind, now)
        ticket = {"id": store.next_ticket_id(server), "player": player, "kind": kind, "status": "opening",
                  "thread": None, "notice": None, "opened": now, "closed": None, "closed_by": None}
        store.save_ticket(server, ticket)
        return ticket


def ticket_thread_created(store, server: str, ticket_id: str, thread: str) -> dict | None:
    """The ticket, now open; None if it isn't waiting for a thread any more."""
    with store.locked():
        ticket = store.load_ticket(server, ticket_id)
        if ticket is None or ticket["status"] != "opening":
            return None
        ticket.update(status="open", thread=thread)
        store.save_ticket(server, ticket)
        return ticket


def ticket_abandoned(store, server: str, ticket_id: str) -> None:
    """Its thread couldn't be made: there is no ticket."""
    with store.locked():
        ticket = store.load_ticket(server, ticket_id)
        if ticket is not None and ticket["status"] == "opening":
            store.delete_ticket(server, ticket_id)


def ticket_noticed(store, server: str, ticket_id: str, message: str) -> None:
    """The admins were told, in this message."""
    with store.locked():
        ticket = store.load_ticket(server, ticket_id)
        if ticket is not None:
            store.save_ticket(server, ticket | {"notice": message})


def close_ticket(store, server: str, ticket_id: str, by: str, is_admin: bool, now: float) -> dict:
    with store.locked():
        ticket = store.load_ticket(server, ticket_id)
        if ticket is None or ticket["status"] == "opening":
            raise BotError(f"There is no ticket {ticket_id}.")
        if by != ticket["player"] and not is_admin:
            raise BotError("Only the player who opened a ticket, or an admin, can close it.")
        if ticket["status"] == "closed":
            raise AlreadyClosed(f"Ticket {ticket_id} is already closed.")
        ticket.update(status="closed", closed=now, closed_by=by)
        store.save_ticket(server, ticket)
        return ticket


def thread_deleted(store, server: str, thread: str, now: float) -> dict | None:
    """Someone deleted this thread: its ticket is closed, by nobody in particular. None if there was none open."""
    with store.locked():
        ticket = in_thread(store, server, thread)
        if ticket is None or ticket["status"] != "open":
            return None
        ticket.update(status="closed", closed=now)
        store.save_ticket(server, ticket)
        return ticket


def open_tickets(store, server: str) -> list[dict]:
    """What's open, oldest first."""
    return [t for t in store.tickets(server) if t["status"] == "open"]


def in_thread(store, server: str, thread: str) -> dict | None:
    """The ticket whose thread this is."""
    return next((t for t in store.tickets(server) if t["thread"] == thread), None)


def title(ticket: dict) -> str:
    return f"🎫 Ticket {ticket['id']} · {KINDS[ticket['kind']]}"


def greeting(ticket: dict) -> str:
    """In the thread, under what the player wrote."""
    return (f"{title(ticket)}\n<@{ticket['player']}>, only you and the admins can read this thread. Add anything that helps, "
            "such as a screenshot. An admin will answer here. Press Close when it's sorted.")


def notice(ticket: dict) -> str:
    """For the admins: who and what kind, never what was written."""
    line = f"Ticket {ticket['id']} from <@{ticket['player']}>: {KINDS[ticket['kind']]}. <#{ticket['thread']}>"
    if ticket["status"] == "closed":
        by = ticket["closed_by"]
        return f"✅ {line} " + (f"Closed by <@{by}>." if by else "Closed: its thread was deleted.")
    return f"🎫 {line}"
