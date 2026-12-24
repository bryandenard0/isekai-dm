"""The pack in Discord: wearing, attuning, giving, paying, and using items outside a fight. Every change happens under
the store's lock, so two commands at once can't copy an item or a coin, and a fight can't start halfway through."""
from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from isekai_dm.bot import BotError
from isekai_dm.bot.fights import fighting
from isekai_dm.bot.parties import playing_with
from isekai_dm.combat.abilities import fold
from isekai_dm.combat.item_use import HEALING, scroll_check
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import ABILITY_NAMES, modifier
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import parse, roll
from isekai_dm.rules.items import SCROLL, UNITS, Item, ItemError, coins, item_name, on_spell_list
from isekai_dm.rules.resolve import ability_check
from isekai_dm.rules.spellcasting import casting_ability, spell_ability
from isekai_dm.rules.words import counted
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import damage_dice, spell_profile

FIGHTING = "Not during a fight. Only /item use works in one, as part of your plan."
NO_CHARACTER = "You need a character first: /reincarnate, or /character pregen."
MOST_CHOICES = 12
NEEDS_THE_FALLEN = ("revivify", "spare-the-dying")


@dataclass(frozen=True)
class Done:
    line: str                       # for the thread
    note: str = ""                  # for the DM, when the engine can't carry it out


# --- finding things ------------------------------------------------------------------------------------
def matching(srd: Srd, items: list[Item], text: str) -> list[Item]:
    """The items a player means: those with this name, or else with it as a part of theirs."""
    want, named = fold(text), [(fold(item_name(srd, i)), i) for i in items]
    return [i for n, i in named if n == want] or [i for n, i in named if want and want in n]


def one_name(srd: Srd, found: list[Item]) -> str:
    """The one name these all have. Raises BotError with the choices if there are several."""
    names = list(dict.fromkeys(item_name(srd, i) for i in found))
    if len(names) > 1:
        raise BotError(f"Which one: {', '.join(names[:MOST_CHOICES])}{'…' if len(names) > MOST_CHOICES else ''}?")
    return names[0]


def find_item(srd: Srd, ch: Character, text: str, better: Callable[[Item], bool] = lambda i: not i.worn) -> Item:
    """The item in the pack the player means. Of several alike, one that is `better`."""
    found = matching(srd, gear.items_of(srd, ch), text)
    if not found:
        raise BotError(f"{ch.name} has no {text.strip() or 'such thing'}. See /inventory.")
    one_name(srd, found)
    return next((i for i in found if better(i)), found[0])


def parse_coins(text: str) -> int:
    """"4", "4 gp" or "5 sp", in copper."""
    m = re.fullmatch(r"(\d{1,7})\s*(cp|sp|gp|pp|gold)?", str(text).strip().lower())
    copper = int(m.group(1)) * UNITS["gp" if m.group(2) in (None, "gold") else m.group(2)] if m else 0
    if copper <= 0:
        raise BotError("How much? Say a number of gold pieces, like 5, or 5 sp for silver.")
    return copper


def own_character(store, server: str, player: str) -> Character:
    ch = store.character_of(server, player)
    if ch is None:
        raise BotError(NO_CHARACTER)
    return ch


def quiet_party(store, server: str, player: str) -> dict | None:
    """Whom the player adventures with, who aren't fighting. Call it under the store's lock."""
    party = playing_with(store, server, player)
    if fighting(store, server, player) or (party and store.load_fight(server, party["name"]) is not None):
        raise BotError(FIGHTING)
    return party


def _ally(store, server: str, player: str, party: dict | None, name: str) -> str:
    """The player of a living character in the same party."""
    want = fold(name)
    for p in (party or {}).get("members", []):
        ch = store.character_of(server, p)
        if ch is not None and not ch.dead and fold(ch.name) == want:
            return p
    raise BotError(f"{name.strip()} isn't in your party.")


def _patient(store, server: str, player: str, party: dict | None, name: str) -> str:
    """Whom an item is used on. Not someone in a duel: its end would undo it."""
    who = _ally(store, server, player, party, name)
    if who != player and fighting(store, server, who):
        raise BotError(f"{store.character_of(server, who).name} is still in a fight. Wait until it's over.")
    return who


def _other(store, server: str, player: str, party: dict | None, name: str) -> str:
    who = _patient(store, server, player, party, name)
    if who == player:
        raise BotError("That's yourself.")
    return who


