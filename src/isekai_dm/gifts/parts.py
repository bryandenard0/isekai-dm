"""The vetted parts every Gift is assembled from, with power costs and rank budgets.

Power = effect magnitude cost + trigger cost + theme cost, checked at level 1. Each rank has a budget, and its
drawbacks rise with it, so a higher rank is a trade-off, not an upgrade. Every mechanic is real 5e (2024)."""
from __future__ import annotations

from dataclasses import dataclass

RANKS = ("C", "B", "A", "S")
RANK_ODDS = {"C": 50, "B": 30, "A": 15, "S": 5}
BUDGETS = {"C": (2, 3), "B": (4, 5), "A": (6, 7), "S": (8, 9)}
QUOTAS = {"C": 500, "B": 300, "A": 150, "S": 50}
RANK_WORDS = {"C": "a small edge", "B": "a useful trick", "A": "a signature power", "S": "story-defining"}
STORY_HEAT = "Some factions hunt S-rank holders."
MAX_GIFT_EXHAUSTION = 5  # a Gift never pushes Exhaustion to 6 (death)


@dataclass(frozen=True)
class Effect:
    key: str
    kind: str                                   # what the engine does with it
    when: frozenset[str]                        # the trigger moments it accepts
    magnitudes: tuple[tuple[str, int], ...]     # (value, power cost), magnitude 1 first
    grows: str                                  # "dice" | "uses" | "bonus": how it grows at levels 3 and 5
    words: tuple[str, ...]                      # name words
    text: str                                   # what it does; {value} and {type} filled in


@dataclass(frozen=True)
class Trigger:
    key: str
    when: str      # "hit" | "hurt" | "attacked" | "bonus" | "zero" | "always"
    uses: str      # "long" (1/Long Rest) | "short" (1/Short Rest) | "pb" (Proficiency Bonus per Long Rest) | "always"
    cost: int
    text: str


@dataclass(frozen=True)
class Theme:
    key: str
    damage: str      # the Gift's damage type
    opposite: str    # the damage type it is weak against (B drawbacks, S Vulnerability)
    weak_save: str   # the save ability a B drawback can weaken
    cost: int
    words: tuple[str, ...]


@dataclass(frozen=True)
class Drawback:
    key: str
    rank: str
    text: str                       # {opposite} and {ability} filled in from the theme
    lessened: str | None = None     # after the Gift quest (A and S only)
    conditions: frozenset[str] = frozenset()  # conditions it can impose
    heat: bool = False              # S: story heat


@dataclass(frozen=True)
class Sample:
    """One of the design doc's example Gifts, hand-placed in the library."""
    name: str
    rank: str
    effect: str
    magnitude: int
    trigger: str
    theme: str
    drawback: str
    flavor: str


def _effects(*items: Effect) -> dict[str, Effect]:
    return {e.key: e for e in items}


EFFECTS = _effects(
    Effect("bonus-damage", "damage", frozenset({"hit"}),
           (("1d6", 1), ("2d6", 2), ("3d6", 3), ("4d6", 5), ("5d6", 6)), "dice",
           ("Veins", "Fang", "Brand", "Edge", "Bite"), "+{value} {type} damage to the hit"),
    Effect("riposte", "riposte", frozenset({"hurt"}),
           (("1d6", 1), ("2d6", 2), ("3d6", 3), ("4d6", 4), ("5d6", 6)), "dice",
           ("Thorns", "Rebuke", "Backlash", "Spite"), "{value} {type} damage to the attacker, if within 5 ft"),
    Effect("reduce", "reduce", frozenset({"hurt"}),
           (("1d10", 1), ("2d10", 2), ("3d10", 3), ("4d10", 5)), "dice",
           ("Skin", "Mantle", "Shell", "Hide"), "reduce the hit's damage by {value}"),
    Effect("ward", "ward", frozenset({"attacked"}),
           (("+2 AC against the attack", 2), ("+5 AC against the attack", 3), ("the attack misses", 5)), "uses",
           ("Eye", "Veil", "Ward", "Mirror"), "{value}"),
    Effect("temp-hp", "temp-hp", frozenset({"bonus"}),
           (("1d8", 1), ("2d8", 2), ("3d8", 3), ("4d8", 4), ("6d8", 6)), "dice",
           ("Aegis", "Bulwark", "Shroud", "Coat"), "gain {value} + your Proficiency Bonus Temporary HP"),
    Effect("heal", "heal", frozenset({"bonus"}),
           (("1d8", 1), ("2d8", 2), ("3d8", 3), ("4d8", 5), ("6d8", 6)), "dice",
           ("Bloom", "Mending", "Pulse", "Spring"), "regain {value} + your Proficiency Bonus HP"),
    Effect("move", "move", frozenset({"bonus"}),
           (("+10 ft speed", 1), ("Dash", 2), ("Dash and Disengage", 3)), "uses",
           ("Step", "Stride", "Wings", "Flicker"), "{value} this turn"),
    Effect("survive", "survive", frozenset({"zero"}),
           (("1 HP", 3), ("1 HP and Temporary HP equal to your level", 4)), "uses",
           ("Heartbeat", "Ember-Heart", "Will", "Second Wind"), "drop to {value} instead of 0"),
    Effect("sense", "sense", frozenset({"always"}),
           (("Survival", 1), ("Perception", 2), ("Perception and Investigation", 3)), "bonus",
           ("Nose", "Ear", "Sight", "Instinct"), "Advantage on {value} checks"),
)

