"""A Gift used in the story: who may, what it costs, and what the DM is told. Fights run theirs in gifts/use.py."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.ai.gift_tool import GIFT_TOOL, REFUSED, used_result
from isekai_dm.gifts.model import UniqueGift, power_text, text_at
from isekai_dm.gifts.prices import price_outside
from isekai_dm.rules.abilities import proficiency_bonus
from isekai_dm.rules.character import Character, merged
from isekai_dm.rules.gift_uses import character_gift, gift_recharge, gift_uses_left, spend_gift_use


@dataclass(frozen=True)
class StoryUse:
    answer: str                 # for the DM
    is_error: bool = False
    line: str | None = None     # for the thread


def story_gift(ch: Character) -> UniqueGift | None:
    g = character_gift(ch)
    return g if isinstance(g, UniqueGift) and g.where == "story" else None


def _left(ch: Character) -> str:
    n = gift_uses_left(ch)
    return "always on" if n is None else f"{n} left until a {gift_recharge(ch)}"


def gift_note(ch: Character) -> str:
    """The line about this character's Gift that the DM reads."""
    g = character_gift(ch)
    if g is None:
        return ""
    if story_gift(ch):
        return f"Gift, for the story ({_left(ch)}): {g.name}. {text_at(g, ch.level)}"
    return f"Gift, for fights (the engine runs it): {g.name}. {power_text(g, ch.level)}"


def _refuse(why: str) -> StoryUse:
    return StoryUse(why, is_error=True)


def _feed(store, server: str, session: dict, amount: int) -> str:
    """Iron Supper: everyone here gets the Temporary HP, which never stack."""
    names = []
    for player in session["players"]:
        ch = store.character_of(server, player)
        if ch is not None and not ch.dead:
            store.update_character(server, player, lambda now: replace(now, temp_hp=max(now.temp_hp, amount)))
            names.append(ch.name)
    return f" {', '.join(names)}: {amount} Temporary HP."


def _owed(session: dict, name: str) -> bool:
    return name in session.get("gifts_owed", [])


def told(store, server: str, party_name: str) -> None:
    """The DM narrated: every use so far has been told, so none is owed any more."""
    if (store.load_session(server, party_name) or {}).get("gifts_owed"):
        store.update_session(server, party_name, lambda s: s.pop("gifts_owed", None))


def _at_the_fire(session: dict) -> int:
    return (session.get("rests") or {}).get("short", 0)


def story_use(store, server: str, party_name: str, call: dict, *, batch: list[str], used: set[str], rng) -> StoryUse:
    """One use_gift call. `batch`: the new messages, one `Name: text` each, so the DM can't spend a Gift for someone who
    didn't write. `used`: who already used theirs this turn; it is added to. A use is owed until the DM narrates: if the
    model fails in between, asking again costs nothing."""
    missing = [k for k in GIFT_TOOL["input_schema"]["required"] if k not in call]
    if missing:
        return _refuse(f"The request is missing {', '.join(missing)}.")
    name, session = str(call["character"]).strip(), store.load_session(server, party_name)
    members = {ch.name.lower(): (p, ch) for p in store.load_party(server, party_name)["members"]
               if (ch := store.character_of(server, p)) is not None}
    if name.lower() not in members:
        return _refuse(f"{name} is not in this party.")
    player, ch = members[name.lower()]
    g = story_gift(ch)
    if session is None or player not in session["players"]:
        return _refuse(f"{ch.name} is away and not in this scene.")
    if store.load_fight(server, party_name) is not None:
        return _refuse("A fight is on: story Gifts wait until it is over.")
    if g is None:
        return _refuse(f"{ch.name} has no Gift for the story: theirs is for fights, and the engine runs it.")
    if not any(line.startswith(f"{ch.name}: ") for line in batch):
        return _refuse(f"{ch.name}'s player didn't ask for this in the new messages. Only they can use it.")
    if g.per == "always":
        return _refuse(f"{g.name} is always on: it needs no call. Let it work as its text says.")
    if ch.name in used:
        return _refuse(f"{ch.name} already used their Gift this turn.")
    if call["refused"]:
        return StoryUse(REFUSED)
    works = used_result(ch.name, text_at(g, ch.level))
    if _owed(session, ch.name):
        used.add(ch.name)
        return StoryUse(works)
    if not gift_uses_left(ch):
        return _refuse(f"{g.name} has no uses left until a {gift_recharge(ch)}.")
    if g.trick == "iron-supper" and _at_the_fire(session) <= session.get("suppers_at", 0):
        return _refuse(f"{g.name} is cooked on a Short Rest: call rest with kind short first, then use_gift again.")
    new, price = price_outside(spend_gift_use(ch), rng)
    store.update_character(server, player, lambda now: merged(ch, new, now))
    used.add(ch.name)
    store.update_session(server, party_name, lambda s: s.setdefault("gifts_owed", []).append(ch.name))
    line = f"🌀 {ch.name} uses {g.name} ({_left(new)})."
    if g.trick == "iron-supper":
        amount = sum(rng.randint(1, 6) for _ in range(g.number(ch.level))) + proficiency_bonus(ch.level)
        store.update_session(server, party_name, lambda s: s.update(suppers_at=_at_the_fire(s)))
        line += _feed(store, server, session, amount)
    return StoryUse(works, line=line + (f" Drawback: {price}" if price else ""))
