"""A character leaving the world for good (Plan 10): a graduate's death, and the bookkeeping it shares with
retiring. The character leaves its party (logged there), its Gift returns to the pool, and it is marked dead; a death
also goes into the profile and the world bible."""
from __future__ import annotations

from isekai_dm.bot.bible import record_fact
from isekai_dm.bot.parties import leave, party_of
from isekai_dm.bot.profiles import change_profile, load_profile

FALLEN_NOTE = "✝ {name} has died. Their story stays in /journal {name}. When you're ready, /reincarnate."


def leave_the_world(store, server: str, player: str, name: str, now: float, log_line: str) -> None:
    """Shared by retiring and dying: out of the party (with `log_line` in its log), the Gift back to the pool, and the
    character marked dead so the player may reincarnate."""
    party = party_of(store, server, player)
    if party is not None:
        store.append_log(server, party["name"], now, "note", "bot", log_line)
        leave(store, server, player)
    pool = store.load_pool(server)
    pool.died(name)
    store.save_pool(server, pool)
    store.mark_dead(server, player)


def fall(store, server: str, player: str, name: str, reason: str, died_round: int | None, now: float) -> str:
    """A graduate died in a fight: the bookkeeping, the profile's `died`, and "The Fall of <name>" in the world
    bible. Returns the private note for the player."""
    leave_the_world(store, server, player, name, now, f"✝ {name} fell in battle.")
    change_profile(store, server, name,
                   lambda p: p.update(died={"at": now, "reason": reason, "round": died_round}))
    what = reason.strip().rstrip(".") or "a fight"
    record_fact(store, server, "event", f"The Fall of {name}", f"{name} died in battle: {what}.", "death", now)
    return FALLEN_NOTE.format(name=name)


def lost_a_graduate(store, server: str, player: str) -> bool:
    """The player has had a graduate die or retire on this server: they know the basics, so tips start off."""
    return any(load_profile(store, server, ch.name).get("graduated") for ch in store.fallen_of(server, player))
