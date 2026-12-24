"""A character leaving the world for good (Plan 10): a graduate's death, and the bookkeeping it shares with
retiring. The character leaves its party (logged there), its Gift returns to the pool, and it is marked dead; a death
also goes into the profile and the world bible."""
from __future__ import annotations

from isekai_dm.bot.bible import record_fact
from isekai_dm.bot.parties import leave, leave_group, party_of, quest_group, raid_seat
from isekai_dm.bot.profiles import change_profile, load_profile

FALLEN_NOTE = "✝ {name} has died. Their story stays in /journal {label}. When you're ready, /reincarnate."


def rested_name(label: str) -> str:
    """"Kaito (fallen 2)" → "Kaito"."""
    return label.rsplit(" (", 1)[0] if label.endswith(")") else label


def _keep_a_voice(store, server: str, party: dict | None, player: str, why: str) -> None:
    """The fallen may go on typing in the thread they fell in, to say goodbye."""
    if why == "fallen" and party is not None and player not in party.get("fallen", ()):
        store.save_party(server, {**party, "fallen": [*party.get("fallen", ()), player]})


def leave_the_world(store, server: str, player: str, name: str, now: float, log_line: str,
                    why: str = "fallen") -> str:
    """Shared by retiring and dying: out of the party and any quest (with `log_line` in its log), the Gift back to the pool, and the
    character laid to rest under "<name> (<why>)", so the player may reincarnate and the name is free. Returns the
    resting name."""
    party = party_of(store, server, player)
    if party is not None:
        store.append_log(server, party["name"], now, "note", "bot", log_line)
        left, _note = leave(store, server, player)
        _keep_a_voice(store, server, left, player, why)
    for group in (quest_group(store, server, player), raid_seat(store, server, player)):
        if group is None:
            continue
        store.append_log(server, group["name"], now, "note", "bot", log_line)
        group = leave_group(store, server, group, player)
        if not group["members"] and store.load_quest(server, group["quest"])["status"] == "open":
            store.delete_party(server, group["name"])        # nobody waits for it now
        else:
            _keep_a_voice(store, server, group, player, why)
    pool = store.load_pool(server)
    pool.died(name)
    store.save_pool(server, pool)
    return store.lay_to_rest(server, player, why) or name


def fall(store, server: str, player: str, name: str, reason: str, died_round: int | None, now: float) -> str:
    """A graduate died in a fight: the bookkeeping, the profile's `died`, and "The Fall of <name>" in the world
    bible. Returns the resting name ("Kaito (fallen)"), where the profile and journal now live."""
    label = leave_the_world(store, server, player, name, now, f"✝ {name} fell in battle.")
    change_profile(store, server, label,
                   lambda p: p.update(died={"at": now, "reason": reason, "round": died_round}))
    what = reason.strip().rstrip(".") or "a fight"
    title = f"The Fall of {name}" if store.load_entry(server, f"The Fall of {name}") is None else f"The Fall of {label}"
    record_fact(store, server, "event", title, f"{name} died in battle: {what}.", "death", now)
    return label


def lost_a_graduate(store, server: str, player: str) -> bool:
    """The player has had a graduate die or retire on this server: they know the basics, so tips start off."""
    return any(load_profile(store, server, ch.name).get("graduated") for ch in store.fallen_of(server, player))
