"""An encounter: initiative, the turn order, the action economy and the core actions."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.area_spells import ZONE_SPELLS, AreaSpellFeatures
from isekai_dm.combat.attack import (
    SAVAGE,
    CombatAttack,
    _monster_action,
    character_attack,
    monster_attack,
    require_can_act,
)
from isekai_dm.combat.blessings import BOONS, BlessingFeatures
from isekai_dm.combat.board import COVER_BONUS, Board, BoardError, cover
from isekai_dm.combat.casting import MonsterCasting, casting_numbers, spell_save_edges
from isekai_dm.combat.class_features import ClassFeatures, attack_modifiers, attacks_per_action
from isekai_dm.combat.combatant import Combatant, SaveResult, combatant_save
from isekai_dm.combat.conditions import (
    RollContext,
    add_condition,
    check_context,
    d20_penalty,
    effective_speed,
    remove_condition,
)
from isekai_dm.combat.druid import PHYSICAL, WildForm, beast_skill
from isekai_dm.combat.hex import HEX, HEXED_CHECK, HexFeatures
from isekai_dm.combat.holding import GROVELING, HOLDERS, WEAPON, HoldingFeatures
from isekai_dm.combat.hound import HoundFeatures
from isekai_dm.combat.hp import DamageReport, death_save
from isekai_dm.combat.iaijutsu import FOCUS, doubled
from isekai_dm.combat.item_use import ItemFeatures
from isekai_dm.combat.lasting import EFFECT_WORDS, SLOW, SPIRITS, LastingSpellFeatures
from isekai_dm.combat.pugilist import UNARMED
from isekai_dm.combat.sight import LightFeatures
from isekai_dm.combat.spells import SpellResult, resolve_spell
from isekai_dm.combat.stealth import SIDES, NoiseFeatures, StealthFeatures, hard_to_spot
from isekai_dm.combat.teaching import TeachingFeatures
from isekai_dm.gifts.tricks.hooks import FROZEN, STATUE, TrickFeatures
from isekai_dm.gifts.tricks.strikes import FUMBLE
from isekai_dm.gifts.use import SLOW_START, GiftFeatures
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import ABILITY_NAMES, modifier
from isekai_dm.rules.derived import skill_bonus
from isekai_dm.rules.dice import DiceExpr, Rng, RollMode, combine_modes, roll
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import free_cast, spend, uses_left
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import PROFICIENCY, CheckResult, ability_check, rescue_roll
from isekai_dm.rules.sorcery import METAMAGIC, check_metamagic, metamagic_key
from isekai_dm.rules.spellcasting import (
    SpellError,
    always_prepared,
    expend_slot,
    is_pact_caster,
    knows_cantrip,
    max_slots,
    slots_left,
)
from isekai_dm.srd import Srd, load_srd
from isekai_dm.srd.spell_profiles import SpellProfile, projectile_count, spell_profile

DRAW = "draw"                 # duelists who all fell together
HIDE_DC = 15
ONE_REACTION = ("Only one reaction answers this attack: the Gift, Deflect Attacks, Cross Counter, Uncanny Dodge or "
                "Cutting Words.")
_KIND_WORDS = {"action": "action", "bonus_action": "bonus action", "reaction": "reaction"}


@dataclass
class TurnState:
    action: bool = True
    bonus_action: bool = True
    reaction: bool = True
    movement: int = 0
    disengaged: bool = False
    dodging: bool = False
    attacks_made: int = 0
    extra_attacks: int = 0  # attacks left in the Attack action already taken (Extra Attack)
    free_move: int = 0  # feet of the next move that cost nothing and provoke nothing
    moved: bool = False  # set by movement (Plan 3); Steady Aim needs it False
    goal: str | None = None  # a hound's orders: whose side it ends the turn at


@dataclass
class Concentration:
    caster_id: str
    spell: str                                   # spell index
    name: str                                    # spell name, for messages
    effects: list[tuple[str, str]] = field(default_factory=list)  # (target_id, condition) the spell imposed
    save_ability: str | None = None              # for targets that repeat the save each turn
    dc: int | None = None
    repeat_save: bool = False
    slot: int = 0                                # the slot level it was cast with
    extended: bool = False  # Extended Spell: Advantage on the Con saves to keep it
    item_level: int | None = None   # cast from a scroll of this level, with the scroll's DC and attack bonus
    spot: object = None     # Spiritual Weapon: the square of its latest target


@dataclass(frozen=True)
class SpellLines:
    """What lies between a caster and the creatures it targets."""
    within_5ft: bool = False
    disadvantage: tuple[str, ...] = ()
    cover: dict = field(default_factory=dict)    # target id -> Cover, for spell attacks
    sight: dict = field(default_factory=dict)    # target id -> (advantage, disadvantage) from who can see whom


MM_NOTES = {"distant": "Distant Spell: range doubled.",
            "subtle": "Subtle Spell: no Verbal, Somatic or Material components."}
TRICK_STATE = {"fight_gifts": dict, "lasting_gifts": list, "gift_notes": list, "turn_began": dict, "hurt_by": dict,
               "last_blow": dict, "rhymes": dict, "fuses": set, "ash": dict, "charges": dict, "trades": list,
               "brews": set}       # (who, what a potion gave them for the whole fight)
CONCENTRATION_DC_MIN = 10
CONCENTRATION_DC_MAX = 30


def _chain(first, second):
    """Run two damage hooks in order."""
    def both(parts):
        parts, a = first(parts)
        parts, b = second(parts)
        return parts, a + b
    return both



def _wants(metamagic, option: str) -> bool:
    """Whether this casting asks for a Metamagic option (unknown option names are refused later, by check_metamagic)."""
    for name in metamagic or {}:
        try:
            if metamagic_key(name) == option:
                return True
        except CreationError:
            continue
    return False


def knows_spare_the_dying(c: Combatant) -> bool:
    ch = c.character
    return ch is not None and any(n.strip().lower() in ("spare the dying", "spare-the-dying") for n in ch.cantrips)


class Encounter(ClassFeatures, HexFeatures, HoundFeatures, AreaSpellFeatures, LastingSpellFeatures, MonsterCasting,
                BlessingFeatures, HoldingFeatures, LightFeatures, StealthFeatures, NoiseFeatures, TeachingFeatures,
                GiftFeatures, TrickFeatures, ItemFeatures):
    """Initiative order, turns and actions for one fight. All rolls use the encounter's `rng`."""

    def __init__(self, combatants: list[Combatant], rng: Rng, *, surprised=frozenset(), nonlethal: bool = False,
                 board: Board | None = None, lights=()):
        self.rng = rng
        self.lights = list(lights)  # torches and other light sources, carried or lying on a square
        self.zones: list = []
        self._drops: dict[str, int] = {}  # Fog Cloud and Darkness on the board (sight.Zone), while their casters concentrate
        self.auto_reactions: dict[str, list[str]] | None = None  # Discord fights: who reacts by itself -> what is off
        self.reacted: list[tuple[str, str]] = []  # automatic reactions that fired: (who, reaction key)
        self.taught: set[str] = set()  # teaching tips already given in this fight
        self.gift_timers: list[dict] = []  # Gift drawbacks that end on time (gifts.use)
        self._gift_hits: dict[str, tuple[str, bool]] = {}  # this turn: attacker -> (target, critical), any hit
        self.known: dict[str, dict] = {s: {} for s in dict.fromkeys((*SIDES, *(c.side for c in combatants)))}
        self.board = board  # the battle board, or None for a fight without one
        self.offers: dict[str, str] = {}  # character -> the creature it may make an opportunity attack against
        self.offer_squares: dict = {}  # character -> the square the mover was leaving when it provoked
        self.slows: dict[str, str] = {}  # Slowed creature -> who slowed it (ends at that creature's turn start)
        self.surprised = set(surprised)
        self.nonlethal = nonlethal
        self.combatants = {c.id: c for c in combatants}
        self.initiative = {}
        for c in combatants:  # Initiative is a Dexterity check
            if c.owner is not None:   # a hound acts on its owner's turn
                continue
            disadvantage = (c.id in self.surprised or "incapacitated" in c.conditions
                            or check_context(c).mode is RollMode.DISADVANTAGE or SLOW_START in c.effects)
            advantage = "invisible" in c.conditions or "champion-remarkable-athlete" in c.features
            mode = combine_modes(advantage, disadvantage)
            self.initiative[c.id] = roll(DiceExpr(1, 20), rng, mode).total + c.initiative_bonus + d20_penalty(c)
        self.order = sorted(self.initiative, key=lambda i: (
            -self.initiative[i], -self.combatants[i].initiative_bonus,
            self.combatants[i].side != "party", self._roll_off(i), self.combatants[i].name))
        self.round = 1
        self._index = 0
        self.current = self.order[0]
        self.turns = {i: TurnState(movement=effective_speed(self.combatants[i], self.combatants[i].speed))
                      for i in self.combatants}
        self.hide_totals = {}
        self.help_marks = {}
        self._slot_spent: set[str] = set()  # who expended a spell slot this turn (one per turn)
        self._quickened: set[str] = set()  # who cast a Quickened spell this turn (no level 1+ spell after)
        self._once_per_turn: set[tuple[str, str]] = set()  # (combatant id, feature) used this turn
        self._had_turn: set[str] = set()  # combatants whose turn has started at least once
        self._melee_hits: dict[str, tuple[str, bool]] = {}  # this turn: attacker -> (target, critical)
        self.sacred_weapons: dict[str, str] = {}  # Paladin -> weapon index imbued by Sacred Weapon
        self.marks: dict[str, str] = {}           # Hunter's Mark caster -> marked creature
        self.hexes: dict[str, str] = {}           # Hex caster -> cursed creature
        self.quarry: dict[str, str] = {}          # character -> the foe they attacked last (their hound goes there)
        self.dread_hands: dict[str, int] = {}     # Hand of Dread -> the round whose turn start ends it
        self.stuns: dict[str, str] = {}      # Stunning Strike: Stunned creature -> the Monk
        self.staggers: dict[str, str] = {}   # one that saved against it -> the Monk
        self._hit_weapon: dict[str, str | None] = {}  # this turn: attacker -> the weapon of their latest hit
        self._cunning: dict[str, str] = {}   # this turn: Rogue -> the Cunning Strike option chosen
        self.focus: dict[str, bool] = {}     # Concentrated Blow: who -> its next turn is over at the next turn end
        self._drew: dict[str, tuple[str | None, bool]] = {}  # this turn: who drew -> (target, hit)
        self.insults: dict[str, str] = {}    # Fighting Words: who is seeing red -> the Pugilist
        self.blessed: dict[str, tuple[int, frozenset[str]]] = {}  # Street Blessing: who -> (last round, Resistance added)
        self._turn_attacks: dict[str, list[tuple[str, str | None, bool]]] = {}  # this turn: (target, weapon, hit)
        self.saps: dict[str, str] = {}                 # sapped creature -> who sapped it
        self.vexes: dict[tuple[str, str], bool] = {}   # (attacker, target) -> armed (expires at attacker's turn end)
        self.concentration: dict[str, Concentration] = {}
        self.end_turn_notes: list[str] = []
        self.timed_effects: list[dict] = []
        self.rage_added: dict[str, frozenset[str]] = {}   # resistances each Rage added (removed when it ends)
        self.inspiration: dict[str, tuple[str, str]] = {}  # holder -> (Bard id, Bardic Inspiration die)
        self.turned: dict[str, str] = {}
        self.wild_forms: dict[str, WildForm] = {}  # Druids in Wild Shape
        self.innate: dict[str, int] = {}  # Sorcerer -> round whose turn start ends Innate Sorcery  # Undead turned by Turn Undead -> the Cleric  # holder -> (Bard id, Bardic Inspiration die)
        self.rage_kept: dict[str, bool] = {}               # started or extended since the Barbarian's last turn end  # conditions lasting "until the end of your next turn"
        self.boss = None                          # a raid's boss (combat/boss.py)
        self._trick_state()
        self._wake_gifts()

    def _trick_state(self) -> None:
        """What the unique Gifts remember in a fight (gifts/tricks)."""
        for name, kind in TRICK_STATE.items():
            self.__dict__.setdefault(name, kind())
        self.again: str | None = self.__dict__.get("again")       # Stopped Clock: whose turn comes again
        self.answered: str | None = None                          # what answered the attack being rolled: "gift" | "class"
        self.avenger: str | None = None                           # who will punch back if that attack hits
        self.striker: str | None = None                           # who is making that attack
        self.marched: bool = self.__dict__.get("marched", False)  # Marching Song has had its moment

    def __setstate__(self, state: dict) -> None:
        """A fight saved by an older version lacks what was added since."""
        for name in ("stuns", "staggers", "_hit_weapon", "_cunning", "focus", "_drew", "insults", "blessed", "hexes",
                     "dread_hands", "quarry"):
            state.setdefault(name, {})
        state.setdefault("auto_reactions", None)
        state.setdefault("reacted", [])
        state.setdefault("boss", None)
        self.__dict__.update(state)
        self._trick_state()
        for c in self.combatants.values():
            c.fight = self

    def _roll_off(self, cid: str) -> int:
        """Duelists tied for initiative each roll a d20, high goes first. Party and monsters go by name."""
        me = self.combatants[cid]
        tied = any(i != cid and self.initiative[i] == self.initiative[cid]
                   and self.combatants[i].initiative_bonus == me.initiative_bonus for i in self.initiative)
        return -self.rng.randint(1, 20) if tied and me.side not in SIDES else 0

    # --- helpers -------------------------------------------------------
    def _get(self, combatant_id: str) -> Combatant:
        if combatant_id not in self.combatants:
            raise ActionError(f"There's no one called '{combatant_id}' in this fight.")
        return self.combatants[combatant_id]

    @property
    def actor(self) -> Combatant:
        return self.combatants[self.current]

    # --- turn flow -----------------------------------------------------
    def start_turn(self) -> list[str]:
        c = self.actor
        freed = self._grapple_lapses()       # before Speed is counted
        self._new_turn()
        notes: list[str] = freed + self._turn_begins(c)
        if self.boss is not None and c.id == self.boss.id:
            self.boss.left = self.boss.uses
        c.effects.discard("reckless")  # Reckless Attack lasts until the start of your next turn
        for raging_id in list(self.rage_added):
            raging = self.combatants[raging_id]
            if raging.dead or "incapacitated" in raging.conditions:
                notes += self.end_rage(raging_id, f"{raging.name} is Incapacitated.")
        notes += self._turn_undead_lapses()
        notes += self._wild_shape_lapses()
        notes += self._innate_fades(c.id)
        notes += self._blessing_fades(c)
        notes += self._dread_fades(c)
        notes += self._grip_hurts(c)
        for dog in self._hounds(c.id) if FROZEN not in c.effects else ():
            if dog.dead:                                 # the turn it would have had
                self._until_next_turn(dog.id)
                notes += self._tick_gifts("start", dog.id)
            else:
                notes += self._turn_begins(dog) + self._blessing_fades(dog) + self._grip_hurts(dog)
        notes += self._reveal_hidden(load_srd()) if self.board is not None else []
        for caster_id in list(self.concentration):  # Incapacitated (or dead) concentrators lose the spell
            caster = self.combatants[caster_id]
            if caster.dead or "incapacitated" in caster.conditions:
                notes += self.end_concentration(caster_id, f"{caster.name} can't keep concentrating.")
        if c.kind == "character" and c.hp == 0 and not (c.dead or c.stable or c.protected):
            r = death_save(c, self.rng)
            outcome = "success" if r.success else "failure"
            notes.append(f"{c.name} makes a death saving throw: {r.roll} ({outcome}).")
        self._record_deaths()
        return notes

    def _turn_begins(self, c: Combatant) -> list[str]:
        """What the start of a turn does for the creature itself, a hound's on its owner's turn included."""
        self._had_turn.add(c.id)
        c.effects.discard("addled")  # Addle lasts until the start of the creature's next turn
        self._until_next_turn(c.id)
        over = self._tick_gifts("start", c.id)       # before Speed is counted, too
        self.turns[c.id] = TurnState(movement=self._speed_now(c), reaction=SLOW not in c.effects)
        if any(foe == c.id for _, foe in self._among_spirits()):
            self._once_per_turn.add((c.id, "among-spirits"))  # already at half Speed
        for target_id, helper in list(self.help_marks.items()):  # Help lasts until the helper's next turn
            if helper == c.id:
                del self.help_marks[target_id]
        return over + self._gift_turn_start(c) + self._tricks_turn_start(c) + self._grovels(c)

    def _turn_ends(self, who: str) -> list[str]:
        self.combatants[who].effects.discard(GROVELING)
        return (self._repeat_saves(who) + self._drowsy_saves(who) + self._expire_timed(who) + self._focus_fades(who) + self._gift_turn_end(who)
                + self._tricks_turn_end(who))

    def _new_turn(self) -> None:
        """Forget what happened "this turn"."""
        for seen in (self._slot_spent, self._quickened, self._once_per_turn, self._turn_attacks, self._melee_hits,
                     self._gift_hits, self._hit_weapon, self._cunning, self._drew):
            seen.clear()

    def _until_next_turn(self, who: str) -> None:
        """End what lasts until the start of `who`'s next turn: Slow, Sap and Stunning Strike."""
        for held, effects in ((self.slows, ("slowed",)), (self.saps, ("sapped",)),
                              (self.staggers, ("halved", "staggered"))):
            for cid, by in list(held.items()):
                if by == who:
                    self.combatants[cid].effects.difference_update(effects)
                    del held[cid]
        self.insults = {cid: by for cid, by in self.insults.items() if by != who}
        for cid, by in list(self.stuns.items()):
            if by == who:
                remove_condition(self.combatants[cid], "stunned")
                del self.stuns[cid]

    def _record_deaths(self) -> None:
        """Stamp the round on anyone who died since the last look (Revivify counts from it)."""
        for c in self.combatants.values():
            if c.dead and getattr(c, "died_round", None) is None:
                c.died_round = self.round
        self._hounds_leave()

    @staticmethod
    def dying(c: Combatant) -> bool:
        return c.kind == "character" and c.hp == 0 and not (c.dead or c.stable or c.protected)

    def medicine_check(self, tender: Combatant, patient: Combatant) -> tuple[CheckResult, str]:
        """The Help action on a creature at 0 HP: DC 10 Wisdom (Medicine); success makes it stable."""
        from isekai_dm.combat.hp import stabilize
        result = ability_check(load_srd(), tender.character, "wis", skill="medicine", dc=10, rng=self.rng)
        if result.success:
            stabilize(patient)
            return result, (f"{tender.name} tends {patient.name}: Medicine {result.total} against DC 10, a success. "
                            f"{patient.name} is stable.")
        return result, f"{tender.name} tends {patient.name}: Medicine {result.total} against DC 10, not enough."

    def finish_dying(self, tender_id: str | None = None) -> list[str]:
        """The fight is over and someone is dying: roll on, round by round, until each is stable or dead. A standing
        tender (the party won) helps after each save: Spare the Dying if they know it, else the Medicine check."""
        from isekai_dm.combat.hp import stabilize
        tender = self.combatants.get(tender_id) if tender_id else None
        notes: list[str] = []
        while True:
            patients = [c for c in self.combatants.values() if self.dying(c)]
            if not patients:
                break
            for c in patients:
                r = death_save(c, self.rng)
                notes.append(f"{c.name} makes a death saving throw: {r.roll} ({'success' if r.success else 'failure'}).")
                if c.dead:
                    notes.append(f"{c.name} has died.")
                    continue
                if c.stable or c.hp > 0:
                    notes.append(f"{c.name} is stable." if c.stable else f"{c.name} regains 1 hit point.")
                    continue
                if tender is not None and tender.conscious and tender.character is not None:
                    if knows_spare_the_dying(tender):
                        stabilize(c)
                        notes.append(f"{tender.name} casts Spare the Dying: {c.name} is stable.")
                    else:
                        notes.append(self.medicine_check(tender, c)[1])
        self._record_deaths()
        return notes

    def finish_off(self, cid: str) -> None:
        """The winner of a fight to the death kills the dying loser."""
        c = self.combatants[cid]
        if self.dying(c):
            c.dead = True
        self._record_deaths()

    def end_turn(self) -> str:
        self._record_deaths()
        self.offers.clear()
        self.offer_squares.clear()
        self.combatants[self.current].effects.discard("steady-aim")
        for key, armed in list(self.vexes.items()):  # Vex lasts until the end of the attacker's next turn
            if key[0] == self.current:
                if armed:
                    del self.vexes[key]
                else:
                    self.vexes[key] = True
        dogs = [c for c in self._hounds(self.current) if FROZEN not in self.actor.effects]
        lingering = self._spirits_linger(self.current)
        for dog in dogs:
            lingering += self._spirits_linger(dog.id)
        self._new_turn()
        self.end_turn_notes = lingering + self._turn_ends(self.current)
        for dog in dogs:
            self.end_turn_notes += self._tick_gifts("end", dog.id) if dog.dead else self._turn_ends(dog.id)
        self.end_turn_notes += self._grapple_lapses()
        if self.current in self.rage_added:
            if self.rage_kept.get(self.current):
                self.rage_kept[self.current] = False
            else:
                self.end_turn_notes += self.end_rage(self.current, "")
        if self._another_turn():
            return self.current
        for _ in range(len(self.order)):
            self._index += 1
            if self._index >= len(self.order):
                self._index = 0
                self.round += 1
                self._trade_places()
            now = self.order[self._index]
            if not self.combatants[now].dead:
                break
            for gone in (now, *(dog.id for dog in self._hounds(now))):  # the turn the dead would have had
                self._until_next_turn(gone)
                self.end_turn_notes += self._tick_gifts("start", gone) + self._tick_gifts("end", gone)
        self.current = self.order[self._index]
        return self.current

    def use(self, kind: str, combatant_id: str | None = None) -> None:
        if kind not in _KIND_WORDS:
            raise ActionError(f"'{kind}' isn't an action type. Use: action, bonus_action or reaction.")
        c = self._get(combatant_id or self.current)
        if c.id != self.current and kind != "reaction":
            raise ActionError(f"It's not {c.name}'s turn; only a reaction can be used now.")
        require_can_act(c)
        if kind != "reaction" and GROVELING in c.effects:
            raise ActionError(f"{c.name} grovels, and the turn is over.")
        if kind == "reaction" and self._hushed(c.id):
            raise ActionError(f"Stillwater Hush: {c.name} can't take Reactions here.")
        turn = self.turns[c.id]
        if not getattr(turn, kind):
            raise ActionError(f"You've already used your {_KIND_WORDS[kind]} this turn.")
        setattr(turn, kind, False)
        if kind != "reaction" and SLOW in c.effects:  # the Slow spell: an action or a Bonus Action, not both
            turn.action = turn.bonus_action = False
        if kind != "reaction":  # opportunity offers last only until the next action
            self.offers.clear()
            self.offer_squares.clear()

    def is_over(self) -> str | None:
        """The side that has won, or None; DRAW when duelists all fell together. Someone a spell put to sleep is still
        in the fight, and a hound can't win one alone."""
        up = {c.side for c in self.combatants.values() if c.in_fight and c.owner is None}
        if len(up) > 1:
            return None
        if up:
            return up.pop()
        return "party" if any(c.side in SIDES for c in self.combatants.values()) else DRAW

    # --- actions -------------------------------------------------------
    def dash(self, bonus: bool = False) -> None:
        if bonus:
            self._cunning_action("dash")
        self.use("bonus_action" if bonus else "action")
        self.turns[self.current].movement += self._speed_now(self.actor)

    def disengage(self, bonus: bool = False) -> None:
        if bonus:
            self._cunning_action("disengage")
        self.use("bonus_action" if bonus else "action")
        self.turns[self.current].disengaged = True

    def dodge(self) -> None:
        self.use("action")
        self.turns[self.current].dodging = True

    def stabilize_ally(self, target_id: str) -> tuple[CheckResult, str]:
        """The Help action on a creature at 0 HP within 5 feet: DC 10 Wisdom (Medicine) makes it stable."""
        me, t = self.actor, self._get(target_id)
        if t.dead:
            raise ActionError(f"{t.name} is dead; there's no one to stabilize.")
        if t.hp > 0:
            raise ActionError(f"{t.name} is still standing. Helping an ally works on someone at 0 HP; to help an "
                              "attack, Help against an enemy.")
        if t.stable:
            raise ActionError(f"{t.name} is already stable.")
        if me.character is None:
            raise ActionError(f"{me.name} can't tend the wounded.")
        if self.board is not None and self.board.distance_between(me.id, t.id) > 5:
            raise ActionError(f"{t.name} is too far away: you need to be within 5 feet.")
        self.use("action")
        return self.medicine_check(me, t)

    def help_attack(self, target_id: str) -> None:
        """Help (assist an attack): an enemy within 5 feet of the helper."""
        self._require_within(self.actor, self._get(target_id), self._help_reach(self.actor), "Help")
        self.use("action")
        self.help_marks[target_id] = self.current

    def attack(self, srd: Srd, target_id: str, weapon_or_action: str, *, within_5ft: bool | None = None,
               ranged: bool | None = None, two_handed: bool = False, reckless: bool = False,
               ally_adjacent: bool | None = None,
               attacker_id: str | None = None, reaction: bool = False, deflect: bool = False,
               redirect_to: str | None = None, sacred_weapon: bool = False,
               cutting_words: tuple[str, str] | None = None, at: str | None = None,
               target_gift: bool = False, uncanny_dodge: bool = False,
               cunning_strike: str | None = None, then: tuple[str, ...] = (),
               haymaker: bool = False, cross_counter: bool = False, gift: bool = False,
               dread_hand: bool = False, revenge: bool = False, bite: str = "prone",
               _opportunity: bool = False) -> CombatAttack:
        """An attack with the Attack action, or with a Reaction (an Opportunity Attack) when `reaction`.
        `at`: the square guessed for a target the attacker can't see because it is hidden (2024: you attack the
        location; guess wrong and the attack misses).
        `deflect`: the target Monk will use Deflect Attacks if the attack hits (`redirect_to` if reduced to 0).
        `uncanny_dodge`: the target Rogue halves the damage if it hits. `cunning_strike`: "trip" or "withdraw", for one
        Sneak Attack die.
        `then`: what an Unarmed Strike that hits also does: "grapple", "push" or "prone" (Heavy Hitter, Grappler).
        `haymaker`: bet a Moxie Point on this attack. `cross_counter`: the target Pugilist rolls with a melee hit.
        `dread_hand`: the Dread Hand rises with this attack. `revenge`: the target punches back after a melee hit.
        `bite`: what a hound's bite does besides damage: "prone", "grapple" or "push".
        `gift`: the attacker's own unique Gift changes this attack (Second Glance, Delayed Thunder, Long Eye, Hollow Point).
        `target_gift`: the target answers with its Reaction Gift if it fires (a would-be hit, or a hit)."""
        target = self._get(target_id)
        attacker = self._get(attacker_id or self.current)
        self._check_attack_name(srd, attacker, weapon_or_action)
        self._no_blows(attacker)
        self._only_target(attacker, target)
        guessed = False
        whiff = None  # the guessed square, when the hidden target isn't there
        if self.board is not None and (at is not None or self._hidden_from(attacker, target)):
            if at is None:
                raise ActionError(f"You can't see {target.name}; guess a square with at=.")
            sq, _ = self._guess_square(srd, attacker, at, weapon_or_action, ranged)
            if not self._hidden_from(attacker, target) and self.board.positions.get(target.id) != sq:
                raise ActionError(f"{target.name} is at {self.board.positions[target.id]}, not {sq}.")
            if self.board.positions.get(target.id) != sq:
                whiff = sq
            guessed = self._hidden_from(attacker, target)
        disadvantage: tuple[str, ...] = ()
        board_extra: dict = {}
        if self.board is not None and whiff is None:  # the board decides distance, reach, range, adjacency
            geo = self._geometry(srd, attacker, target, weapon_or_action, ranged, opportunity=_opportunity)
            for label, given, derived in (("within_5ft", within_5ft, geo.within_5ft),
                                          ("ally_adjacent", ally_adjacent, geo.ally_adjacent)):
                if given is not None and given != derived and not _opportunity:
                    raise ActionError(f"The board says {label} is {derived} for this attack, not {given}.")
            within_5ft = geo.within_5ft or _opportunity
            ranged, ally_adjacent, disadvantage = geo.ranged, geo.ally_adjacent, geo.disadvantage
            board_extra = {"advantage_from": geo.advantage, "cover_bonus": geo.cover_bonus, "board_notes": geo.notes}
        elif self.board is None and (within_5ft is None or ranged is None):
            raise ActionError("Say whether the attack is ranged and within 5 feet (no board).")
        ally_adjacent = bool(ally_adjacent)
        if reckless:
            self._check_reckless(attacker)
        if sacred_weapon:
            self._sacred_weapon_ready(srd, attacker, weapon_or_action, ranged=ranged, reaction=reaction)
        if cunning_strike is not None:
            self._cunning_ready(srd, attacker, cunning_strike, target)
        self._hands_free_for(srd, attacker, weapon_or_action)
        if then:
            self._then_ready(srd, attacker, target, weapon_or_action, then, reaction=reaction)
        if haymaker:
            self._haymaker_ready(srd, attacker, weapon_or_action)
        if dread_hand:
            self._dread_ready(srd, attacker, reaction=reaction)
        if revenge:
            self._revenge_ready(target, attacker)
        armed = self._arm_ready(srd, attacker, weapon_or_action, target) if gift else None
        if whiff is not None:  # every check above ran, as for a right guess: no free probe
            result = self._whiff(srd, attacker, whiff, weapon_or_action, reaction=reaction)
            if dread_hand:
                result = replace(result, notes=(self.raise_dread_hand(srd), *result.notes))
            if haymaker:
                attacker.character = spend(srd, attacker.character, "moxie")
                result = replace(result, notes=(*result.notes, self._haymaker_lands(srd, attacker, False)))
            return result
        hook = None
        if deflect:
            hook = self._deflect_ready(srd, target, redirect_to, melee=not ranged)
        if uncanny_dodge:
            if deflect or target_gift or cutting_words is not None:
                raise ActionError(ONE_REACTION)
            hook = self._uncanny_ready(srd, target, attacker)
        countered: dict[str, bool] = {}
        if cross_counter:
            if deflect or uncanny_dodge or target_gift or cutting_words is not None:
                raise ActionError(ONE_REACTION)
            hook, countered = self._cross_counter_ready(srd, target, melee=not ranged)
        cw_notes: list[str] = []
        attack_hook = None
        if cutting_words is not None:
            bard = self._cutting_words_ready(srd, *cutting_words)
            if bard.id == attacker.id:
                raise ActionError("Cutting Words answers someone else's attack, not your own.")
            self._require_within(bard, attacker, 60, "Cutting Words", srd=srd, see=True)
            attack_hook, cw_damage = self._cutting_words(srd, bard, cutting_words[1], cw_notes)
            if cw_damage is not None:
                hook = cw_damage if hook is None else _chain(cw_damage, hook)
        gift_notes: list[str] = []
        if target_gift:
            if deflect or cutting_words is not None:
                raise ActionError(ONE_REACTION)
            gift_attack, gift_damage, gift_notes = self._gift_reaction_ready(target, attacker, within_5ft)
            attack_hook = gift_attack or attack_hook
            hook = gift_damage or hook
        if reaction and "addled" in attacker.effects:
            raise ActionError(f"{attacker.name} is Addled and can't make Opportunity Attacks until its next turn.")
        self._pay_attack(srd, attacker, weapon_or_action, reaction)
        if cunning_strike is not None:
            self._cunning[attacker.id] = cunning_strike
        if reckless:
            attacker.effects.add("reckless")
        if haymaker:
            attacker.character = spend(srd, attacker.character, "moxie")
        sacred_note = self._start_sacred_weapon(srd, attacker, weapon_or_action) if sacred_weapon else None
        dread_note = self.raise_dread_hand(srd) if dread_hand else None
        self.avenger = (target.id if revenge and not ranged and self._punch_back_at(srd, target, attacker) is not None
                        else None)                     # no punch can reach: Bloodied But Unbowed needn't wait for it
        result = self._resolve_attack(srd, attacker, target, weapon_or_action, within_5ft=within_5ft,
                                      ranged=ranged, two_handed=two_handed, ally_adjacent=ally_adjacent,
                                      attack_action=not reaction, damage_hook=hook, attack_hook=attack_hook,
                                      disadvantage_from=disadvantage, max_damage=haymaker, gift=armed, bite=bite, **board_extra)
        if haymaker:
            result = replace(result, notes=(*result.notes, self._haymaker_lands(srd, attacker, result.hit)))
        if self.avenger is not None:
            self.avenger = None
            result = self._revenge(srd, target, attacker, result)
        if countered.get("back"):
            result = replace(result, notes=(*result.notes, *self._strike_back(srd, target, attacker)))
        if then and result.hit:
            result = replace(result, notes=(*result.notes, *self._land_then(srd, attacker, target, then)))
        lead = tuple(n for n in (sacred_note, dread_note) if n) + tuple(cw_notes)
        if lead:
            result = replace(result, notes=lead + result.notes)
        if gift_notes:
            result = replace(result, notes=result.notes + tuple(gift_notes))
        tip = self.teach("guess") if guessed else ""
        return replace(result, notes=(*result.notes, tip)) if tip else result

    def _pay_attack(self, srd: Srd, attacker: Combatant, weapon: str, reaction: bool) -> None:
        """One attack: a Reaction, one left in the Attack action already taken, or a new action. Refuses unspent."""
        turn = self.turns[attacker.id]
        if reaction:
            self.use("reaction", attacker.id)
        elif turn.extra_attacks > 0 and attacker.id == self.current:
            require_can_act(attacker)
            self._check_extra(srd, attacker, weapon)
            turn.extra_attacks -= 1
            self.offers.clear()
            self.offer_squares.clear()
        else:
            self.use("action", attacker.id)
            turn.extra_attacks = 0 if SLOW in attacker.effects else attacks_per_action(srd, attacker, weapon) - 1
        turn.attacks_made += 1

    def _check_extra(self, srd: Srd, attacker: Combatant, weapon: str) -> None:
        """What an extra attack can't be: a second shot from a Loading weapon, or a Warlock's other weapon."""
        if attacker.character is None or attacker.id in self.wild_forms:
            return
        if attacks_per_action(srd, attacker, weapon) < 2:
            raise ActionError(f"{attacker.name}'s second attack must be with the pact weapon.")

        def loading(index: str | None) -> bool:
            return bool(index) and any(p["index"] == "loading" for p in srd.equipment(index).get("properties", []))
        if (loading(resolve_weapon(srd, weapon).rules_index)
                and any(loading(w) for _, w, _ in self._turn_attacks.get(attacker.id, []))):
            raise ActionError("A Loading weapon fires only once with an action.")

    def _check_attack_name(self, srd: Srd, attacker: Combatant, weapon: str) -> None:
        """Check the weapon or action name before anything is spent (raises a lookup error naming it)."""
        if attacker.id in self.wild_forms:  # a Druid in Wild Shape attacks with the Beast's actions
            _monster_action(srd, attacker, weapon, self.wild_forms[attacker.id].beast)
        elif attacker.kind == "character":
            resolve_weapon(srd, weapon)
        else:
            _monster_action(srd, attacker, weapon)

    def _hidden_from(self, attacker: Combatant, target: Combatant) -> bool:
        """The target is hiding from the attacker's side (its position is a guess for them)."""
        return target.id in self.hide_totals and target.side != attacker.side

    def _guess_square(self, srd: Srd, attacker: Combatant, at: str, weapon: str, ranged: bool | None):
        """Check a guessed square: on the board, not a wall, within the weapon's reach or long range."""
        try:
            sq = self.board.square(at)
        except BoardError as e:
            raise ActionError(str(e)) from e
        if self.board.terrain_at(sq) == "wall":
            raise ActionError(f"{sq} is a wall.")
        if cover(self.board, self.board.positions[attacker.id], sq).level == "total":
            raise ActionError(f"{sq} is behind total cover from {attacker.name}.")
        is_ranged, reach, (_, long) = self._attack_shape(srd, attacker, weapon, ranged)
        d = self.board.distance(self.board.positions[attacker.id], sq)
        if not is_ranged and d > reach:
            raise ActionError(f"{sq} is {d} ft away; the {weapon} reaches {reach} ft.")
        if is_ranged and d > long:
            raise ActionError(f"{sq} is {d} ft away, past the {weapon}'s long range ({long} ft).")
        return sq, is_ranged

    def _whiff(self, srd: Srd, attacker: Combatant, sq, weapon: str, *, reaction: bool = False) -> CombatAttack:
        """An attack at a square with no one there: the roll is made (unseen, Disadvantage) and misses."""
        if reaction and "addled" in attacker.effects:
            raise ActionError(f"{attacker.name} is Addled and can't make Opportunity Attacks until its next turn.")
        self._pay_attack(srd, attacker, weapon, reaction)
        d20 = roll(DiceExpr(1, 20), self.rng, RollMode.DISADVANTAGE)
        if attacker.id in self.hide_totals:  # it was still an attack roll
            self._end_hiding(attacker.id)
        notes = [f"{attacker.name} attacks {sq}: nothing there.", *self._shows_itself(attacker.id)]
        if attacker.character is not None and self._drawing(srd, attacker, weapon):
            self._draw(attacker, None, False)
        tip = self.teach("guess")
        if tip:
            notes.append(tip)
        ctx = RollContext(RollMode.DISADVANTAGE, ("Disadvantage: attacking a square without seeing a target.",))
        return CombatAttack(attacker.id, None, weapon, d20, 0, False, False, None, ctx, (), tuple(notes))

    def attack_square(self, srd: Srd, at: str, weapon: str, **kwargs) -> CombatAttack:
        """Attack a square whose occupant, if any, the attacker can't see: it resolves against whoever is
        there, or misses an empty square."""
        attacker = self._get(kwargs.get("attacker_id") or self.current)
        self._check_attack_name(srd, attacker, weapon)
        sq, _ = self._guess_square(srd, attacker, at, weapon, kwargs.get("ranged"))
        occupant = self.board.occupant(sq)
        if occupant is not None and occupant != attacker.id and not self.combatants[occupant].dead:
            return self.attack(srd, occupant, weapon, at=at, **kwargs)
        return self._whiff(srd, attacker, sq, weapon, reaction=kwargs.get("reaction", False))

    def _resolve_attack(self, srd: Srd, attacker: Combatant, target: Combatant, weapon_or_action: str, *,
                        gift: str | None = None, shadow: bool = False, bite: str = "prone", **kw) -> CombatAttack:
        """Roll one attack whose action cost is already paid, then run everything that follows it. `gift`: the trick of
        the attacker's Gift planned for it; `shadow`: it is the Rising Shadow's own copy."""
        outer, self.answered, self.striker = (self.answered, self.striker), None, attacker.id
        try:
            torn = self._paper_double(attacker, target, weapon_or_action)
            if torn is not None:
                if attacker.character is not None and self._drawing(srd, attacker, weapon_or_action):
                    self._draw(attacker, None, False)
                return torn
            if not shadow:
                kw["damage_hook"] = self._one_answer(kw.get("damage_hook"))
                kw["attack_hook"] = self._one_word(kw.get("attack_hook"))
            swing = self._swing(srd, attacker, target, kw, gift, shadow)
            swing.fist = (not shadow and attacker.character is not None and attacker.id not in self.wild_forms
                          and resolve_weapon(srd, weapon_or_action).rules_index == UNARMED)
            result = self._roll_attack(srd, attacker, target, weapon_or_action, **kw)
            if attacker.owner is not None:
                result = self._bite_lands(srd, attacker, target, result, bite)
            return self._swung(srd, attacker, target, weapon_or_action, result, swing)
        finally:
            self.answered, self.striker = outer

    def _roll_attack(self, srd: Srd, attacker: Combatant, target: Combatant, weapon_or_action: str, *,
                     within_5ft: bool, ranged: bool, two_handed: bool = False, ally_adjacent: bool = False,
                     add_ability_to_damage: bool = True, attack_action: bool = True,
                     damage_hook=None, attack_hook=None, disadvantage_from: tuple[str, ...] = (),
                     advantage_from: tuple[str, ...] = (), cover_bonus: int = 0,
                     board_notes: tuple[str, ...] = (),
                     flat_damage: tuple[tuple[str, int], ...] = (), max_damage: bool = False,
                     extra_damage: tuple = (), d20_hook=None, crit_hook=None, sure: frozenset[int] = frozenset(),
                     pierce: bool = False) -> CombatAttack:
        hp_before = target.hp
        if target.side != attacker.side:
            self.quarry[attacker.id] = target.id
        disadvantage_from = (*disadvantage_from, *self._gift_attack_disadvantage(attacker))
        if FUMBLE in attacker.effects:               # Butterfingers: only the next attack roll
            attacker.effects.discard(FUMBLE)
            disadvantage_from += ("Butterfingers",)
        if self.insults.get(attacker.id, target.id) != target.id:
            disadvantage_from += (f"{attacker.name} is seeing red at {self.combatants[self.insults[attacker.id]].name}",)
        if attacker.id in self.rage_added and target.side != attacker.side and attacker.id == self.current:
            self.rage_kept[attacker.id] = True  # an attack roll against an enemy on your turn extends the Rage
        helper = self.help_marks.get(target.id)
        help_from = None
        if helper and helper != attacker.id and self.combatants[helper].side == attacker.side:
            help_from = self.combatants[helper].name
            del self.help_marks[target.id]
        kwargs = {"within_5ft": within_5ft, "ranged": ranged, "rng": self.rng, "nonlethal": self.nonlethal,
                  "help_from": help_from, "target_dodging": self.turns[target.id].dodging, "damage_hook": damage_hook,
                  "attack_hook": attack_hook, "d20_hook": d20_hook, "crit_hook": crit_hook, "sure": sure,
                  "pierce": pierce}
        if disadvantage_from:
            kwargs["disadvantage_from"] = disadvantage_from
        if advantage_from:
            kwargs["advantage_from"] = advantage_from
        holders = [h.id for h in self.grapplers_of(attacker.id)]
        if holders:
            kwargs["attacker_grappled_by"] = target.id if target.id in holders else holders[0]
        if cover_bonus:
            kwargs["cover_bonus"] = cover_bonus
        beast = self.wild_forms[attacker.id].beast if attacker.id in self.wild_forms else None
        drawing = attacker.character is not None and self._drawing(srd, attacker, weapon_or_action)
        if drawing and attacker.focused_blow:
            kwargs["damage_hook"] = doubled if damage_hook is None else _chain(doubled, damage_hook)
        if beast is not None:
            result = monster_attack(srd, attacker, target, weapon_or_action, beast=beast, extra_damage=extra_damage,
                                    flat_damage=flat_damage, **kwargs)
        elif attacker.kind == "character":
            mods = attack_modifiers(self, srd, attacker, target, weapon_or_action, ranged=ranged,
                                    two_handed=two_handed, ally_adjacent=ally_adjacent)
            if not add_ability_to_damage:
                mods = replace(mods, add_ability_to_damage=False)
            mods = replace(mods, rescue_die=self._held_die(attacker.id), max_damage=max_damage,
                           flat_damage=(*mods.flat_damage, *(x for x in flat_damage if x[1])),
                           extra_damage=(*mods.extra_damage, *extra_damage))
            if drawing:
                mods = self._draw_mods(srd, attacker, mods)
            result = character_attack(srd, attacker, target, weapon_or_action, two_handed=two_handed, mods=mods,
                                      **kwargs)
        else:
            result = monster_attack(srd, attacker, target, weapon_or_action,
                                    rescue_die=self._held_die(attacker.id), **kwargs)
        if drawing:
            result = replace(result, notes=(self._draw_note(attacker, result), *result.notes))
            self._draw(attacker, target.id, result.hit)
        if board_notes:
            result = replace(result, notes=(*board_notes, *result.notes))
        if result.rescue_used:
            result = replace(result, notes=(*result.notes, self._rescue_note(attacker, result.rescue)))
        if attacker.id in self.hide_totals:  # making an attack roll ends hiding
            self._end_hiding(attacker.id)
        seen = self._shows_itself(attacker.id)
        if seen:
            result = replace(result, notes=(*result.notes, *seen))
        attacker.effects.discard("steady-aim")  # Advantage on the next attack only
        if "sapped" in attacker.effects:        # Sap: only the next attack roll has Disadvantage
            attacker.effects.discard("sapped")
            self.saps.pop(attacker.id, None)
        target.effects.discard("staggered")  # Stunning Strike, resisted: only the next attack roll
        self.vexes.pop((attacker.id, target.id), None)
        for label, key in (("Frenzy", "frenzy"), ("Sneak Attack", "sneak-attack"),
                           ("Colossus Slayer", "colossus-slayer")):
            if any(x == label for x, _, _ in result.extra):
                self._once_per_turn.add((attacker.id, key))
        if any(n.startswith(f"{SAVAGE}:") for n in result.notes):
            self._once_per_turn.add((attacker.id, "savage-attacker"))
        if attacker.kind == "character" and beast is None:
            result = self._weapon_mastery(srd, attacker, target, result)
            if result.hit and not ranged:
                self._melee_hits[attacker.id] = (target.id, result.critical)
            if result.hit:
                self._gift_hits[attacker.id] = (target.id, result.critical)
                self._hit_weapon[attacker.id] = result.weapon_index
            result = self._cunning_strike(attacker, target, result)
            if attack_action:
                self._turn_attacks.setdefault(attacker.id, []).append((target.id, result.weapon_index, result.hit))
        if result.damage is not None:
            result = replace(result, notes=result.notes + tuple(self.after_damage(target.id, result.damage))
                             + tuple(self._dark_ones_blessing(attacker, target, hp_before)))
        return result

    def _skill_check(self, srd: Srd, c: Combatant, ability: str, skill: str, dc: int, *,
                     disadvantage: bool = False) -> CheckResult:
        mode = check_context(c, ability).mode
        gift_adv, gift_dis, gift_bonus, gift_notes = self._gift_check(c, skill)
        disadvantage = disadvantage or (ability == HEXED_CHECK and c.id in self.hexes.values())
        helps, hinders = gear.check_edge(srd, c.character, skill) if c.character is not None else ((), ())
        mode = combine_modes(mode is RollMode.ADVANTAGE or gift_adv or bool(helps),
                             mode is RollMode.DISADVANTAGE or disadvantage or gift_dis or bool(hinders))
        gift_notes = [*gift_notes, *(f"Advantage: {n}." for n in helps), *(f"Disadvantage: {n}." for n in hinders)]
        penalty = d20_penalty(c)
        extra = (("Exhaustion", penalty),) if penalty else ()
        if gift_bonus:
            extra = (*extra, ("Gift", gift_bonus))
        if c.character is not None:
            ch = c.character
            if c.id in self.wild_forms and ability in PHYSICAL:  # Wild Shape: the Beast's Str/Dex/Con
                ch = replace(ch, ability_scores={**ch.ability_scores, **{a: c.ability_scores[a] for a in PHYSICAL}})
                own = skill_bonus(srd, ch, skill) if skill else modifier(ch.ability_scores[ability])
                listed = beast_skill(srd, self.wild_forms[c.id].beast, skill)
                if listed is not None and listed > own:  # the stat block's skill bonus, if higher
                    extra = (*extra, (f"{srd.monster(self.wild_forms[c.id].beast)['name']}'s skill", listed - own))
            result = ability_check(srd, ch, ability, skill=skill, dc=dc, rng=self.rng, mode=mode,
                                   extra_parts=extra, rescue_die=self._held_die(c.id))
            if any(label == "Bardic Inspiration" for label, _ in result.parts):
                del self.inspiration[c.id]
            result = self._swagger(srd, c, result)
            return replace(result, notes=(*result.notes, *gift_notes)) if gift_notes else result
        record = srd.monster(c.monster_index)
        listed = {p["proficiency"]["index"]: p["value"] for p in record.get("proficiencies", [])}
        mod = modifier(c.ability_scores[ability])
        if c.check_bonuses:
            mod = c.check_bonuses[ability]
        parts = [(ABILITY_NAMES[ability], mod)]
        if f"skill-{skill}" in listed:
            parts.append((PROFICIENCY, listed[f"skill-{skill}"] - mod))
        parts.extend(extra)
        d20 = roll(DiceExpr(1, 20), self.rng, mode)
        bonus = sum(v for _, v in parts)
        total = d20.total + bonus
        if total < dc and self._held_die(c.id):          # Bardic Inspiration
            helped = rescue_roll(self._held_die(c.id), self.rng)
            del self.inspiration[c.id]
            parts, bonus, total = [*parts, ("Bardic Inspiration", helped)], bonus + helped, total + helped
        return CheckResult("check", ability, skill, dc, d20, bonus, total, total >= dc, tuple(parts))

    def save(self, srd: Srd, combatant_id: str, ability: str, dc: int) -> SaveResult:
        """A saving throw the DM calls for (a trap, a hazard); a held Bardic Inspiration die helps on a failure."""
        c = self._get(combatant_id)
        result = combatant_save(c, ability, dc, self.rng, dodging=self.turns[c.id].dodging,
                                rescue_die=self._held_die(c.id))
        if result.rescue:
            del self.inspiration[c.id]
        return result

    def hide(self, srd: Srd, *, concealed: bool | None = None, bonus: bool = False) -> CheckResult:
        """The Hide action (or a Bonus Action with Cunning Action). On a board, the board decides whether the
        hider is out of every enemy's sight; without one, the caller says (`concealed`)."""
        c = self.actor
        self._gift_hide_check(c)
        tip = ""
        if self.board is not None:
            ok, why = self.can_hide(srd, c.id)
            tip = self.teach("hide")  # given with the refusal, if that is where the rule first comes up
            if not ok:
                raise ActionError(f"{why} {tip}".rstrip())
        elif concealed is None:
            raise ActionError("Say whether the hider has cover or heavy obscurement (no board).")
        elif not concealed:
            raise ActionError("You need cover or heavy obscurement to hide.")
        if bonus:
            self._cunning_action("hide")
        self.use("bonus_action" if bonus else "action")
        was_hidden = c.id in self.hide_totals
        result = self._skill_check(srd, c, "dex", "stealth", HIDE_DC)
        if result.success:
            add_condition(c, "invisible")
            self.hide_totals[c.id] = result.total
            if not was_hidden:  # hiding again doesn't tell the other side where you are now
                self._note_hidden(c.id)
        return replace(result, notes=(tip, *result.notes)) if tip else result

    def search(self, srd: Srd, hidden_id: str) -> CheckResult:
        """The Search action: a Wisdom (Perception) check against the hider's Stealth total. Disadvantage when
        the hider is in dim light, as the searcher sees it."""
        hidden = self._get(hidden_id)
        dim = self._search_in_dim(srd, self.current, hidden_id)
        self.use("action")
        dc = self.hide_totals.get(hidden_id, 10)
        result = self._skill_check(srd, self.actor, "wis", "perception", dc,
                                   disadvantage=dim or hard_to_spot(hidden) > 0)
        if result.success and hidden_id in self.hide_totals:
            self._end_hiding(hidden.id)
        tip = self.teach("dim") if dim else ""
        return replace(result, notes=(tip,)) if tip else result

    # --- spells --------------------------------------------------------
    def cast(self, srd: Srd, spell: str, *, targets: list[str] | None = None, slot_level: int | None = None,
             within_5ft: bool = False, caster_id: str | None = None, free: bool = False,
             metamagic: dict | None = None, at: str | None = None, aim: str | None = None,
             item_level: int | None = None, on_action=None) -> SpellResult:
        """Cast a prepared spell or known cantrip. Every check runs before anything is spent.
        `at` / `aim`: on a battle board, where an area spell goes (a square, or a direction from the caster);
        the area then picks the targets. `free`: a Ranger's Hunter's Mark through Favored Enemy, with no slot.
        `metamagic`: Sorcerer options, e.g. {"quickened": True, "heightened": "goblin-1", "careful": ["Mei"],
        "transmuted": "cold"}. `item_level`: a wand or scroll casts it at this level, with its own numbers and no slot.
        `on_action`: called once the casting has passed every check and taken its action; it may still stop it."""
        caster = self._get(caster_id or self.current)
        targets = list(targets or [])
        if (at is not None or aim is not None) and self.board is None:
            raise SpellError("at= and aim= need a battle board.")
        ch = caster.character
        if caster.kind != "character" or ch is None:
            raise SpellError(f"{caster.name} has no spellcasting sheet; monster spells are actions.")
        if "rage" in caster.effects:
            raise SpellError("You can't cast spells while raging.")
        if caster.id in self.wild_forms:
            raise SpellError(f"{caster.name} can't cast spells in Wild Shape.")
        p = spell_profile(srd, spell)
        self._castable_now(p, targets, caster, item_level is not None)
        if FROZEN in caster.effects and p.kind in ("attack", "save", "auto_damage"):
            raise SpellError(f"The clock has stopped: {caster.name} can't attack or deal damage this turn.")
        if STATUE in caster.effects and p.kind == "attack":
            raise SpellError(f"{caster.name} stands like a statue and can't attack.")
        again = item_level is None and self._strikes_again(caster, p, slot_level, metamagic)
        if free:
            self._free_cast_ready(srd, caster, p)
        if again:
            slot, item_level = self.concentration[caster.id].slot, self.concentration[caster.id].item_level
        elif item_level is not None:
            slot = item_level
        elif p.level == 0:
            if not knows_cantrip(srd, ch, p.index):
                raise SpellError(f"{p.name} is not one of {ch.name}'s cantrips.")
            if slot_level not in (None, 0):
                raise SpellError(f"{p.name} is a cantrip; cantrips don't use spell slots.")
            slot = 0
        else:
            if p.index not in ch.prepared_spells and p.index not in always_prepared(srd, ch):
                raise SpellError(f"{p.name} is not prepared. Prepared: "
                                 f"{', '.join(srd.spell(s)['name'] for s in ch.prepared_spells) or 'none'}.")
            if slot_level is None:
                slot = max(max_slots(srd, ch), default=p.level) if is_pact_caster(ch) and not free else p.level
            else:
                slot = slot_level
            if free:
                pass  # no slot: Favored Enemy pays for it
            elif slot < p.level:
                raise SpellError(f"{p.name} is a level {p.level} spell; it can't use a level {slot} slot.")
            else:
                left = slots_left(srd, ch)
                if not left and p.index in ch.dark_spells:
                    self._free_cast_ready(srd, caster, p)       # no slots at all: only the free casting there was
                if slot not in left:
                    raise SpellError(f"{ch.name} has no level {slot} spell slots.")
                if left[slot] == 0:
                    raise SpellError(f"{ch.name} has no level {slot} spell slots left.")
                if caster.id in self._slot_spent:
                    raise SpellError("You can expend only one spell slot per turn; cast a cantrip instead.")
                if caster.id in self._quickened:
                    raise SpellError("After a Quickened spell, no level 1+ spell can be cast this turn.")
        if p.index == "divine-smite":
            raise SpellError("Divine Smite lands right after a melee hit: use smite() instead of cast().")
        if p.index == HEX:
            self._hex_ready(targets)
        if p.index == "hunters-mark":
            if len(targets) != 1:
                raise SpellError("Hunter's Mark marks one creature; name exactly one.")
            marked = self._get(targets[0])
            if marked.dead or marked.hp == 0:
                raise SpellError(f"{marked.name} is already down; mark another creature.")
        if p.index == "spare-the-dying":
            if len(targets) != 1:
                raise SpellError("Spare the Dying touches one creature; name exactly one.")
            patient = self._get(targets[0])
            if patient.dead:
                raise SpellError(f"{patient.name} is dead; Spare the Dying can't help.")
            if patient.hp > 0:
                raise SpellError(f"{patient.name} isn't at 0 hit points.")
        if p.casting == "long":
            raise SpellError(f"{p.name} takes longer than a turn to cast; it can't be cast in a fight.")
        if len(set(targets)) != len(targets):
            raise SpellError("A creature is listed twice; name each target once.")
        area_mode = self.board is not None and p.area is not None and p.kind == "save"
        area_cast = None
        # the area is placed before Metamagic is checked, so Careful and Heightened can name who it caught;
        # Distant's longer range counts here, and check_metamagic still refuses it if the caster lacks it
        reach = self._spell_range(caster, p, distant=_wants(metamagic, "distant"))
        if area_mode:
            squares, origin, aimed = self._place_area(srd, caster, p, at=at, aim=aim, range_ft=reach)
            area_cast = self._area_catch(caster, p, squares, origin, aimed)
            targets = self._area_targets(caster, p, area_cast, targets)
            area_bonus, area_cover_notes = self._area_save_cover(p, area_cast, targets)
        elif p.index in BOONS:
            targets = self._boon_targets(caster, p, targets, slot, int(_wants(metamagic, "twinned")))
        mm_keys, mm_cost = check_metamagic(srd, ch, p, metamagic, targets) if metamagic else ((), 0)
        mm = {metamagic_key(k): v for k, v in (metamagic or {}).items()}
        if "quickened" in mm_keys and caster.id in self._slot_spent:
            raise SpellError("Quickened Spell can't be used after casting a level 1+ spell this turn.")
        zone_place = light_place = None
        if self.board is not None and p.index in ZONE_SPELLS:
            zone_place = self._place_area(srd, caster, p, at=at, aim=aim, range_ft=reach)
        elif self.board is not None and p.index == "light" and aim is None:
            light_place = self._place_light(caster, p, at, reach)
        elif not area_mode and (aim is not None or (at is not None and p.index != "light")):
            raise SpellError(f"{p.name} has no area to place; name its targets instead.")
        if p.kind in ("attack", "save", "heal", "auto_damage"):
            if not targets and not area_mode:
                raise SpellError(f"{p.name} needs a target.")
            if p.kind in ("attack", "auto_damage"):
                limit = projectile_count(p, slot_level=slot, character_level=ch.level)
            elif p.max_targets is not None:
                limit = p.max_targets + p.per_slot_targets * (max(0, slot - p.level) + ("twinned" in mm_keys))
            else:
                limit = None
            if limit is not None and len(targets) > limit:
                if limit == 1:
                    raise SpellError(f"{p.name} has one target; you named {len(targets)}.")
                raise SpellError(f"{p.name} can target at most {limit} creatures here; you named {len(targets)}.")
        resolved = [self._get(t) for t in targets]
        if again:
            self._weapon_ready(caster, p, targets)
        lines = self._spell_lines(srd, caster, p, resolved, reach, within_5ft) if not area_mode else SpellLines()
        kind = "bonus_action" if "quickened" in mm_keys else p.casting
        self.use(kind, caster.id)  # raises before anything is spent if the action is gone
        if on_action is not None:
            on_action()
        if "quickened" in mm_keys:
            self._quickened.add(caster.id)
        if free:
            caster.character = ch = spend(srd, ch, free_cast(srd, ch, p.index)[1])
        elif slot and not again and item_level is None:
            caster.character = ch = expend_slot(srd, ch, slot)
            self._slot_spent.add(caster.id)
        paid: list[str] = []
        if mm_cost:
            for key in mm_keys:
                caster.character = ch = spend(srd, ch, "sorcery-points", METAMAGIC[key].cost)
                left = uses_left(srd, ch)["sorcery-points"]
                cost = METAMAGIC[key].cost
                paid.append(f"🔮 {METAMAGIC[key].name} (-{cost} Sorcery Point{'s' if cost > 1 else ''}, {left} left).")
        paid += [MM_NOTES[k] for k in mm_keys if k in MM_NOTES]
        area = (area_cast, area_bonus, area_cover_notes) if area_mode else None
        return self._spell_lands(
            srd, caster, p, resolved, slot, lines, area=area, zone=zone_place, light=light_place, paid=paid,
            again=again, free=free or item_level is not None, item_level=item_level,
            extended="extended" in mm_keys,
            careful=frozenset(mm.get("careful", ()) if "careful" in mm_keys else ()),
            heightened=mm.get("heightened") if "heightened" in mm_keys else None,
            empowered=max(1, modifier(ch.ability_scores["cha"])) if "empowered" in mm_keys else 0,
            seeking="seeking" in mm_keys, transmute=mm.get("transmuted") if "transmuted" in mm_keys else None)

    def _spell_lines(self, srd: Srd, caster: Combatant, p: SpellProfile, resolved: list[Combatant], reach: int | None,
                     within_5ft: bool) -> SpellLines:
        """What stands between the caster and each target it names: range, cover and sight, from the board. A target
        it can't reach raises SpellError."""
        if self.board is None:
            return SpellLines(within_5ft)
        disadvantage: tuple[str, ...] = ()
        covers: dict = {}
        sight: dict = {}
        for t in resolved:  # checked first, so no later refusal gives away where it is
            if t.id in self.hide_totals and t.side != caster.side:
                raise SpellError(f"You can't see {t.name}; it's hidden.")
        if reach:
            for t in resolved:
                d = self.board.distance_between(caster.id, t.id)
                if d > reach:
                    raise SpellError(f"{t.name} is {d} ft away, out of {p.name}'s range ({reach} ft).")
        within_5ft = bool(resolved) and all(self.board.distance_between(caster.id, t.id) <= 5 for t in resolved)
        if p.attack == "ranged" and not within_5ft and self._threatened(caster):
            disadvantage = (f"an enemy is within 5 feet of {caster.name}",)
        for t in resolved:  # total cover: a spell can't target what it has no line to
            if t.id != caster.id:
                found = self._cover(caster, t)
                if found.level == "total":
                    raise SpellError(f"{t.name} has total cover from {caster.name}.")
                if p.kind == "attack":
                    covers[t.id] = found
                    sight[t.id] = self._sight(srd, caster, t)
        return SpellLines(within_5ft, disadvantage, covers, sight)

    def _spell_lands(self, srd: Srd, caster: Combatant, p: SpellProfile, resolved: list[Combatant], slot: int,
                     lines: SpellLines, *, area: tuple | None = None, zone: tuple | None = None, light=None,
                     paid: list[str] | None = None, again: bool = False, free: bool = False, extended: bool = False,
                     innate: bool = False, item_level: int | None = None, **options) -> SpellResult:
        """A spell that has been paid for takes effect: rolls, damage, conditions and concentration. The same for a
        character and a monster. `area`: (AreaCast, save bonuses, cover notes); `options` go to resolve_spell."""
        hp_before = {t.id: t.hp for t in resolved}
        area_cast, area_bonus, area_cover_notes = area or (None, None, [])
        notes: list[str] = ([*area_cast.notes, *area_cover_notes, *(x for x in (self.teach("area"),) if x)]
                            if area_cast else [])
        wand = caster.character is not None and gear.spell_attack_bonus(caster.character)
        for tid, found in lines.cover.items():
            if wand and found.level == "half":
                continue                                  # the Wand of the War Mage ignores it
            notes += self._cover_notes(caster, self.combatants[tid], found)
        if any(adv or dis for adv, dis in lines.sight.values()):
            notes += [x for x in (self.teach("unseen"),) if x]
        notes += paid or []
        ended = None
        if p.concentration and caster.id in self.concentration and not again:  # starting another ends the first
            ended = self.concentration[caster.id].spell
            notes += self.end_concentration(caster.id, f"{caster.name} starts concentrating on {p.name}.")
        outcomes, shared, spell_notes, dc = ([], None, [p.rules_text], None) if area and not resolved else resolve_spell(
            srd, caster, p, resolved, slot=slot, rng=self.rng, within_5ft=lines.within_5ft,
            dodging={t.id: self.turns[t.id].dodging for t in resolved}, nonlethal=self.nonlethal,
            with_slot=bool(slot) and not free, rescue_die=self._held_die(caster.id) if p.kind == "attack" else None,
            dc_bonus=1 if caster.id in self.innate and item_level is None else 0, item_level=item_level,
            advantage_from=(f"{caster.name}'s Innate Sorcery",) if caster.id in self.innate else (),
            disadvantage_from=lines.disadvantage,
            cover_bonus={tid: 0 if wand and c.level == "half" else COVER_BONUS[c.level]
                         for tid, c in lines.cover.items()},
            target_advantage={tid: adv for tid, (adv, _) in lines.sight.items()},
            target_disadvantage={tid: dis for tid, (_, dis) in lines.sight.items()},
            save_bonus=area_bonus, hexed=self.hexes.get(caster.id),
            rescue_dice={t.id: self._held_die(t.id) for t in resolved if self._held_die(t.id)}, **options)
        notes += spell_notes
        if innate and any(o.save is not None and self.combatants[o.target_id].character for o in outcomes):
            notes += [x for x in (self.teach("save"),) if x]
        held, held_notes = self._hold(p, outcomes)
        snared, snare_notes = self._snare(p, outcomes)
        held += snared
        held_notes += snare_notes
        notes += held_notes + self._drain(caster, p, outcomes) + self._shows_itself(caster.id)
        notes += self._revive(p, caster, resolved, item_level is not None)
        boons, boon_notes = self._bestow(p, resolved)
        held += boons
        notes += boon_notes
        if p.index == "spare-the-dying":
            from isekai_dm.combat.hp import stabilize
            stabilize(resolved[0])
            notes.append(f"{resolved[0].name} is stable.")
        if self.board is not None:  # Repelling Blast pushes for real on a board
            outcomes = [replace(o, notes=tuple(self.push(o.target_id, caster.id, 10)
                                               if n.endswith(" is pushed 10 feet away.") else n for n in o.notes))
                        for o in outcomes]
        if self.board is not None and p.index == "light":
            notes += self._shine_light(caster, p, light)
        if area and "pushed 10 feet away from you" in p.rules_text:  # Thunderwave
            outcomes = [replace(o, notes=(*o.notes, self.push(o.target_id, caster.id, 10)))
                        if o.save is not None and not o.save.success and not self.combatants[o.target_id].dead
                        else o for o in outcomes]
        for o in outcomes:
            if o.save is not None and o.save.rescue:
                notes.append(self._rescue_note(self.combatants[o.target_id], o.save.rescue))
        rescued = next((o.rescue for o in outcomes if o.rescue), 0)
        if rescued:
            notes.append(self._rescue_note(caster, rescued))
        if caster.id in self.hide_totals and (p.kind == "attack" or "V" in srd.spell(p.index).get("components", [])):
            self._end_hiding(caster.id)  # an attack roll or a Verbal component gives you away
        holds = [(o.target_id, c) for o in outcomes for c in o.conditions] + held
        started = p.concentration and caster.conscious and not again and (p.index not in HOLDERS or bool(holds))
        if started:
            self.concentration[caster.id] = Concentration(
                caster.id, p.index, p.name, holds,
                p.save_ability, casting_numbers(srd, caster, p.index, item_level).dc if p.index == SPIRITS else dc, p.repeat_save, slot=slot,
                extended=extended, item_level=item_level)
            notes.append(f"🔮 {caster.name} is concentrating on {p.name}.")
            if zone is not None:
                notes += self._open_zone(srd, caster, p, zone[0], zone[1])
            if p.index == "hunters-mark" and resolved:
                notes += self._place_mark(srd, caster, resolved[0])
            if p.index == HEX:
                self.hexes[caster.id] = resolved[0].id
                notes.append(f"🟣 {resolved[0].name} is hexed.")
        if p.index == WEAPON and self.board is not None and caster.id in self.concentration:
            self.concentration[caster.id].spot = self.board.positions.get(resolved[0].id)
        if p.ends_next_turn and not p.concentration:
            self.timed_effects += [{"caster": caster.id, "target": o.target_id, "condition": cond,
                                    "armed": caster.id != self.current, "spell": p.name}
                                   for o in outcomes for cond in o.conditions]
        for o in outcomes:
            if o.damage is not None:
                notes += self.after_damage(o.target_id, o.damage)
        for t in resolved:
            notes += self._dark_ones_blessing(caster, t, hp_before[t.id])
            if hp_before[t.id] > 0:
                notes += self._grave_dirt(caster, t)
        notes += self._drain_gifts()
        notes += self._grapple_lapses()
        return SpellResult(caster.id, p, slot, tuple(outcomes), shared, started, ended, tuple(notes), dc, again, free, innate)

    def end_concentration(self, caster_id: str, reason: str = "") -> list[str]:
        """End a concentration spell and the conditions it imposed."""
        conc = self.concentration.pop(caster_id, None)
        if conc is None:
            return []
        if conc.spell == FOCUS:
            self._lose_focus(self.combatants[caster_id])
        if conc.spell == "hunters-mark":
            self.marks.pop(caster_id, None)
        if conc.spell == HEX:
            self.hexes.pop(caster_id, None)
        for target_id, cond in conc.effects:
            target = self.combatants.get(target_id)
            if target is not None:
                self._lift(target, cond)
        caster = self.combatants[caster_id]
        notes = [reason] if reason else []
        return [*notes, f"🔮 {caster.name}'s concentration breaks: {conc.name} ends.",
                *self._close_zones(caster_id, conc.spell)]

    def after_damage(self, target_id: str, report: DamageReport) -> list[str]:
        """After damage: a last-stand Gift first, then concentration (a Constitution save, or it ends if the caster is
        down or Incapacitated)."""
        c, fell = self._get(target_id), report.dropped_to_zero or report.knocked_out
        if fell:
            self._hexed_falls(target_id)
        stand = self._gift_last_stand(c) if report.dropped_to_zero else []
        stand += self._on_the_brink(c) if fell else []
        return (stand + self._after_damage(target_id, report) + self._unbowed(c, report)
                + (self._tide_returns(c) if fell else []) + self._grapple_lapses())

    def _after_damage(self, target_id: str, report: DamageReport) -> list[str]:
        c = self._get(target_id)
        if c.hp == 0 or c.dead:  # a creature that falls is no longer hiding
            self._end_hiding(c.id)
        rage_notes: list[str] = []
        if target_id in self.turned and report.taken > 0:  # damage breaks Turn Undead
            rage_notes += self._free_turned(target_id)
        if report.taken > 0:
            rage_notes += self._wakes(c)
        rage_notes += self._turn_undead_lapses()
        rage_notes += self._wild_shape_lapses()
        if target_id in self.rage_added and (c.dead or "incapacitated" in c.conditions):
            rage_notes = self.end_rage(target_id, "")
        if report.dropped_to_zero:
            self._drops[c.id] = self._drops.get(c.id, 0) + 1  # Dark One's Blessing counts each drop once
            rage_notes += self._blessings_nearby(c)
        conc = self.concentration.get(target_id)
        if conc is None:
            return rage_notes
        if c.dead or "incapacitated" in c.conditions:
            return rage_notes + self.end_concentration(target_id, f"{c.name} can't keep concentrating.")
        if report.taken - report.absorbed_by_temp <= 0:
            return rage_notes
        dc = min(CONCENTRATION_DC_MAX, max(CONCENTRATION_DC_MIN, report.taken // 2))
        save = combatant_save(c, "con", dc, self.rng, rescue_die=self._held_die(c.id), harm=True,
                              advantage_from=tuple(why for why, on in (
                                  (f"{c.name}'s Extended Spell", conc.extended),
                                  (f"{c.name}'s Eldritch Mind", c.character is not None
                                   and has_invocation(c.character, "eldritch-mind"))) if on))
        shown = "automatic failure" if save.auto_fail else save.shown
        notes = [f"{c.name} makes a Constitution save to keep concentrating on {conc.name}: {shown} vs DC {dc}."]
        if save.rescue:
            notes.append(self._rescue_note(c, save.rescue))
        steadied = self._steady(c, save)
        if not save.success and save.total + steadied < dc:
            notes += self.end_concentration(target_id)
        return notes

    def _expire_timed(self, combatant_id: str) -> list[str]:
        """End conditions that last until the end of the caster's next turn."""
        notes: list[str] = []
        for effect in list(self.timed_effects):
            if effect["caster"] != combatant_id:
                continue
            if not effect["armed"]:  # the casting turn itself is ending
                effect["armed"] = True
                continue
            target = self.combatants[effect["target"]]
            if effect["condition"] in target.conditions:
                remove_condition(target, effect["condition"])
                notes.append(f"{effect['spell']} wears off: {target.name} is no longer "
                             f"{effect['condition'].title()}.")
            self.timed_effects.remove(effect)
        return notes

    def _repeat_saves(self, combatant_id: str) -> list[str]:
        """At the end of its turn, a creature held by a repeat-save spell saves again; success frees it."""
        c = self.combatants[combatant_id]
        notes: list[str] = []
        for conc in self.concentration.values():
            if not conc.repeat_save or conc.dc is None or c.dead or not self._may_save_again(conc, c):
                continue
            for target_id, cond in list(conc.effects):
                if target_id != combatant_id or cond not in c.conditions | c.effects:
                    continue
                helps, _ = spell_save_edges(load_srd(), c, spell_profile(load_srd(), conc.spell))
                save = combatant_save(c, conc.save_ability, conc.dc, self.rng, rescue_die=self._held_die(c.id),
                                      advantage_from=helps)
                shown = "automatic failure" if save.auto_fail else save.shown
                if save.rescue:
                    notes.append(self._rescue_note(c, save.rescue))
                if save.success:
                    conc.effects.remove((target_id, cond))
                    self._lift(c, cond)
                    notes.append(f"{c.name} repeats the save against {conc.name}: {shown} vs DC {conc.dc}. "
                                 f"Success: no longer {EFFECT_WORDS.get(cond, cond.title())}.")
                else:
                    notes.append(f"{c.name} repeats the save against {conc.name}: {shown} vs DC {conc.dc}. "
                                 f"Still {EFFECT_WORDS.get(cond, cond.title())}.")
        self._drop_empty_holds()
        return notes
