"""Shops at SRD prices. The DM opens one, and the players buy and sell; no price is ever the DM's. The open shop lives in
the session document, so it closes with the session."""
from __future__ import annotations

import random
from dataclasses import dataclass, replace

from isekai_dm.ai.fight_ai import SHOP_SIZES, SHOP_TOOL
from isekai_dm.bot import BotError
from isekai_dm.bot.inventory import Done, matching, one_name, own_character, quiet_party, take_coins
from isekai_dm.bot.parties import playing_with
from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.items import (
    CATALOGUE,
    DIAMOND,
    GP,
    SCROLL,
    SCROLL_SPELLS,
    Item,
    ItemError,
    coins,
    item_name,
    kind_of,
    sale_price,
    value,
)
from isekai_dm.rules.treasure import forms
from isekai_dm.rules.words import counted
from isekai_dm.srd import Srd

VILLAGE_MOST = 50 * GP
SCROLLS, UNCOMMON = 4, 3
MOST_AT_ONCE = 20
NO_SHOP = "No shop is open. Ask the DM to find you one."
WINDOW = 1950                                       # characters: /shop fits one message
SOLD_AS_MAGIC = ("spell-scroll-cantrip", "spell-scroll-level-1")          # sold with a spell on them instead


@dataclass(frozen=True)
class Opened:
    answer: str                    # for the DM
    is_error: bool = False
    line: str = ""                 # for the thread


# --- what's on the shelves -----------------------------------------------------------------------------
def _ordinary(srd: Srd, size: str) -> list[Item]:
    """What never runs out: the SRD's equipment, Potions of Healing, and Diamonds in a city."""
    goods = [Item("", r["index"]) for r in srd.equipment_records() if r.get("cost") and r["index"] not in SOLD_AS_MAGIC]
    if size == "village":
        return [i for i in goods if value(srd, i) <= VILLAGE_MOST]
    return goods + ([Item("", DIAMOND)] if size == "city" else [])


def _scrolls(srd: Srd, levels: tuple[int, ...], rng: random.Random) -> list[Item]:
    return [Item("", SCROLL, spell=s) for s in
            rng.sample([s for s in SCROLL_SPELLS if srd.spell(s)["level"] in levels], SCROLLS)]


def _special(srd: Srd, size: str, rng: random.Random) -> list[Item]:
    """The magic goods, one of each."""
    if size == "village":
        return []
    out = _scrolls(srd, (0, 1), rng)
    if size == "city":
        out += _scrolls(srd, (2, 3), rng)
        goods = _ordinary(srd, "town")
        bases = {k: [i.key for i in goods if kind_of(srd, i) == k] for k in ("weapon", "armor")}
        keys = [k for k, m in CATALOGUE.items() if m.rarity == "Uncommon"]
        out += [rng.choice(forms(srd, k, bases)) for k in rng.sample(keys, UNCOMMON)]
    return out


def stock(srd: Srd, size: str, rng: random.Random) -> list[Item]:
    return _ordinary(srd, size) + _special(srd, size, rng)


def _shelves(srd: Srd, shop: dict) -> list[Item]:
    return _ordinary(srd, shop["size"]) + [Item.from_dict(d) for d in shop["items"]]


# --- opening one ---------------------------------------------------------------------------------------
def open_shop(srd: Srd, store, server: str, party_name: str, call: dict, rng: random.Random) -> Opened:
    """One open_shop call. The same shop asked for again in a session keeps its shelves, and what was sold stays
    sold."""
    missing = [k for k in SHOP_TOOL["input_schema"]["required"] if k not in call]
    if missing:
        return Opened(f"The request is missing {', '.join(missing)}.", True)
    name, place = " ".join(str(call["name"]).split())[:60], " ".join(str(call["place"]).split())[:80]
    size = call["size"]
    if not name or not place:
        return Opened("A shop needs a name and a place.", True)
    if size not in SHOP_SIZES:
        return Opened(f"A shop's size is {', '.join(SHOP_SIZES)}, not {size}.", True)
    with store.locked():
        session = store.load_session(server, party_name)
        if session is None:
            return Opened("Shops open during a session.", True)
        if store.load_fight(server, party_name) is not None:
            return Opened("A fight is on: no shop opens until it is over.", True)
        key = name.casefold()
        shop = session.get("shops", {}).get(key) or {
            "name": name, "place": place, "size": size, "items": [i.to_dict() for i in _special(srd, size, rng)]}

        def opened(s: dict) -> None:
            s.setdefault("shops", {})[key] = shop
            s["shop"] = shop
        store.update_session(server, party_name, opened)
    magic = ", ".join(f"{item_name(srd, i)} ({coins(value(srd, i))})" for i in _shelves(srd, shop) if i.magic)
    return Opened(
        f"{shop['name']} is open, a {shop['size']} shop. Beside ordinary gear it has: {magic}. Every price is fixed by "
        "the engine: a discount or a haggle is story only. The players buy and sell with commands; describe the place "
        "in a sentence or two and stop.",
        line=f"🛒 **{shop['name']}** is open ({shop['place']}). /shop to look around, /buy and /sell to trade.")


