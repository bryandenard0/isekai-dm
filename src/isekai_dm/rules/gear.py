"""A character's pack: putting gear on, attuning to it, and the bonuses it gives. `Character.armor`, `shield` and
`weapons` always match what's worn, so the rest of the rules read them as before."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.rules.items import SHIELD, Item, ItemError, item_name, kind_of, plus, usable_by
from isekai_dm.rules.reskins import base_weapon, resolve_weapon
from isekai_dm.srd import Srd, normalize

MAX_ATTUNED = 3
RINGS = 2
CLOAK, RING, STONE = "cloak-of-protection", "ring-of-protection", "stone-of-good-luck"
ELVEN_CLOAK, ELVEN_BOOTS, EAGLE_EYES = "cloak-of-elvenkind", "boots-of-elvenkind", "eyes-of-the-eagle"
ARCHERY, DEFENSE = "bracers-of-archery", "bracers-of-defense"
BROOCH, PERIAPT, ADAMANTINE = "brooch-of-shielding", "periapt-of-wound-closure", "adamantine-armor"
WAR_MAGE = "wand-of-the-war-mage"
MISSILES, PEARL = "wand-of-magic-missiles", "pearl-of-power"
CHARGES = 7                          # in a Wand of Magic Missiles
PEARL_MOST = 3                       # the highest slot level a pearl brings back
USUAL_RECHARGE = 4                   # the average of 1d6+1
BOWS = ("longbow", "shortbow")
MAGIC_WEAPON = "Magic weapon"
ONE_AT_A_TIME = ("armor", "shield", "cloak", "feet", "hands", "eyes", "neck", "held")
SLOW_ARMOR_FT = 10


# --- what's in the pack --------------------------------------------------------------------------------
def _packed(ch: Character) -> list[Item]:
    return [Item.from_dict(d) for d in ch.pack or ()]


def items_of(srd: Srd, ch: Character) -> list[Item]:
    """Everything carried. A character from before packs has the gear on their sheet, worn."""
    if ch.pack is not None:
        return _packed(ch)
    keys = [*([ch.armor] if ch.armor else []), *([SHIELD] if ch.shield else []), *(normalize(w) for w in ch.weapons)]
    return [Item(f"i{n}", key, worn=True) for n, key in enumerate(keys, 1)]


def find(srd: Srd, ch: Character, item_id: str) -> Item:
    item = next((i for i in items_of(srd, ch) if i.id == item_id), None)
    if item is None:
        raise ItemError(f"{ch.name} doesn't have that any more.")
    return item


def with_items(srd: Srd, ch: Character, items: list[Item]) -> Character:
    """The character with this pack, and the sheet's armor, Shield and weapons to match."""
    kinds = {i.id: kind_of(srd, i) for i in items if i.worn}
    worn = [i for i in items if i.worn]
    armor = next((i.base or i.key for i in worn if kinds[i.id] == "armor"), None)
    weapons = tuple(item_name(srd, i) for i in worn if kinds[i.id] == "weapon")
    if [normalize(w) for w in weapons] == [normalize(w) for w in ch.weapons]:
        weapons = ch.weapons
    pact = ch.pact_weapon
    if pact and weapons and normalize(pact) not in {normalize(w) for w in weapons}:
        pact = weapons[0]                        # the pact goes to the weapon still in hand
    focus = ch.focus if any(i.id == ch.focus for i in items) else None
    return replace(ch, pack=tuple(i.to_dict() for i in items), armor=armor, weapons=weapons, pact_weapon=pact,
                   focus=focus, shield=any(kinds[i.id] == "shield" for i in worn))


def swap(srd: Srd, ch: Character, new: Item) -> Character:
    """The pack with this version of an item in place of the old one."""
    return with_items(srd, ch, [new if i.id == new.id else i for i in items_of(srd, ch)])


def add(srd: Srd, ch: Character, item: Item) -> Character:
    items = items_of(srd, ch)
    n = 1 + max((int(i.id[1:]) for i in items), default=0)
    return with_items(srd, ch, [*items, replace(item, id=f"i{n}", worn=False, attuned=False)])


def remove(srd: Srd, ch: Character, item_id: str) -> tuple[Character, Item]:
    """Take an item out of the pack. Leaving its owner ends attunement."""
    item = find(srd, ch, item_id)
    left = [i for i in items_of(srd, ch) if i.id != item_id]
    _check_hands(srd, ch, item)
    return with_items(srd, ch, left), replace(item, worn=False, attuned=False)


# --- wearing and attuning ------------------------------------------------------------------------------
def _two_handed(srd: Srd, item: Item) -> bool:
    record = srd.equipment(resolve_weapon(srd, item.base or item.key).rules_index)
    return any(p["index"] == "two-handed" for p in record.get("properties", []))