# --- changes -------------------------------------------------------------------------------------------
def _change(srd: Srd, store, server: str, player: str, text: str, change, better) -> tuple[Character, Item]:
    with store.locked():
        ch = own_character(store, server, player)
        quiet_party(store, server, player)
        item = find_item(srd, ch, text, better)
        try:
            return store.update_character(server, player, lambda now: change(now, item)), item
        except ItemError as e:
            raise BotError(str(e)) from e


def wear(srd: Srd, store, server: str, player: str, text: str) -> str:
    before = own_character(store, server, player)
    ch, item = _change(srd, store, server, player, text, lambda now, i: gear.wear(srd, now, i.id), lambda i: not i.worn)
    worn = {i.id for i in gear.items_of(srd, ch) if i.worn}
    off = [item_name(srd, i) for i in gear.items_of(srd, before) if i.worn and i.id not in worn]
    said = f"✅ {ch.name} is using the {item_name(srd, item)}."
    if off:
        said += f" The {' and the '.join(off)} went back into the pack."
    if item.magic and item.magic.attune and not item.attuned:
        said += " It does nothing until you attune to it: /item attune."
    return said


def remove(srd: Srd, store, server: str, player: str, text: str) -> str:
    ch, item = _change(srd, store, server, player, text, lambda now, i: gear.take_off(srd, now, i.id), lambda i: i.worn)
    return f"✅ {ch.name} puts the {item_name(srd, item)} away."


def attune(srd: Srd, store, server: str, player: str, text: str) -> str:
    ch, item = _change(srd, store, server, player, text, lambda now, i: gear.set_focus(srd, now, i.id),
                       lambda i: not i.attuned)
    name = item_name(srd, item)
    if item.attuned:
        return f"🕯️ At the next rest, {ch.name} will let go of the {name}."
    wear = " It works while it's worn or in hand: use /item wear." if item.magic.slot and not item.worn else ""
    return f"🕯️ At the next rest, {ch.name} will attune to the {name}. One change a rest.{wear}"


def give(srd: Srd, store, server: str, player: str, text: str, to: str) -> Done:
    with store.locked():
        ch, party = own_character(store, server, player), quiet_party(store, server, player)
        other = _other(store, server, player, party, to)
        item = find_item(srd, ch, text, lambda i: not i.worn and not i.attuned)

        def hand_over(a: Character, b: Character) -> tuple[Character, Character]:
            a, moved = gear.remove(srd, a, item.id)
            return a, gear.add(srd, b, moved)
        a, b = store.update_two(server, player, other, hand_over)
    return Done(f"🎁 {a.name} gives {b.name} {counted(item_name(srd, item))}.")


def take_coins(ch: Character, copper: int) -> Character:
    if ch.copper < copper:
        raise BotError(f"{ch.name} only has {coins(ch.copper)}.")
    return replace(ch, copper=ch.copper - copper)


def pay(srd: Srd, store, server: str, player: str, amount: str, to: str) -> Done:
    copper = parse_coins(amount)
    with store.locked():
        own_character(store, server, player)
        other = _other(store, server, player, quiet_party(store, server, player), to)
        a, b = store.update_two(server, player, other, lambda a, b: (take_coins(a, copper),
                                                                     replace(b, copper=b.copper + copper)))
    return Done(f"💰 {a.name} gives {b.name} {coins(copper)}.")