def _here(store, server: str, player: str) -> tuple[dict, dict]:
    """(whom the player adventures with, their open shop)."""
    party = playing_with(store, server, player)
    shop = ((store.load_session(server, party["name"]) if party else None) or {}).get("shop")
    if not shop:
        raise BotError(NO_SHOP)
    return party, shop


# --- buying and selling --------------------------------------------------------------------------------
def _amount(n: int) -> int:
    if not 1 <= n <= MOST_AT_ONCE:
        raise BotError(f"Trade 1 to {MOST_AT_ONCE} at a time.")
    return n


def buy(srd: Srd, store, server: str, player: str, text: str, amount: int) -> Done:
    n = _amount(amount)
    with store.locked():
        ch = own_character(store, server, player)
        quiet_party(store, server, player)
        party, shop = _here(store, server, player)
        found = matching(srd, _shelves(srd, shop), text)
        if not found:
            raise BotError(f"{shop['name']} has no {text.strip() or 'such thing'}. See what it has with /shop.")
        name, item = one_name(srd, found), found[0]
        special = item.to_dict() in shop["items"]
        if special and len(found) < n:
            raise BotError(f"There's only {len(found)} {name} here.")
        price = value(srd, item) * n
        if ch.copper < price:
            raise BotError(f"{counted(name, n)} costs {coins(price)}. {ch.name} has {coins(ch.copper)}: "
                           f"{coins(price - ch.copper)} short.")

        def bought(now: Character) -> Character:
            now = take_coins(now, price)
            for _ in range(n):
                now = gear.add(srd, now, item)
            return now
        if special:                                # off the shelf first: a crash in between can't sell it twice
            store.update_session(server, party["name"], lambda s: _off_the_shelf(s, item, n))
        store.update_character(server, player, bought)
    return Done(f"🛒 {ch.name} buys {counted(name, n)} for {coins(price)}.")


def _off_the_shelf(session: dict, item: Item, n: int) -> None:
    for _ in range(n):
        session["shop"]["items"].remove(item.to_dict())
    session["shops"][session["shop"]["name"].casefold()] = session["shop"]


def sell(srd: Srd, store, server: str, player: str, text: str, amount: int) -> Done:
    n = _amount(amount)
    with store.locked():
        ch = own_character(store, server, player)
        quiet_party(store, server, player)
        _here(store, server, player)
        found = matching(srd, gear.items_of(srd, ch), text)
        if not found:
            raise BotError(f"{ch.name} has no {text.strip() or 'such thing'}. See /inventory.")
        name = one_name(srd, found)
        if len(found) < n:
            raise BotError(f"{ch.name} only has {len(found)} {name}.")
        found.sort(key=lambda i: (i.prize, i.attuned, i.worn))               # a spare one first
        try:
            paid = sum(sale_price(srd, i) for i in found[:n])
        except ItemError as e:
            raise BotError(str(e)) from e

        def sold(now: Character) -> Character:
            for i in found[:n]:
                now, _ = gear.remove(srd, now, i.id)
            return replace(now, copper=now.copper + paid)
        store.update_character(server, player, sold)
    return Done(f"🛒 {ch.name} sells {counted(name, n)} for {coins(paid)}.")


# --- the window ----------------------------------------------------------------------------------------
def _group(srd: Srd, item: Item) -> str:
    if item.magic:
        return "Magic"
    return {"weapon": "Weapons", "armor": "Armor", "shield": "Armor"}.get(kind_of(srd, item), "Gear")


def window(srd: Srd, store, server: str, player: str) -> str:
    """/shop: everything by group, what the player can afford first. Gear is cut to fit; /buy finds the rest."""
    ch = own_character(store, server, player)
    _, shop = _here(store, server, player)
    groups: dict[str, dict[str, int]] = {g: {} for g in ("Magic", "Weapons", "Armor", "Gear")}
    for i in _shelves(srd, shop):
        groups[_group(srd, i)][item_name(srd, i)] = value(srd, i)
    text = (f"🛒 **{shop['name']}** ({shop['place']}) · {ch.name} has {coins(ch.copper)}\n"
            "Buy with /buy, sell with /sell: shops pay half, and full price for gems. 🔒 marks what's out of reach.")
    for head, goods in groups.items():
        room = WINDOW - len(text) - len(f"\n**{head}** ") - len(", and 999 more")
        text += f"\n**{head}** {_priced(goods, ch.copper, room)}"
    return text


def _priced(goods: dict[str, int], purse: int, room: int) -> str:
    can = sorted((n for n, p in goods.items() if p <= purse), key=lambda n: (-goods[n], n))
    cannot = sorted((n for n, p in goods.items() if p > purse), key=lambda n: (goods[n], n))
    said, names = "", [*can, *cannot]
    for k, name in enumerate(names):
        more = f"{', ' if said else ''}{'🔒 ' if name in cannot else ''}{name} {coins(goods[name])}"
        if len(said) + len(more) > room:
            return f"{said}, and {len(names) - k} more"
        said += more
    return said


def shop_names(srd: Srd, store, server: str, player: str) -> list[str]:
    """What the open shop sells, for /buy's suggestions; nothing if none is open."""
    try:
        _, shop = _here(store, server, player)
    except BotError:
        return []
    return list(dict.fromkeys(item_name(srd, i) for i in reversed(_shelves(srd, shop))))