def _check_hands(srd: Srd, ch: Character, going: Item) -> None:
    """Refuse to put away the last weapon that leaves a hand free for the Shield, if a two-handed one stays ready."""
    if not (ch.shield and going.worn and kind_of(srd, going) == "weapon") or _two_handed(srd, going):
        return
    rest = [i for i in items_of(srd, ch) if i.worn and i.id != going.id and kind_of(srd, i) == "weapon"]
    if rest and all(_two_handed(srd, i) for i in rest):
        raise ItemError(f"{_names(srd, rest)} needs two hands, and a Shield takes one. Take the Shield off first.")


def wear(srd: Srd, ch: Character, item_id: str) -> Character:
    """Put it on, or take it in hand. Whatever was in the same place comes off."""
    item, items = find(srd, ch, item_id), items_of(srd, ch)
    kind, name = kind_of(srd, item), item_name(srd, item)
    if kind is None:
        raise ItemError(f"The {name} isn't something you wear or hold ready.")
    if item.worn:
        raise ItemError(f"{ch.name} is already using the {name}.")
    if kind in ("armor", "shield") and not usable_by(srd, ch, item):
        raise ItemError(f"{ch.name} isn't trained with {'Shields' if kind == 'shield' else f'the {name}'}.")
    worn = [i for i in items if i.worn]
    if kind == "ring":
        rings = [i for i in worn if kind_of(srd, i) == "ring"]
        if len(rings) >= RINGS:
            raise ItemError(f"{ch.name} already wears two rings: {_names(srd, rings)}. Take one off first.")
    if kind in ("weapon", "shield"):
        held = [i for i in worn if kind_of(srd, i) == "weapon"] + ([item] if kind == "weapon" else [])
        shield = kind == "shield" or ch.shield
        if shield and held and all(_two_handed(srd, i) for i in held):
            raise ItemError(f"{_names(srd, held)} needs two hands, and a Shield takes one.")
    off = {i.id for i in worn if kind in ONE_AT_A_TIME and kind_of(srd, i) == kind}
    return with_items(srd, ch, [replace(i, worn=True) if i.id == item_id else
                                replace(i, worn=False) if i.id in off else i for i in items])


def take_off(srd: Srd, ch: Character, item_id: str) -> Character:
    item = find(srd, ch, item_id)
    if not item.worn:
        raise ItemError(f"{ch.name} isn't using the {item_name(srd, item)}.")
    _check_hands(srd, ch, item)
    return swap(srd, ch, replace(item, worn=False))


def _names(srd: Srd, items: list[Item]) -> str:
    return ", ".join(item_name(srd, i) for i in items)


def _check_attune(srd: Srd, ch: Character, item: Item) -> None:
    name = item_name(srd, item)
    if item.magic is None or not item.magic.attune:
        raise ItemError(f"The {name} needs no attunement.")
    if not usable_by(srd, ch, item):
        raise ItemError(f"Only a spellcaster can attune to the {name}.")
    bound = [i for i in items_of(srd, ch) if i.attuned]
    if any(i.key == item.key for i in bound):
        raise ItemError(f"{ch.name} can't attune to two of the same item.")
    if len(bound) >= MAX_ATTUNED:
        raise ItemError(f"{ch.name} is attuned to three items already: {_names(srd, bound)}. Let one go first.")


def set_focus(srd: Srd, ch: Character, item_id: str) -> Character:
    """Choose the item to attune to at the next rest, or, if already attuned, the one to let go."""
    item = find(srd, ch, item_id)
    if not item.attuned:
        _check_attune(srd, ch, item)
    return replace(with_items(srd, ch, items_of(srd, ch)), focus=item_id)


def finish_focus(srd: Srd, ch: Character) -> tuple[Character, str | None]:
    """A rest ends: the one change of attunement chosen for it happens. Returns the line that says so."""
    item = next((i for i in items_of(srd, ch) if i.id == ch.focus), None)
    if item is None:
        return ch, None
    ch, name = replace(ch, focus=None), item_name(srd, item)
    if item.attuned:
        return swap(srd, ch, replace(item, attuned=False)), f"{ch.name} is no longer attuned to the {name}."
    try:
        _check_attune(srd, ch, item)
    except ItemError as e:
        return ch, str(e)
    return swap(srd, ch, replace(item, attuned=True)), f"✨ {ch.name} is attuned to the {name}."


def use_pearl(srd: Srd, ch: Character, item_id: str) -> tuple[Character, int]:
    """The Pearl of Power brings back the highest spent spell slot it can: (the character, the slot's level)."""
    item = find(srd, ch, item_id)
    name = item_name(srd, item)
    if not item.attuned:
        raise ItemError(f"{ch.name} isn't attuned to the {name}.")
    if item.spent:
        raise ItemError(f"The {name} is spent until a Long Rest.")
    level = max((n for n, spent in ch.slots_expended.items() if spent and n <= PEARL_MOST), default=None)
    if level is None:
        raise ItemError(f"{ch.name} has no spent spell slot of level {PEARL_MOST} or lower.")
    slots = {**ch.slots_expended, level: ch.slots_expended[level] - 1}
    ch = replace(ch, slots_expended={k: v for k, v in slots.items() if v})
    return swap(srd, ch, replace(item, spent=1)), level


