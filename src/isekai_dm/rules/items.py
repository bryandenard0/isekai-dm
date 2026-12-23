"""The items this game has: every SRD 5.2.1 magic item the engine fully runs, and ordinary equipment. What each is
called, what it's worth and who can use it. What gear does to a character's numbers is in rules/gear.py."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from isekai_dm.rules.character import Character
from isekai_dm.rules.reskins import RESKINS, resolve_weapon
from isekai_dm.srd import Srd, load_srd, normalize

GP = 100                                                     # money is counted in copper pieces
UNITS = {"cp": 1, "sp": 10, "ep": 50, "gp": GP, "pp": 10 * GP}
RARITY_VALUE = {"Common": 100 * GP, "Uncommon": 400 * GP, "Rare": 4000 * GP}   # SRD: Magic Item Rarities and Values
SCROLL_VALUE = {0: 30 * GP, 1: 50 * GP, 2: 200 * GP, 3: 300 * GP}              # double what scribing one costs
RESISTANCE_TYPES = ("acid", "cold", "fire", "force", "lightning", "necrotic", "poison", "psychic", "radiant", "thunder")
SCROLL = "spell-scroll"
DIAMOND = "diamond"
SHIELD = "shield"


class ItemError(ValueError):
    """Why an item can't be used, worn, given or sold, in words for the player."""


@dataclass(frozen=True)
class MagicItem:
    key: str
    name: str
    rarity: str | None               # None: a scroll's comes from its spell, and a gem has none
    slot: str | None = None          # weapon, armor, shield, cloak, feet, hands, eyes, neck, ring, held
    line: str = ""
    attune: bool = False
    spellcaster: bool = False        # needs attunement by a spellcaster
    base: str | None = None          # "weapon", "armor": the ordinary thing it's made from
    consumable: bool = False
    srd: str = ""                    # its index in the SRD data, when that isn't the key


def _magic(key: str, name: str, rarity: str | None, slot: str | None, line: str, **kw) -> MagicItem:
    return MagicItem(key, name, rarity, slot, line, **{"srd": key, **kw})


CATALOGUE: dict[str, MagicItem] = {m.key: m for m in (
    _magic("weapon-1", "Weapon +1", "Uncommon", "weapon", "+1 to attack and damage rolls with this weapon.",
           base="weapon"),
    _magic("shield-1", "Shield +1", "Uncommon", "shield", "A Shield with 1 more AC than usual."),
    _magic("adamantine-armor", "Adamantine Armor", "Uncommon", "armor", "Critical Hits on you become normal hits.",
           base="armor"),
    _magic("cloak-of-protection", "Cloak of Protection", "Uncommon", "cloak", "+1 to AC and saving throws.",
           attune=True),
    _magic("stone-of-good-luck", "Stone of Good Luck", "Uncommon", None, "+1 to ability checks and saving throws.",
           attune=True, srd="stone-of-good-luck-(luckstone)"),
    _magic("bracers-of-archery", "Bracers of Archery", "Uncommon", "hands",
           "+2 damage with Longbows and Shortbows, and training in both.", attune=True),
    _magic("brooch-of-shielding", "Brooch of Shielding", "Uncommon", "neck",
           "Resistance to Force damage, and Magic Missile can't hurt you.", attune=True),
    _magic("periapt-of-wound-closure", "Periapt of Wound Closure", "Uncommon", "neck",
           "Death saves of 9 or lower become 10s, and Hit Point Dice heal double.", attune=True),
    _magic("pearl-of-power", "Pearl of Power", "Uncommon", None,
           "An action brings back one spell slot of level 3 or lower, once a Long Rest.", attune=True,
           spellcaster=True),
    _magic("wand-of-the-war-mage-1", "Wand of the War Mage +1", "Uncommon", "held",
           "+1 to spell attack rolls, which ignore Half Cover.", attune=True, spellcaster=True),
    _magic("wand-of-magic-missiles", "Wand of Magic Missiles", "Uncommon", None,
           "An action and 1 to 3 of its 7 charges cast Magic Missile at that level."),
    _magic("cloak-of-elvenkind", "Cloak of Elvenkind", "Uncommon", "cloak",
           "Advantage on Stealth checks, and you're harder to spot.", attune=True),
    _magic("boots-of-elvenkind", "Boots of Elvenkind", "Uncommon", "feet",
           "Your steps make no sound: Advantage on Stealth checks."),
    _magic("eyes-of-the-eagle", "Eyes of the Eagle", "Uncommon", "eyes",
           "Advantage on Perception checks that rely on sight."),
    _magic("weapon-2", "Weapon +2", "Rare", "weapon", "+2 to attack and damage rolls with this weapon.",
           base="weapon"),
    _magic("shield-2", "Shield +2", "Rare", "shield", "A Shield with 2 more AC than usual."),
    _magic("armor-1", "Armor +1", "Rare", "armor", "Armor with 1 more AC than usual.", base="armor"),
    _magic("vicious-weapon", "Vicious Weapon", "Rare", "weapon", "Every hit deals 2d6 extra damage.", base="weapon"),
    _magic("ring-of-protection", "Ring of Protection", "Rare", "ring", "+1 to AC and saving throws.", attune=True),
    _magic("ring-of-resistance", "Ring of Resistance", "Rare", "ring", "You take half damage of one type."),
    _magic("bracers-of-defense", "Bracers of Defense", "Rare", "hands", "+2 AC while you wear no armor or Shield.",
           attune=True),
    _magic("wand-of-the-war-mage-2", "Wand of the War Mage +2", "Rare", "held",
           "+2 to spell attack rolls, which ignore Half Cover.", attune=True, spellcaster=True),
    _magic("potion-of-healing", "Potion of Healing", "Common", None, "A Bonus Action: heals 2d4+2.", consumable=True),
    _magic("potion-of-healing-greater", "Potion of Greater Healing", "Uncommon", None,
           "A Bonus Action: heals 4d4+4.", consumable=True, srd="potions-of-healing"),
    _magic("potion-of-healing-superior", "Potion of Superior Healing", "Rare", None,
           "A Bonus Action: heals 8d4+8.", consumable=True, srd="potions-of-healing"),
    _magic("potion-of-resistance", "Potion of Resistance", "Uncommon", None,
           "A Bonus Action: half damage of one type for the fight.", consumable=True),
    _magic("potion-of-heroism", "Potion of Heroism", "Rare", None,
           "A Bonus Action: 10 Temporary Hit Points, and you're blessed for the fight.", consumable=True),
    _magic("potion-of-invisibility", "Potion of Invisibility", "Rare", None,
           "A Bonus Action: Invisible until you attack, deal damage or cast.", consumable=True),
    _magic(SCROLL, "Spell Scroll", None, None, "Cast its spell once without a slot, if it's on your class's list.",
           consumable=True),
    _magic(DIAMOND, "Diamond", None, None, "Worth 300 gp. Revivify uses one up.", srd=""),
)}

