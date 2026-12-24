"""The admin side: who may approve, sibling claims, the Gift switch, and the month's spend. Pure, no Discord.

Admin rights belong to a Discord role; the adapter reads it and passes is_admin, and every admin action checks it."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, datetime

from isekai_dm.ai.pricing import most_cents
from isekai_dm.bot import BotError
from isekai_dm.bot.config import Settings
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.store import QUEST_MARK
from isekai_dm.gifts.library import find, gift
from isekai_dm.gifts.pool import BLOODLINE_CAP, CONSIDERING

SPEND_KINDS = ("ai", "image")


def require_admin(is_admin: bool, settings: Settings) -> None:
    if not is_admin:
        raise BotError(f"Only members with the {settings.admin_role} role can do that.")


# --- spend -------------------------------------------------------------------------------------

def month_start(now: float) -> float:
    """The start of the UTC calendar month holding `now`."""
    d = datetime.fromtimestamp(now, UTC)
    return datetime(d.year, d.month, 1, tzinfo=UTC).timestamp()


def record_spend(store, server: str, kind: str, cents: int, note: str, now: float) -> None:
    """What Plans 6 and 7 call after each AI or image request. Integer cents, per server."""
    if kind not in SPEND_KINDS:
        raise ValueError(f"Spend kind must be one of {SPEND_KINDS}, not {kind!r}.")
    if not isinstance(cents, int) or cents < 0:
        raise ValueError(f"Spend must be a whole, non-negative number of cents, not {cents!r}.")
    store.record_spend(server, now, kind, cents, note)


def month_totals(store, server: str, now: float) -> dict[str, tuple[int, int]]:
    """This month's (cents, calls) per kind."""
    out = {k: (0, 0) for k in SPEND_KINDS}
    for e in store.spend_since(server, month_start(now)):
        cents, calls = out[e.kind]
        out[e.kind] = (cents + e.cents, calls + 1)
    return out


def _cap_cents(kind: str, settings: Settings) -> int:
    return round(100 * (settings.ai_cap_usd if kind == "ai" else settings.image_cap_usd))


def over_cap(store, server: str, kind: str, settings: Settings, now: float) -> bool:
    """True once this month's spend of this kind has reached its cap: Plan 6 checks this before each call."""
    return month_totals(store, server, now)[kind][0] >= _cap_cents(kind, settings)


def can_paint(store, server: str, settings: Settings, now: float) -> bool:
    """True when one more picture, at the most it could cost, stays within this month's image cap."""
    spent = month_totals(store, server, now)["image"][0]
    return spent + most_cents(settings.image_model, settings.image_quality) <= _cap_cents("image", settings)