# --- using something outside a fight -------------------------------------------------------------------
def use(srd: Srd, store, server: str, player: str, text: str, target: str | None, rng: random.Random) -> Done:
    with store.locked():
        ch, party = own_character(store, server, player), quiet_party(store, server, player)
        item = find_item(srd, ch, text)
        if item.key == SCROLL:
            return _read(srd, store, server, player, party, ch, item, target, rng)
        name = item_name(srd, item)
        if item.key in HEALING:
            who = _patient(store, server, player, party, target) if target else player
            line = _heal(store, server, [who], roll(parse(HEALING[item.key]), rng).total)
            _spend(srd, store, server, player, item)
            drinker = store.character_of(server, who).name
            did = f"drinks {counted(name)}" if who == player else f"gives {drinker} {counted(name)}"
            return Done(f"🧪 {ch.name} {did}. {line}")
        if item.key == "potion-of-invisibility":
            who = store.character_of(server, _patient(store, server, player, party, target)) if target else ch
            _spend(srd, store, server, player, item)
            did = "drinks" if who.name == ch.name else f"gives {who.name}"
            line = f"🧪 {ch.name} {did} {counted(name)}. {who.name} turns Invisible."
            return Done(line, f"{line} It lasts an hour, or until they attack, deal damage or cast a spell. Narrate it.")
        if item.key == gear.PEARL:
            try:
                store.update_character(server, player, lambda now: gear.use_pearl(srd, now, item.id)[0])
            except ItemError as e:
                raise BotError(str(e)) from e
            level = gear.use_pearl(srd, ch, item.id)[1]
            return Done(f"🔮 {ch.name}'s {name} brings back a level {level} spell slot.")
        if item.magic is not None and (item.magic.consumable or item.key == gear.MISSILES):
            raise BotError(f"The {name} is for a fight: save it for one.")
        raise BotError(f"The {name} isn't something to use."
                       + (" Wear it with /item wear." if gear.kind_of(srd, item) else ""))


def _spend(srd: Srd, store, server: str, player: str, item: Item) -> None:
    store.update_character(server, player, lambda now: gear.remove(srd, now, item.id)[0])


def _heal(store, server: str, players: list[str], amount: int) -> str:
    """Heal them all and say so. Refused, with nothing changed, if nobody needs it."""
    hurt = [p for p in players if (c := store.character_of(server, p)).current_hp < c.max_hp]
    if not hurt:
        names = " and ".join(store.character_of(server, p).name for p in players)
        raise BotError(f"{names} {'is' if len(players) == 1 else 'are'} already at full HP.")
    said = []
    for p in hurt:
        was = store.character_of(server, p).current_hp
        now = store.update_character(server, p, lambda c: replace(c, current_hp=min(c.max_hp, c.current_hp + amount)))
        said.append(f"{now.name} regains {now.current_hp - was} HP.")
    return " ".join(said)


def _read(srd: Srd, store, server: str, player: str, party: dict | None, ch: Character, item: Item,
          target: str | None, rng: random.Random) -> Done:
    """A healing spell's scroll heals by its own numbers. Any other is used up, and the DM is told what was cast."""
    name, p = item_name(srd, item), spell_profile(srd, item.spell)
    if not on_spell_list(srd, ch, item.spell):
        kind = srd.cls(ch.class_index)["name"]
        raise BotError(f"{ch.name} can't read the {name}: it isn't on the {kind} spell list.")
    if p.index in NEEDS_THE_FALLEN:
        raise BotError(f"Nobody here needs {p.name}. The {name} stays in the pack.")
    heals = p.kind == "heal"
    if heals and (p.max_targets or 1) > 1:
        everyone = [q for q in (party or {}).get("members", [player])
                    if (c := store.character_of(server, q)) is not None and not c.dead
                    and (q == player or not fighting(store, server, q))]
        everyone.sort(key=lambda q: (c := store.character_of(server, q)).current_hp / c.max_hp)
        who = everyone[:p.max_targets]
    elif heals:
        who = [_patient(store, server, player, party, target) if target else player]
    if heals and all((c := store.character_of(server, q)).current_hp >= c.max_hp for q in who):
        raise BotError("Nobody there is hurt.")
    head, check = f"📜 {ch.name} reads a {name}.", scroll_check(srd, ch, item.spell)
    _spend(srd, store, server, player, item)
    if check is not None:
        ability, dc = check
        r = ability_check(srd, ch, ability, dc=dc, rng=rng)
        head += (f" It's above {ch.name}'s level: {ABILITY_NAMES[ability]} check {r.total} vs DC {dc}, "
                 + ("a success." if r.success else "a failure."))
        if not r.success:
            return Done(f"{head} The words fade and the scroll is gone.")
    if heals:
        ability = spell_ability(srd, ch, item.spell) or casting_ability(srd, ch)
        total = roll(parse(damage_dice(p, slot_level=p.level, character_level=ch.level)), rng).total
        return Done(f"{head} {_heal(store, server, who, total + (modifier(ch.ability_scores[ability]) if p.add_mod else 0))}")
    at = f" at {' '.join(target.split())[:80]}" if target else ""
    return Done(head, f"{head} They cast {p.name}{at}, outside a fight: narrate what it does.")