def recharge(srd: Srd, ch: Character, rng: Rng | None = None) -> tuple[Character, list[str]]:
    """A Long Rest gives wands back 1d6+1 charges (the average without dice) and makes pearls ready again."""
    said = []
    for item in items_of(srd, ch):
        if not item.spent:
            continue
        back = item.spent if item.key == PEARL else 1 + rng.randint(1, 6) if rng else USUAL_RECHARGE
        new = replace(item, spent=max(0, item.spent - back))
        ch = swap(srd, ch, new)
        said.append(f"The {item_name(srd, item)} is ready again." if item.key == PEARL else
                    f"The {item_name(srd, item)} has {CHARGES - new.spent} of {CHARGES} charges.")
    return ch, said


# --- what the gear gives -------------------------------------------------------------------------------
def _working(ch: Character) -> list[Item]:
    return [i for i in _packed(ch) if i.magic and (i.worn or i.magic.slot is None)
            and (i.attuned or not i.magic.attune)]


def active(ch: Character | None) -> frozenset[str]:
    """The magic items at work: worn if they can be, and attuned if they need it."""
    return frozenset(i.key for i in _working(ch)) if ch is not None and ch.pack else frozenset()


def protection(ch: Character) -> tuple[tuple[str, int], ...]:
    """The bonuses to Armor Class."""
    on = active(ch)
    return tuple((name, 1) for key, name in ((CLOAK, "Cloak of Protection"), (RING, "Ring of Protection")) if key in on)


def luck(ch: Character) -> tuple[tuple[str, int], ...]:
    """The bonus to every ability check."""
    return (("Stone of Good Luck", 1),) if STONE in active(ch) else ()


def save_parts(ch: Character) -> tuple[tuple[str, int], ...]:
    return protection(ch) + luck(ch)


def armor_bonus(ch: Character) -> int:
    """What magic adds to the Armor Class of the armor and Shield themselves, and everything else worn."""
    on = _working(ch) if ch.pack else []
    n = sum(plus(i) for i in on if i.magic.slot in ("armor", "shield"))
    if DEFENSE in active(ch) and ch.armor is None and not ch.shield:
        n += 2
    return n + sum(v for _, v in protection(ch))


def resistances(ch: Character) -> frozenset[str]:
    on = _working(ch) if ch.pack else []
    return frozenset(i.damage for i in on if i.key == "ring-of-resistance") | (
        frozenset({"force"}) if BROOCH in active(ch) else frozenset())


def spell_attack_bonus(ch: Character) -> int:
    on = _working(ch) if ch.pack else []
    return max((plus(i) for i in on if i.key.startswith(WAR_MAGE)), default=0)


def slowed(srd: Srd, ch: Character) -> int:
    """Feet of Speed lost to armor that is too heavy for its wearer."""
    needs = srd.equipment(ch.armor).get("str_minimum") or 0 if ch.armor else 0
    return SLOW_ARMOR_FT if ch.ability_scores["str"] < needs else 0


def check_edge(srd: Srd, ch: Character, skill: str | None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """What in this gear gives Advantage, and what gives Disadvantage, on a check with this skill."""
    on = active(ch)
    if skill == "perception":
        return (("Eyes of the Eagle",) if EAGLE_EYES in on else ()), ()
    if skill != "stealth":
        return (), ()
    helps = tuple(n for k, n in ((ELVEN_CLOAK, "Cloak of Elvenkind"), (ELVEN_BOOTS, "Boots of Elvenkind")) if k in on)
    noisy = ch.armor is not None and srd.equipment(ch.armor).get("stealth_disadvantage")
    return helps, ((srd.equipment(ch.armor)["name"],) if noisy else ())


# --- weapons -------------------------------------------------------------------------------------------
def wielded(srd: Srd, ch: Character, weapon: str) -> Item | None:
    """The weapon in hand by this name, for its bonus. A plain name also finds the magic one, if that's all they hold."""
    if not ch.pack:
        return None
    held = [i for i in _packed(ch) if i.worn and kind_of(srd, i) == "weapon"]
    want = normalize(weapon)
    exact = next((i for i in held if normalize(item_name(srd, i)) == want), None)
    if exact is not None or normalize(base_weapon(weapon)) != want:
        return exact
    return next((i for i in held if normalize(base_weapon(item_name(srd, i))) == want), None)


def weapon_in_hand(srd: Srd, ch: Character, weapon: str) -> str | None:
    """What the sheet calls the weapon the player named, or None if they don't hold it."""
    item = wielded(srd, ch, weapon)
    return item_name(srd, item) if item else next((w for w in ch.weapons if normalize(w) == normalize(weapon)), None)


def bow_bonus(ch: Character, weapon_index: str) -> bool:
    return weapon_index in BOWS and ARCHERY in active(ch)