def _usd(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


_QUEST_NOTE = re.compile(rf"{QUEST_MARK}\d+$")       # "dm turn ❖12"; the board's writer is ❖0


def counted_calls(n: int) -> str:
    return f"{n} call{'s' if n != 1 else ''}"


def spend_text(store, server: str, settings: Settings, now: float) -> str:
    totals = month_totals(store, server, now)
    parts = []
    for kind, label in (("ai", "🤖 AI"), ("image", "🎨 Images")):
        cents, calls = totals[kind]
        parts.append(f"{label}: {_usd(cents)} of {_usd(_cap_cents(kind, settings))} "
                     f"({counted_calls(calls)})")
    quests = [e.cents for e in store.spend_since(server, month_start(now)) if e.kind == "ai" and _QUEST_NOTE.search(e.note)]
    of = f"\nof which quests: {_usd(sum(quests))} ({counted_calls(len(quests))})" if quests else ""
    return " · ".join(parts) + of


# --- the Gift switch -----------------------------------------------------------------------------

def gift_switch(store, server: str, name: str, on: bool) -> str:
    """Switch a Gift off (no new offers or sibling claims) or back on. Its holders keep it for now."""
    g = find(name)
    pool = store.load_pool(server)
    if on:
        if g.id not in pool.disabled:
            return f"{g.name} isn't switched off."
        pool.enable(g.id)
        store.save_pool(server, pool)
        return f"✅ {g.name} is back in the pool."
    if g.id in pool.disabled:
        return f"{g.name} is already switched off."
    pool.disable(g.id)
    store.save_pool(server, pool)
    holders = pool.holders_of(g.id)
    held = f" Its holders keep it for now: {', '.join(holders)}." if holders else " No one holds it."
    return f"⛔ {g.name} (Rank {g.rank}) is switched off: no new offers or sibling claims.{held}"


def switched_off_text(store, server: str) -> str:
    pool = store.load_pool(server)
    if not pool.disabled:
        return "No Gifts are switched off."
    items = []
    for gid in sorted(pool.disabled, key=lambda i: gift(i).name):
        g, holders = gift(gid), pool.holders_of(gid)
        items.append(f"{g.name} (Rank {g.rank}" + (f", held by {', '.join(holders)})" if holders else ")"))
    return "⛔ Switched off: " + "; ".join(items)


# --- sibling claims ------------------------------------------------------------------------------

def claim_buttons(server: str, request_id: str):
    from isekai_dm.bot.core import Button
    return (Button("Approve", f"isekai:approve:{server}:{request_id}", "success"),
            Button("Deny", f"isekai:deny:{server}:{request_id}", "danger"))


def request_text(request: dict) -> str:
    if request["kind"] == "pvp":
        said = f"says: {request['answer']}" if request["answer"] else "hasn't answered."
        return (f"☠️ Fight to the death: <@{request['player']}> asks for {request['asker']} against {request['against']} "
                f"(<@{request['target']}>). The loser can die for good.\nWhy: {request['reason']}\n"
                f"{request['target_name']} {said}\nIf you approve, it begins only when both press Ready.")
    return (f"🩸 Sibling claim: <@{request['player']}> wants to play {request['character']} as "
            f"{request['sibling_of']}'s sibling and inherit {request['gift_name']} (Rank {request['rank']}). "
            f"Bloodline: {request['bloodline']} of {BLOODLINE_CAP} living.")


def claim_sibling(store, srd, server: str, player: str, name: str, of: str) -> dict:
    """A new player claims to be the sibling of a living Gift holder. Pending until an admin decides."""
    current = store.character_of(server, player)
    if current is not None:
        raise BotError(f"You already play {current.name}. One character per player per server.")
    ch = build_pregen(srd, name)
    if store.character_named(server, ch.name) is not None:
        raise BotError(f"{ch.name} is already played by someone on this server. Choose another.")
    found = store.character_named(server, of)
    if found is None:
        raise BotError(f"There's no living character called {of.strip()} on this server.")
    sibling = found[1]
    pool = store.load_pool(server)
    claim = pool.claim_sibling(player, ch.name, sibling.name)
    g = gift(pool.gift_of(sibling.name))
    request = {"id": claim.id, "kind": "sibling", "status": "pending", "player": player, "character": ch.name,
               "sibling_of": sibling.name, "gift_id": g.id, "gift_name": g.name, "rank": g.rank,
               "bloodline": len(pool.holders_of(g.id)), "message": None, "by": None}
    store.save_pool(server, pool)
    store.save_request(server, request)
    return request


def withdraw_claim(store, server: str, player: str) -> dict:
    pool = store.load_pool(server)
    if pool.claim_status(player) is None:
        raise BotError("You have no claim waiting.")
    claim = next(c for c in pool.claims.values() if c.player == player)
    pool.withdraw(player)
    store.save_pool(server, pool)
    request = store.load_request(server, claim.id)
    request.update(status="withdrawn", by=player)
    store.save_request(server, request)
    return request


def pending_text(store, server: str, player: str) -> str | None:
    if store.load_pool(server).claim_status(player) is None:
        return None
    return f"{CONSIDERING} Withdraw it with /character withdraw to take three offers instead."


OUTCOMES = {"approved": "✅ Approved by <@{by}>.", "denied": "❌ Denied by <@{by}>.",
            "withdrawn": "↩️ Withdrawn by the player.", "closed": "↩️ Closed. {why}"}


def outcome_text(request: dict) -> str:
    return OUTCOMES[request["status"]].format(by=request["by"], why=request.get("why", ""))


def decide(store, srd, server: str, admin: str, request: dict, approve: bool) -> str:
    """Apply an admin's decision on a pending sibling claim and return the player's DM. Checks the name, the
    bloodline cap and the Gift switch again, since things may have changed while the goddess considered."""
    pool = store.load_pool(server)
    if not approve:
        pool.deny(request["id"])
        store.save_pool(server, pool)
        request.update(status="denied", by=admin)
        store.save_request(server, request)
        return "The goddess denies the claim. Take three offers with /character pregen."
    ch = build_pregen(srd, request["character"])
    if store.character_named(server, ch.name) is not None:
        raise BotError(f"{ch.name} is already played on this server now. Deny the claim so the player can choose again.")
    g = pool.approve(request["id"])
    store.save_character(server, request["player"], replace(ch, gift_id=g.id))
    store.save_pool(server, pool)
    request.update(status="approved", by=admin)
    store.save_request(server, request)
    dm = (f"The goddess agrees: {ch.name} is {request['sibling_of']}'s sibling and carries {g.name}. "
          "Check /status.")
    family = pool.family_quest(g.id)
    if family and g.quest:
        others = [n for n in family if n != ch.name]
        dm += f"\n🩸 Family quest, shared with {', '.join(others)}: {g.quest}"
    return dm