# The spells a scroll can hold: level 3 or lower, cast in a turn, and carried out by the engine from start to end.
SCROLL_SPELLS = (
    "acid-splash", "chill-touch", "eldritch-blast", "fire-bolt", "poison-spray", "ray-of-frost", "sacred-flame",
    "shocking-grasp", "sorcerous-burst", "spare-the-dying", "starry-wisp", "vicious-mockery",
    "bless", "burning-hands", "chromatic-orb", "command", "cure-wounds", "dissonant-whispers", "entangle",
    "guiding-bolt", "healing-word", "inflict-wounds", "magic-missile", "ray-of-sickness", "sleep", "thunderwave",
    "acid-arrow", "blindness-deafness", "hold-person", "invisibility", "mind-spike", "scorching-ray", "shatter",
    "spiritual-weapon",
    "call-lightning", "fear", "fireball", "hypnotic-pattern", "lightning-bolt", "mass-healing-word", "revivify", "slow",
    "spirit-guardians", "vampiric-touch")


@dataclass(frozen=True)
class Item:
    """One thing in a pack. `key` is a catalogue key, or an ordinary item's SRD index (or a reskin such as katana)."""
    id: str                          # unique in its pack
    key: str
    base: str | None = None          # what a magic weapon or armor is made from
    spell: str | None = None         # a scroll's spell
    damage: str | None = None        # the damage type a potion or ring resists
    spent: int = 0                   # charges used since the last Long Rest
    worn: bool = False               # worn, or a weapon in use
    attuned: bool = False
    prize: bool = False              # won in a tournament: never sold

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v or k in ("id", "key")}

    @classmethod
    def from_dict(cls, d: dict) -> Item:
        return cls(**d)

    @property
    def magic(self) -> MagicItem | None:
        return CATALOGUE.get(self.key)

    def like(self, other: Item) -> bool:
        """Whether the two are interchangeable, whoever holds them."""
        return {**self.to_dict(), "id": ""} == {**other.to_dict(), "id": ""}


def scroll_spells(srd: Srd) -> list[str]:
    return [srd.spell(s)["index"] for s in SCROLL_SPELLS]


def _is_weapon(srd: Srd, key: str) -> bool:
    """Asked of every item in a pack, so it never goes through resolve_weapon's search for a near miss."""
    return normalize(key) in RESKINS or "weapons" in categories(srd.equipment(key))


def _base_name(srd: Srd, base: str) -> str:
    if _is_weapon(srd, base):
        return resolve_weapon(srd, base).display_name.split(" (")[0]
    return srd.equipment(base)["name"]