TRIGGERS = {t.key: t for t in (
    Trigger("hit-long", "hit", "long", 1, "When you hit with an attack, once per Long Rest"),
    Trigger("hit-short", "hit", "short", 2, "When you hit with an attack, once per Short Rest"),
    Trigger("hit-pb", "hit", "pb", 2, "When you hit with an attack, Proficiency Bonus times per Long Rest"),
    Trigger("hurt-long", "hurt", "long", 1, "As a Reaction when an attack hits you, once per Long Rest"),
    Trigger("hurt-pb", "hurt", "pb", 2, "As a Reaction when an attack hits you, Proficiency Bonus times per Long Rest"),
    Trigger("attacked-long", "attacked", "long", 2,
            "As a Reaction when an attack would hit you, once per Long Rest"),
    Trigger("attacked-pb", "attacked", "pb", 3,
            "As a Reaction when an attack would hit you, Proficiency Bonus times per Long Rest"),
    Trigger("bonus-long", "bonus", "long", 1, "As a Bonus Action, once per Long Rest"),
    Trigger("bonus-short", "bonus", "short", 2, "As a Bonus Action, once per Short Rest"),
    Trigger("bonus-pb", "bonus", "pb", 2, "As a Bonus Action, Proficiency Bonus times per Long Rest"),
    Trigger("zero-long", "zero", "long", 3, "When you drop to 0 HP but aren't killed outright, once per Long Rest"),
    Trigger("always", "always", "always", 1, "Always on"),
)}


def _theme(key, damage, opposite, weak_save, words, cost=0) -> Theme:
    return Theme(key, damage, opposite, weak_save, cost, tuple(words))


THEMES = {t.key: t for t in (
    _theme("ember", "fire", "cold", "con", ("Ember", "Cinder", "Kiln", "Pyre")),
    _theme("frost", "cold", "fire", "dex", ("Frost", "Rime", "Winter", "Hoarfrost")),
    _theme("shadow", "necrotic", "radiant", "wis", ("Shadow", "Umbral", "Gloam", "Shade")),
    _theme("blood", "necrotic", "radiant", "con", ("Blood", "Crimson", "Vein", "Sanguine")),
    _theme("wind", "thunder", "lightning", "str", ("Wind", "Gale", "Zephyr", "Squall")),
    _theme("stone", "bludgeoning", "thunder", "dex", ("Stone", "Granite", "Basalt", "Boulder")),
    _theme("storm", "lightning", "thunder", "dex", ("Storm", "Tempest", "Thunderhead", "Bolt")),
    _theme("venom", "poison", "acid", "con", ("Venom", "Viper", "Asp", "Nightshade")),
    _theme("dawn", "radiant", "necrotic", "cha", ("Dawn", "Sunrise", "Aurora", "Daybreak")),
    _theme("void", "force", "psychic", "int", ("Void", "Hollow", "Abyss", "Null"), cost=1),
    _theme("mind", "psychic", "force", "wis", ("Mind", "Dream", "Echo", "Whisper"), cost=1),
    _theme("tide", "cold", "lightning", "str", ("Tide", "Stillwater", "Undertow", "Riptide")),
    _theme("thorn", "piercing", "fire", "dex", ("Thorn", "Bramble", "Briar", "Thistle")),
    _theme("iron", "slashing", "lightning", "dex", ("Iron", "Steel", "Anvil", "Forge")),
    _theme("bone", "necrotic", "radiant", "wis", ("Bone", "Marrow", "Ossuary", "Skull")),
    _theme("hound", "piercing", "thunder", "wis", ("Hound", "Wolf", "Jackal", "Hunter")),
    _theme("ash", "fire", "cold", "cha", ("Ash", "Soot", "Smolder", "Char")),
    _theme("moon", "radiant", "necrotic", "wis", ("Moon", "Lunar", "Crescent", "Silver")),
    _theme("mire", "acid", "poison", "str", ("Mire", "Bog", "Fen", "Morass")),
    _theme("glass", "slashing", "thunder", "con", ("Glass", "Shard", "Prism", "Crystal")),
    _theme("bell", "thunder", "lightning", "wis", ("Bell", "Chime", "Toll", "Peal")),
    _theme("spark", "lightning", "acid", "dex", ("Spark", "Static", "Flash", "Arc")),
    _theme("dusk", "necrotic", "radiant", "cha", ("Dusk", "Twilight", "Evenfall", "Gloaming")),
    _theme("star", "radiant", "necrotic", "int", ("Star", "Comet", "Astral", "Meteor")),
)}

