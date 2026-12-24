"""A combatant: the in-fight state of one creature, built from a Character or an SRD monster."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from isekai_dm.rules import gear
from isekai_dm.rules.abilities import ABILITIES, ABILITY_NAMES, modifier, normalize_ability
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, blade_sheathed, initiative_bonus, save_bonus, speed
from isekai_dm.rules.dice import DiceExpr, Rng, RollResult, roll
from isekai_dm.rules.features import feature_indexes
from isekai_dm.srd import Srd


@dataclass
class Combatant:
    id: str
    name: str
    side: str  # "party" | "enemy"
    kind: str  # "character" | "monster"
    ac: int
    max_hp: int
    hp: int
    temp_hp: int
    speed: int
    ability_scores: dict[str, int]
    save_bonuses: dict[str, int]
    initiative_bonus: int
    resistances: frozenset[str] = frozenset()
    vulnerabilities: frozenset[str] = frozenset()
    immunities: frozenset[str] = frozenset()
    condition_immunities: frozenset[str] = frozenset()
    conditions: set[str] = field(default_factory=set)
    direct_conditions: set[str] = field(default_factory=set)
    exhaustion: int = 0
    death_successes: int = 0
    death_failures: int = 0
    stable: bool = False
    knocked_out: bool = False
    dead: bool = False
    died_round: int | None = None   # the encounter round of death (Revivify works within 10)
    protected: bool = False
    character: Character | None = None
    monster_index: str | None = None
    features: frozenset[str] = frozenset()   # class and subclass feature indexes
    effects: set[str] = field(default_factory=set)  # running feature effects: "rage", "reckless", ...
    weak_saves: frozenset[str] = frozenset()       # Gift drawback: Disadvantage on these save abilities
    weak_save_types: frozenset[str] = frozenset()  # Gift drawback: Disadvantage on saves against these damage types
    grappling: str | None = None    # the id of the creature this one is holding
    sheathed: bool = False          # an Iai Blade in its scabbard, with a hand free to draw it
    last_d20: int | None = None     # the last number they rolled on a d20 test (Traded Fate)
    made_save: bool = False             # rolled a saving throw in this fight
    fight: object = field(default=None, repr=False, compare=False)   # the Encounter they are in, for Gifts that answer
    focused_blow: bool = False      # Concentrated Blow: the next draw has Advantage and double damage
    owner: str | None = None        # whose hound this is: it acts on that creature's turn (combat/hound.py)
    attacks: tuple[dict, ...] = ()  # attacks that replace the stat block's, for a companion whose numbers are its owner's
    check_bonuses: dict[str, int] | None = None   # a companion's ability check bonuses
    grip_dc: int | None = None      # the DC its grip and its bite set
    spell_uses: dict[str, int] | None = None   # a monster's spells left today (combat/casting.py); None: all of them
    left: bool = False              # gone from the fight, but not dead: its owner died

    @property
    def conscious(self) -> bool:
        return not self.dead and self.hp > 0 and "unconscious" not in self.conditions

    @property
    def in_fight(self) -> bool:
        """Awake, or only put to sleep by a spell."""
        return not self.down and ("unconscious" not in self.conditions or "asleep" in self.effects)

    @property
    def down(self) -> bool:
        """Out of the fight: dead, at 0 HP, or knocked out (a nonlethal knockout leaves 1 HP)."""
        return self.dead or self.hp <= 0 or self.knocked_out

    @property
    def bloodied(self) -> bool:
        return self.hp <= self.max_hp // 2


def from_character(srd: Srd, ch: Character, *, side: str = "party", protected: bool = False) -> Combatant:
    from isekai_dm.gifts.use import standing_drawback  # gifts.use imports combat modules that import this one

    gift = standing_drawback(ch)  # a B-rank Gift's standing drawback, if any
    return Combatant(
        id=ch.name, name=ch.name, side=side, kind="character",
        ac=armor_class(srd, ch) + gift.get("ac", 0), max_hp=ch.max_hp, hp=ch.current_hp, temp_hp=ch.temp_hp,
        speed=speed(srd, ch) + gift.get("speed", 0),
        ability_scores=dict(ch.ability_scores),
        save_bonuses={a: save_bonus(ch, a) for a in ABILITIES},
        initiative_bonus=initiative_bonus(srd, ch) + gift.get("initiative", 0),
        resistances=gear.resistances(ch), exhaustion=ch.exhaustion, dead=ch.dead, protected=protected, character=ch,
        features=feature_indexes(srd, ch), effects=set(gift.get("effects", ())),
        weak_saves=gift.get("weak_saves", frozenset()), weak_save_types=gift.get("weak_save_types", frozenset()),
        sheathed=blade_sheathed(srd, ch),            # every fight starts with the blade in its scabbard
    )


def stat_block(srd: Srd, c: Combatant) -> dict:
    """The monster record this creature fights by, with its own attacks where it has them."""
    record = srd.monster(c.monster_index)
    return {**record, "actions": list(c.attacks)} if c.attacks else record


SENPAI = "senpai-1"      # the combatant id of the party's Senpai (combat/senpai.py); no character's name has a digit
ROUSED = "roused"        # what ends their holding back


def holding_back(c: Combatant) -> bool:
    """A Senpai who leaves the fighting to the others: no attack of any kind."""
    return c.id == SENPAI and ROUSED not in c.effects


def _names(values) -> frozenset[str]:
    out = set()
    for v in values or []:
        text = v.get("index") or v.get("name", "") if isinstance(v, dict) else str(v)
        out.add(text.strip().lower())
    return frozenset(out)


def _speed(speed: dict, *ways: str) -> int:
    """Feet a turn: walking, or the best of it and these other `ways`."""
    return max(int(m.group()) if (m := re.search(r"\d+", str(speed.get(way, "0")))) else 0 for way in ("walk", *ways))


def from_monster(srd: Srd, name: str, *, combatant_id: str, side: str = "enemy") -> Combatant:
    m = srd.monster(name)
    scores = {a: m[ABILITY_NAMES[a].lower()] for a in ABILITIES}
    saves = {a: modifier(scores[a]) for a in ABILITIES}
    for p in m.get("proficiencies", []):
        idx = p["proficiency"]["index"]
        if idx.startswith("saving-throw-"):
            saves[idx.removeprefix("saving-throw-")] = p["value"]
    return Combatant(
        id=combatant_id, name=m["name"], side=side, kind="monster",
        ac=m["armor_class"][0]["value"], max_hp=m["hit_points"], hp=m["hit_points"], temp_hp=0,
        speed=_speed(m["speed"], "fly"), ability_scores=scores, save_bonuses=saves,
        initiative_bonus=modifier(scores["dex"]),
        resistances=_names(m.get("damage_resistances")), vulnerabilities=_names(m.get("damage_vulnerabilities")),
        immunities=_names(m.get("damage_immunities")), condition_immunities=_names(m.get("condition_immunities")),
        monster_index=m["index"],
    )


def sync_to_character(c: Combatant) -> Character:
    if c.character is None:
        raise ValueError(f"{c.name} is not a player character.")
    from isekai_dm.gifts.use import NEXT_CHECK
    return replace(c.character, current_hp=c.hp, temp_hp=c.temp_hp, exhaustion=c.exhaustion, dead=c.dead,
                   gift_unsteady=c.character.gift_unsteady and NEXT_CHECK in c.effects)


@dataclass(frozen=True)
class SaveResult:
    combatant_id: str
    ability: str
    dc: int
    roll: RollResult | None
    total: int
    success: bool
    auto_fail: bool
    reasons: tuple[str, ...]
    rescue: int = 0  # Bardic Inspiration added after a failure
    blessed: int = 0  # Bless added to the roll
    resolve: bool = False  # it failed, and a boss's Resolve made it a success

    @property
    def shown(self) -> str:
        """The total, with Bless named: "14 (Bless +3)"."""
        return (f"{self.total} (Bless +{self.blessed})" if self.blessed else str(self.total)) + (
            " (Resolve)" if self.resolve else "")


def combatant_save(c: Combatant, ability: str, dc: int, rng: Rng, *, dodging: bool = False,
                   rescue_die: str | None = None, advantage_from: tuple[str, ...] = (),
                   disadvantage_from: tuple[str, ...] = (), bonus: int = 0,
                   bonus_from: tuple[str, ...] = (), damage_type: str | None = None,
                   harm: bool = False) -> SaveResult:
    """A saving throw by any combatant: its save bonus, condition effects and the Exhaustion penalty.
    `bonus`: a flat addition such as cover against an area (`bonus_from` names it for the reasons). `harm`: only damage
    is at stake, or a spell's Concentration, so a boss doesn't spend its Resolve (nor when there's a `damage_type`)."""
    from isekai_dm.combat.blessings import bless_roll
    from isekai_dm.combat.boss import resolves
    from isekai_dm.combat.conditions import d20_penalty, save_context  # both import this module

    ability = normalize_ability(ability)
    if damage_type and damage_type in c.weak_save_types:
        disadvantage_from = (*disadvantage_from, f"{c.name}'s Gift drawback ({damage_type})")
    ctx = save_context(c, ability, dodging=dodging, advantage_from=advantage_from,
                       disadvantage_from=disadvantage_from)
    spares = harm or damage_type is not None
    if ctx.auto_fail:
        if not spares and resolves(c):
            return SaveResult(c.id, ability, dc, None, 0, True, False, ctx.reasons, resolve=True)
        return SaveResult(c.id, ability, dc, None, 0, False, True, ctx.reasons)
    d20 = roll(DiceExpr(1, 20), rng, ctx.mode)
    total = d20.total + c.save_bonuses[ability] + d20_penalty(c) + bonus
    if "street-grace" in c.effects:  # Street Blessing
        grace = roll(DiceExpr(1, 4), rng).total
        total += grace
        bonus_from, bonus = (*bonus_from, "Street Blessing"), bonus + grace
    blessed = bless_roll(c, rng)
    total += blessed
    reasons = (*ctx.reasons, f"+{bonus} from {' and '.join(bonus_from)}") if bonus and bonus_from else ctx.reasons
    rescue = 0
    if total < dc and rescue_die:  # Bardic Inspiration after a failed save
        from isekai_dm.rules.resolve import rescue_roll
        rescue = rescue_roll(rescue_die, rng)
        total += rescue
    c.last_d20, c.made_save = d20.natural, True
    if total < dc and c.fight is not None:
        total += c.fight._lend(c, ability, dc, total)
    resolve = total < dc and not spares and resolves(c)
    return SaveResult(c.id, ability, dc, d20, total, total >= dc or resolve, False, reasons, rescue, blessed, resolve)
