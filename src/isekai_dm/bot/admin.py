"""The admin side: who may approve, sibling claims, the Gift switch, and the month's spend. Pure, no Discord.

Admin rights belong to a Discord role; the adapter reads it and passes is_admin, and every admin action checks it."""
from __future__ import annotations

from datetime import UTC, datetime

from isekai_dm.bot import BotError
from isekai_dm.bot.config import Settings
from isekai_dm.gifts.library import find, gift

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


def _usd(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def spend_text(store, server: str, settings: Settings, now: float) -> str:
    totals = month_totals(store, server, now)
    parts = []
    for kind, label in (("ai", "🤖 AI"), ("image", "🎨 Images")):
        cents, calls = totals[kind]
        parts.append(f"{label}: {_usd(cents)} of {_usd(_cap_cents(kind, settings))} "
                     f"({calls} call{'s' if calls != 1 else ''})")
    return " · ".join(parts)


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