DRAWBACKS = {d.key: d for d in (
    Drawback("next-check", "C", "After a use, your next ability check has Disadvantage."),
    Drawback("next-attack", "C", "After a use, your next attack roll has Disadvantage."),
    Drawback("no-hide", "C", "After a use, you glow faintly and can't Hide until the end of your next turn."),
    Drawback("slowed", "C", "After a use, your speed drops by 10 ft until the end of your next turn."),
    Drawback("weak-type", "B", "Disadvantage on saving throws against {opposite} damage."),
    Drawback("weak-ability", "B", "Disadvantage on {ability} saving throws."),
    Drawback("slow", "B", "Your speed is 5 ft lower."),
    Drawback("slow-start", "B", "Disadvantage on Initiative rolls."),
    Drawback("thin-guard", "B", "Your AC is 1 lower."),
    Drawback("exhaustion", "A", "Each use gives you a level of Exhaustion.",
             "Each use gives you a level of Exhaustion on a d20 roll of 1–10."),
    Drawback("blood-price", "A",
             "Each use costs HP equal to twice your Proficiency Bonus (never below 1 HP).",
             "Each use costs HP equal to your Proficiency Bonus (never below 1 HP)."),
    Drawback("poisoned", "A", "Each use leaves you Poisoned until the end of your next turn.",
             "Each use leaves you Poisoned until the end of this turn.", frozenset({"poisoned"})),
    Drawback("blinded", "S", "After each use, roll a d20: on 1–5 you're Blinded until the start of your next turn.",
             "After each use, roll a d20: on 1–2 you're Blinded until the start of your next turn.",
             frozenset({"blinded"}), heat=True),
    Drawback("restrained", "S",
             "After each use, roll a d20: on 1–5 you're Restrained until the end of your next turn.",
             "After each use, roll a d20: on 1–2 you're Restrained until the end of your next turn.",
             frozenset({"restrained"}), heat=True),
    Drawback("exhaustion-plus", "S",
             "Each use gives you a level of Exhaustion, and another on a d20 roll of 1–5.",
             "Each use gives you a level of Exhaustion.", heat=True),
    Drawback("vulnerable", "S", "Each use leaves you Vulnerable to {opposite} damage for the rest of the fight.",
             "Each use leaves you Vulnerable to {opposite} damage until the end of your next turn.", heat=True),
)}

SAMPLES = (
    Sample("Hound's Nose", "C", "sense", 1, "always", "hound", "next-check",
           "You can smell fear, rain and the road a quarry took, whether you want to or not."),
    Sample("Ember Veins", "B", "bonus-damage", 2, "hit-pb", "ember", "weak-type",
           "Your blood runs hot as a forge, and the cold finds you first."),
    Sample("Second Heartbeat", "A", "survive", 1, "zero-long", "blood", "exhaustion",
           "When your heart stops, another one starts. It always costs you something."),
    Sample("Stillwater Eye", "S", "ward", 3, "attacked-pb", "tide", "blinded",
           "For one breath the world goes still, and you see exactly where the blow will land."),
)


def power(effect: str, magnitude: int, trigger: str, theme: str) -> int:
    """A Gift's power at level 1: its effect magnitude's cost + its trigger's + its theme's."""
    return EFFECTS[effect].magnitudes[magnitude - 1][1] + TRIGGERS[trigger].cost + THEMES[theme].cost


def rank_of_power(p: int) -> str | None:
    for rank, (lo, hi) in BUDGETS.items():
        if lo <= p <= hi:
            return rank
    return None
