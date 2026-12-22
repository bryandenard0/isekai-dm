"""Starting kits and suggested ability scores for the White Void: one suggested kit per class (armor, weapons,
level-1 class options and spells), explained by the goddess and built by the rules engine."""
from __future__ import annotations

from dataclasses import dataclass, field

from isekai_dm.rules.abilities import ABILITIES
from isekai_dm.rules.character import Character, _class_skill_choice, build_character
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.spellcasting import casting_ability, choose_spells
from isekai_dm.srd import Srd

_ORDER = ("str", "dex", "con", "int", "wis", "cha")


def _scores(*values: int) -> dict[str, int]:
    return dict(zip(_ORDER, values, strict=True))


ARRANGEMENTS: dict[str, dict[str, int]] = {
    "Barbarian": _scores(15, 13, 14, 8, 12, 10),
    "Bard": _scores(8, 14, 13, 10, 12, 15),
    "Cleric": _scores(13, 10, 14, 8, 15, 12),
    "Druid": _scores(8, 13, 14, 12, 15, 10),
    "Fighter": _scores(15, 13, 14, 8, 12, 10),
    "Iaijutsu Practitioner": _scores(10, 15, 13, 8, 12, 14),
    "Monk": _scores(12, 15, 13, 10, 14, 8),
    "Paladin": _scores(15, 10, 13, 8, 12, 14),
    "Pugilist": _scores(15, 13, 14, 8, 12, 10),
    "Ranger": _scores(12, 15, 13, 10, 14, 8),
    "Rogue": _scores(10, 15, 14, 12, 13, 8),
    "Sorcerer": _scores(8, 13, 14, 10, 12, 15),
    "Warlock": _scores(8, 13, 14, 10, 12, 15),
    "Wizard": _scores(8, 14, 13, 15, 12, 10),
}

# Rogue Expertise goes to the first two of these the character is trained in.
EXPERTISE_PREFERENCE = ("stealth", "perception", "sleight-of-hand", "acrobatics", "deception", "investigation",
                        "insight", "persuasion", "athletics", "intimidation", "performance")


@dataclass(frozen=True)
class Kit:
    armor: str | None = None
    shield: bool = False
    weapons: tuple[str, ...] = ()
    options: dict = field(default_factory=dict)     # passed to choose_class_options
    expertise: int = 0                               # Rogue: picked from EXPERTISE_PREFERENCE
    cantrips: tuple[str, ...] = ()
    prepared: tuple[str, ...] = ()
    spellbook: tuple[str, ...] = ()


KITS: dict[str, Kit] = {
    "Barbarian": Kit(weapons=("Nodachi", "Handaxe"), options={"weapon_masteries": ["Nodachi", "Handaxe"]}),
    "Bard": Kit(armor="leather-armor", weapons=("Kunai",), cantrips=("Vicious Mockery", "Light"),
                prepared=("Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray")),
    "Cleric": Kit(armor="chain-shirt", shield=True, options={"order": "Protector"},
                  cantrips=("Sacred Flame", "Guidance", "Spare the Dying"),
                  prepared=("Bless", "Cure Wounds", "Guiding Bolt", "Healing Word")),
    "Druid": Kit(armor="leather-armor", shield=True, options={"order": "Magician"},
                 cantrips=("Produce Flame", "Shillelagh", "Guidance"),
                 prepared=("Cure Wounds", "Healing Word", "Entangle", "Faerie Fire")),
    "Fighter": Kit(armor="chain-mail", shield=True, weapons=("Katana",),
                   options={"fighting_style": "Defense", "weapon_masteries": ["Katana", "greatsword", "longbow"]}),
    "Iaijutsu Practitioner": Kit(armor="leather-armor", weapons=("Iai Blade",)),
    "Monk": Kit(weapons=("Kunai",)),
    "Paladin": Kit(armor="chain-mail", shield=True, weapons=("Katana",),
                   options={"weapon_masteries": ["Katana", "javelin"]}, prepared=("Bless", "Cure Wounds")),
    "Pugilist": Kit(weapons=("Club", "Handaxe")),
    "Ranger": Kit(armor="leather-armor", weapons=("Yumi",), options={"weapon_masteries": ["Yumi", "shortsword"]},
                  prepared=("Cure Wounds", "Ensnaring Strike")),
    "Rogue": Kit(armor="leather-armor", weapons=("Katana", "Kunai"), options={"weapon_masteries": ["Kunai", "shortbow"]},
                 expertise=2),
    "Sorcerer": Kit(cantrips=("Fire Bolt", "Sorcerous Burst", "Light", "Mage Hand"),
                    prepared=("Magic Missile", "Shield")),
    "Warlock": Kit(armor="leather-armor", weapons=("Katana",),
                   options={"invocations": ["Pact of the Blade"], "pact_weapon": "Katana"},
                   cantrips=("Eldritch Blast", "Chill Touch"), prepared=("Hex", "Charm Person")),
    "Wizard": Kit(cantrips=("Fire Bolt", "Light", "Mage Hand"),
                  prepared=("Magic Missile", "Burning Hands", "Shield", "Sleep"),
                  spellbook=("Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor")),
}


def suggested_increase(srd: Srd, background: str, scores: dict[str, int]) -> dict[str, int]:
    """+2 to the highest of the background's three abilities and +1 to the next; ties in SRD ability order."""
    allowed = [a["index"] for a in srd.background(background)["ability_scores"]]
    ranked = sorted(allowed, key=lambda a: (-scores[a], ABILITIES.index(a)))
    return {ranked[0]: 2, ranked[1]: 1}


def class_skill_options(srd: Srd, cls: str, background: str) -> tuple[int, list[str], set[str]]:
    """How many class skills to pick, the class's options (skill indexes), and the background's skills."""
    count, options = _class_skill_choice(srd.cls(cls))
    known = {p["index"].removeprefix("skill-") for p in srd.background(background)["proficiencies"]
             if p["index"].startswith("skill-")}
    return count, options, known


def build_from_choices(srd: Srd, name: str, *, cls: str, background: str, species: str, scores: dict[str, int],
                       increase: dict[str, int], skills: list[str]) -> Character:
    """The level-1 character the void's choices describe, built and checked by the rules engine."""
    kit = KITS[srd.cls(cls)["name"]]
    ch = build_character(srd, name=name, class_name=cls, species_name=species, background_name=background,
                         scores=scores, background_increase=increase, class_skills=list(skills),
                         armor=kit.armor, shield=kit.shield, weapons=kit.weapons)
    options = dict(kit.options)
    if kit.expertise:
        options["expertise"] = [s for s in EXPERTISE_PREFERENCE if s in ch.skill_proficiencies][:kit.expertise]
    if options:
        ch = choose_class_options(srd, ch, **options)
    if casting_ability(srd, ch):
        ch = choose_spells(srd, ch, cantrips=list(kit.cantrips), prepared=list(kit.prepared),
                           spellbook=list(kit.spellbook) or None)
    return ch