def item_name(srd: Srd, item: Item) -> str:
    m = item.magic
    if m is None:
        return _base_name(srd, item.key)
    if m.key == SCROLL:
        return f"Spell Scroll of {srd.spell(item.spell)['name']}"
    if item.damage:
        kind, _ = m.name.split(" of ")
        return f"{kind} of {item.damage.title()} Resistance"
    if item.base:
        base = _base_name(srd, item.base)
        words = {"vicious-weapon": f"Vicious {base}", "adamantine-armor": f"Adamantine {base}"}
        return words.get(m.key) or f"{base} +{plus(item)}"
    return m.name


def plus(item: Item) -> int:
    """The +1 or +2 of a magic weapon, armor, Shield or Wand of the War Mage; 0 for anything else."""
    head, _, n = item.key.rpartition("-")
    return int(n) if item.magic and n.isdigit() and head else 0


def rarity(item: Item) -> str | None:
    if item.key == SCROLL:
        return "Common" if load_srd().spell(item.spell)["level"] <= 1 else "Uncommon"
    return item.magic.rarity if item.magic else None


def _cost(srd: Srd, index: str) -> int:
    try:
        record = srd.equipment(resolve_weapon(srd, index).rules_index)
    except KeyError:
        record = srd.equipment(index)
    cost = record.get("cost")
    return int(cost["quantity"] * UNITS[cost["unit"]]) if cost else 0


def value(srd: Srd, item: Item) -> int:
    """What it's worth, in copper: the SRD's price for equipment, or its value by rarity for a magic item."""
    m = item.magic
    if m is None or m.key == "potion-of-healing":
        return _cost(srd, item.key)
    if m.key == DIAMOND:
        return 300 * GP
    if m.key == SCROLL:
        return SCROLL_VALUE[srd.spell(item.spell)["level"]]
    worth = RARITY_VALUE[m.rarity] // (2 if m.consumable else 1)
    base = item.base or (SHIELD if m.slot == "shield" else None)
    return worth + (_cost(srd, base) if base else 0)


def sale_price(srd: Srd, item: Item) -> int:
    """What a shop pays: half, or a gem's full value."""
    if item.prize:
        raise ItemError(f"The {item_name(srd, item)} is a tournament prize: no shop will buy it.")
    worth = value(srd, item)
    paid = worth if item.key == DIAMOND else worth // 2
    if paid <= 0:
        raise ItemError(f"The {item_name(srd, item)} is worth nothing to a shop.")
    return paid


def coins(copper: int) -> str:
    """1250 -> "12 gp 5 sp"."""
    gold, rest = divmod(copper, GP)
    silver, bits = divmod(rest, UNITS["sp"])
    said = [f"{n:,} {unit}" for n, unit in ((gold, "gp"), (silver, "sp"), (bits, "cp")) if n]
    return " ".join(said) or "0 gp"


# --- who can use it ------------------------------------------------------------------------------------
def categories(record: dict) -> set[str]:
    return {c["index"] for c in record.get("equipment_categories", [])}


def trained(srd: Srd, ch: Character, armor: str) -> bool:
    """Whether the character is trained with this armor, or with Shields."""
    has = {p["index"] for p in srd.cls(ch.class_index).get("proficiencies", [])}
    if armor == SHIELD:
        return "shields" in has
    if "all-armor" in has:
        return True
    has |= {"protector": {"heavy-armor"}, "warden": {"medium-armor"}}.get(ch.order, set())
    return bool(categories(srd.equipment(armor)) & has)


def on_spell_list(srd: Srd, ch: Character, spell: str) -> bool:
    from isekai_dm.rules.spellcasting import always_prepared, casting_ability
    if casting_ability(srd, ch) is None:
        return False
    record = srd.spell(spell)
    return any(c["index"] == ch.class_index for c in record["classes"]) or record["index"] in always_prepared(srd, ch)


def kind_of(srd: Srd, item: Item) -> str | None:
    """The slot an item takes: a catalogue slot, or "weapon", "armor" or "shield" for ordinary gear."""
    if item.magic:
        return item.magic.slot
    if item.key == SHIELD:
        return "shield"
    if _is_weapon(srd, item.key):
        return "weapon"
    return "armor" if "armor" in categories(srd.equipment(item.key)) else None


def usable_by(srd: Srd, ch: Character, item: Item) -> bool:
    from isekai_dm.rules.gear import bow_bonus
    from isekai_dm.rules.resolve import _is_proficient
    from isekai_dm.rules.spellcasting import casting_ability
    kind, made_of = kind_of(srd, item), item.base or item.key
    if kind == "weapon":
        index = resolve_weapon(srd, made_of).rules_index
        return _is_proficient(ch, srd.equipment(index)) or bow_bonus(ch, index)
    if kind == "armor":
        return trained(srd, ch, made_of)
    if kind == "shield":
        return trained(srd, ch, SHIELD)
    if item.key == SCROLL:
        return on_spell_list(srd, ch, item.spell)
    return not (item.magic and item.magic.spellcaster) or casting_ability(srd, ch) is not None
