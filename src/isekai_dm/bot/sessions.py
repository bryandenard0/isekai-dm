"""Sessions: a leader starts one when at least 60% of the party is here (rounded up); /session end or 30 minutes of
silence ends it, with a summary entry in the party log. Times are seconds from an injected clock."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.parties import bound_to_quest, member_names, party_of

HERE_WINDOW = 10 * 60.0     # a /here (or /session start) counts for 10 minutes
FEWEST = 2                  # a campaign is for 2 or more players, once they've graduated


def quorum_needed(members: int) -> int:
    """ceil(0.6 * n), in integers: 1 of 1, 2 of 2, 2 of 3, 3 of 4, 3 of 5, 4 of 6, 5 of 7, 5 of 8."""
    return (3 * members + 4) // 5


def active_session(store, server: str, party_name: str) -> dict | None:
    return store.load_session(server, party_name)


def _member_party(store, server: str, player: str) -> dict:
    party = party_of(store, server, player)
    if party is None:
        raise BotError("You're not in a party. Make one with /party create, or ask a leader for an invite. To "
                       "learn the game on your own: /tutorial.")
    return party


def here(store, server: str, player: str, now: float) -> dict:
    """Say you're here, for the quorum. Counts for 10 minutes."""
    party = _member_party(store, server, player)
    party.setdefault("here", {})[player] = now
    store.save_party(server, party)
    return party


def _present(party: dict, now: float) -> list[str]:
    marks = party.get("here", {})
    return [p for p in party["members"] if p in marks and now - marks[p] <= HERE_WINDOW]


def present_count(store, server: str, party: dict, now: float) -> int:
    return len(_present(party, now))


def _names(store, server: str, players: list[str]) -> str:
    return ", ".join(member_names(store, server, {"members": players}))


def start_session(store, server: str, player: str, now: float) -> dict:
    party = _member_party(store, server, player)
    if party["leader"] != player:
        raise BotError("Only the leader can start a session.")
    if active_session(store, server, party["name"]) is not None:
        raise BotError(f"A session is already running for {party['name']}.")
    from isekai_dm.bot.tutorial import alone
    if (len(party["members"]) < FEWEST and not alone(store, server, party)
            and store.load_fight(server, party["name"]) is None):                              # a fight is played out
        raise BotError("A campaign is for 2 or more players. Invite a friend with /party invite, or look in the party "
                       "finder. On your own you can play quests: /quest board.")
    from isekai_dm.bot.fights import to_the_death
    away = [p for p in party["members"] if bound_to_quest(store, server, p)]
    if away:
        raise BotError(f"{_names(store, server, away)} {'is' if len(away) == 1 else 'are'} on a quest. The session can "
                       "start once they're back.")
    busy = [p for p in party["members"] if to_the_death(store, server, p)]
    if busy:
        raise BotError(f"{_names(store, server, busy)} {'is' if len(busy) == 1 else 'are'} in a fight to the death. The "
                       "session can start once it's over.")
    party = here(store, server, player, now)
    present, n = _present(party, now), len(party["members"])
    need = quorum_needed(n)
    if len(present) < need:
        raise BotError(f"{len(present)} of {n} here; a session needs {need}. Others can type /here.")
    session = {"started": now, "last": now, "players": present, "messages": 0}
    store.save_session(server, party["name"], session)
    store.append_log(server, party["name"], now, "session", "bot", f"Session started with {_names(store, server, present)}.")
    return session


def record_message(store, server: str, party_name: str, player: str, now: float) -> dict:
    """Count a message in the active session: it keeps the session awake and adds late arrivals to the players."""
    def bump(session: dict) -> None:
        session["last"] = now
        session["messages"] += 1
        if player not in session["players"]:
            session["players"].append(player)

    session = store.update_session(server, party_name, bump)
    if session is None:
        raise BotError("There's no session running.")
    return session


def close_session(store, server: str, party: dict, session: dict, now: float, paused_after: float | None = None) -> str:
    names = session.get("names", {})                 # a quest's: who played, even if they have a new character now
    players = sorted(names.get(p) or member_names(store, server, {"members": [p]})[0] for p in session["players"])
    minutes = round((now - session["started"]) / 60)
    count = session["messages"]
    ran = f"{minutes} minute{'s' if minutes != 1 else ''}"
    head = (f"Session ended after {ran}." if paused_after is None
            else f"Session paused after {paused_after:g} minutes of silence ({ran} in all).")
    text = f"{head} Played: {', '.join(players)} · {count} message{'s' if count != 1 else ''}."
    store.append_log(server, party["name"], now, "session", "bot", text)
    store.delete_session(server, party["name"])
    # the DM's worker writes the summary, journals and world facts on the next tick (Plan 6b)
    store.save_wrapup(server, party["name"], {"party": party["name"], "started": session["started"], "ended": now,
                                              "players": list(session["players"]), "tries": 0,
                                              "names": session.get("names", {})})
    return text


def end_session(store, server: str, player: str, now: float) -> str:
    party = _member_party(store, server, player)
    session = active_session(store, server, party["name"])
    if session is None:
        raise BotError(f"There's no session running for {party['name']}.")
    if party["leader"] != player:
        raise BotError("Only the leader can end a session.")
    return close_session(store, server, party, session, now)


def check_pauses(store, server: str, now: float, pause_minutes: float = 30) -> list[tuple[dict, str]]:
    """End every session on this server that has been silent for pause_minutes."""
    out = []
    for party in store.parties(server):
        if "quest" in party:                         # a quest ends its own way (bot/quests.py)
            continue
        session = active_session(store, server, party["name"])
        if session is not None and now - session["last"] >= pause_minutes * 60:
            text = close_session(store, server, party, session, now, paused_after=pause_minutes)
            out.append((party, text))
    return out
