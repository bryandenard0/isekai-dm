"""Which spell a monster casts, and at whom. The rules are few and in a fixed order, so a player can learn them. Nothing
here rolls dice or changes the encounter."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.areas import DIRECTIONS
from isekai_dm.combat.blessings import BLESSED
from isekai_dm.combat.board import BoardError, Square, shortest_path
from isekai_dm.combat.casting import MonsterSpell, monster_spells, spell_save_edges, uses_left_today
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.holding import DROWSY, GROVELING, HOLDERS, WEAPON
from isekai_dm.combat.lasting import SLOW, SPIRITS, SPIRITS_FEET
from isekai_dm.combat.sight import can_see
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

AREAS = (SPIRITS, "entangle", "sleep", "thunderwave")      # in the order a caster thinks of them
REFUSALS = (ActionError, SpellError, BoardError)


@dataclass(frozen=True)
class CastPlan:
    spell: str
    targets: tuple[str, ...] = ()
    at: str | None = None
    aim: str | None = None
    move: str | None = None               # walk to this square first (Spirit Guardians)


# --- what the caster has, and whom it sees --------------------------------------------------------------------------
def _ready(enc, srd: Srd, me: Combatant, casting: str) -> dict[str, tuple[MonsterSpell, SpellProfile]]:
    """The spells it can cast now with this kind of action, without letting go of one it holds."""
    if me.character is not None or enc.board is None or me.id not in enc.board.positions:
        return {}
    turn, out = enc.turns[me.id], {}
    if not getattr(turn, casting):
        return out
    for s in monster_spells(srd, me):
        if s.casting != casting:
            continue
        p = spell_profile(srd, s.index)
        conc = enc.concentration.get(me.id)
        if conc is not None and conc.spell in HOLDERS and not conc.effects:      # everyone shook it off
            conc = None
        again = conc is not None and conc.spell == s.index == WEAPON
        if not again and (not uses_left_today(srd, me, s) or (p.concentration and conc is not None)):
            continue
        out[s.index] = (s, p)
    return out


def _seen(enc, srd: Srd, me: Combatant) -> list[Combatant]:
    """The foes still up that it can see, nearest first. All Eyes leaves only one."""
    only = enc.drawn_to(me.id)
    foes = [c for c in _standing(enc, me) if (only is None or c.id == only) and c.id not in enc.hide_totals
            and can_see(enc, srd, me.id, c.id) and enc._cover(me, c).level != "total"]
    return sorted(foes, key=lambda c: (enc.board.distance_between(me.id, c.id), c.hp, c.name))


def _standing(enc, me: Combatant) -> list[Combatant]:
    return [c for c in enc.combatants.values() if c.side != me.side and c.conscious and c.id in enc.board.positions]


def _friends(enc, me: Combatant, feet: int) -> list[Combatant]:
    return [c for c in enc.combatants.values() if c.side == me.side and c.id != me.id and c.conscious
            and c.id in enc.board.positions and enc.board.distance_between(me.id, c.id) <= feet
            and enc._cover(me, c).level != "total"]


def _most_hurt(c: Combatant) -> tuple:
    return c.hp / max(1, c.max_hp), c.hp, c.name


# --- rule 2: areas ---------------------------------------------------------------------------------------------------
def _open_to(srd: Srd, p: SpellProfile, c: Combatant) -> bool:
    """Whether the area would do anything new to this foe."""
    if p.index == "entangle":
        return "restrained" not in c.conditions
    if p.index == "sleep":
        return DROWSY not in c.effects and "incapacitated" not in c.conditions and not spell_save_edges(srd, c, p)[1]
    return True


def _worth_it(caught: int, standing: int) -> bool:
    return caught >= 2 or caught == standing == 1


def _area_plan(enc, srd: Srd, me: Combatant, p: SpellProfile) -> CastPlan | None:
    if p.index == SPIRITS:
        return _spirits_plan(enc, srd, me)
    foes = {c.id for c in _seen(enc, srd, me) if _open_to(srd, p, c)}
    board, here = enc.board, enc.board.positions[me.id]
    if not foes:
        return None
    if p.range_ft:
        spots = [Square(c, r) for c in range(board.width) for r in range(board.height)]
        spots.sort(key=lambda sq: (board.distance(here, sq), sq.col, sq.row))
        tries = [{"at": str(sq), "aim": None} for sq in spots if board.distance(here, sq) <= p.range_ft]
    else:
        tries = [{"at": None, "aim": aim} for aim in DIRECTIONS]
    best, most = None, 0
    for place in tries:
        try:
            squares, origin, aimed = enc._place_area(srd, me, p, range_ft=p.range_ft, **place)
        except REFUSALS:
            continue
        caught = enc._area_catch(me, p, squares, origin, aimed).caught
        if not p.of_choice and any(enc.combatants[c].side == me.side for c in caught):
            continue
        hit = tuple(c for c in caught if c in foes)
        if len(hit) > most:
            best, most = CastPlan(p.index, hit if p.of_choice else (), **place), len(hit)
    return best if _worth_it(most, len(_standing(enc, me))) else None


def _spirits_plan(enc, srd: Srd, me: Combatant) -> CastPlan | None:
    """Spirit Guardians goes where it goes: the square within this turn's movement with the most foes around it. The
    caster saves it for when it is Bloodied: opened with, it wins the fight by itself (test_caster_balance)."""
    if not me.bloodied:
        return None
    board, here = enc.board, enc.board.positions[me.id]
    foes = [board.positions[c.id] for c in _seen(enc, srd, me)]
    left, drag = enc.turns[me.id].movement, enc._drag_cost(me)
    best = (-_count(board, here, foes), 0, 0, here.col, here.row)
    for col in range(board.width):
        for row in range(board.height):
            sq = Square(col, row)
            n = _count(board, sq, foes)
            if (n < -best[0] or board.distance(here, sq) > left or board.terrain_at(sq) == "wall"
                    or board.occupant(sq) is not None):
                continue
            found = shortest_path(board, here, sq, blocked=enc._enemy_squares(me), extra=drag)
            if found and found[0] <= left:
                best = min(best, (-n, found[0], abs(col - here.col) + abs(row - here.row), col, row))
    if not _worth_it(-best[0], len(_standing(enc, me))):
        return None
    goal = Square(best[3], best[4])
    return CastPlan(SPIRITS, move=None if goal == here else str(goal))


def _count(board, sq: Square, foes: list[Square]) -> int:
    return sum(board.distance(sq, f) <= SPIRITS_FEET for f in foes)


# --- the action --------------------------------------------------------------------------------------------------------
def action_plans(enc, srd: Srd, me: Combatant) -> Iterator[CastPlan]:
    """Rules 2 and 3, before any attack: an area worth casting, then Hold Person."""
    ready = _ready(enc, srd, me, "action")
    for index in AREAS:
        if index in ready:
            plan = _area_plan(enc, srd, me, ready[index][1])
            if plan is not None:
                yield plan
    if "hold-person" in ready:
        p = ready["hold-person"][1]
        foes = [c for c in _in_range(enc, srd, me, p) if "paralyzed" not in c.conditions]
        for c in sorted(foes, key=lambda c: c.save_bonuses["wis"]):        # the sort keeps the nearest first
            yield CastPlan("hold-person", (c.id,))


def _in_range(enc, srd: Srd, me: Combatant, p: SpellProfile) -> list[Combatant]:
    return [c for c in _seen(enc, srd, me) if enc.board.distance_between(me.id, c.id) <= (p.range_ft or 0)]


def choose_action_spell(enc, srd: Srd, me: Combatant) -> CastPlan | None:
    return next(action_plans(enc, srd, me), None)


def fallback_plans(enc, srd: Srd, me: Combatant) -> Iterator[CastPlan]:
    """Rule 5, when it can't attack anyone this turn: Command, or Invisibility."""
    ready = _ready(enc, srd, me, "action")
    if "command" in ready:
        for c in _in_range(enc, srd, me, ready["command"][1]):
            if GROVELING not in c.effects:
                yield CastPlan("command", (c.id,))
    if "invisibility" in ready and "invisible" not in me.conditions:
        yield CastPlan("invisibility", (me.id,))


# --- the Bonus Action ---------------------------------------------------------------------------------------------------
def choose_bonus_spell(enc, srd: Srd, me: Combatant, after: bool = False) -> CastPlan | None:
    """Rule 1 before the action, rule 6 after it. A slowed caster keeps its one action for the bigger thing."""
    ready = _ready(enc, srd, me, "bonus_action")
    if after:
        return _weapon_plan(enc, srd, me, ready)
    if SLOW in me.effects:
        return None
    if "healing-word" in ready:
        hurt = [c for c in [me, *_friends(enc, me, ready["healing-word"][1].range_ft)] if c.hp * 2 <= c.max_hp]
        if hurt:
            return CastPlan("healing-word", (min(hurt, key=_most_hurt).id,))
    if "bless" in ready and SPIRITS not in _ready(enc, srd, me, "action"):
        friends = [c for c in _friends(enc, me, ready["bless"][1].range_ft) if BLESSED not in c.effects]
        friends.sort(key=lambda c: (enc.board.distance_between(me.id, c.id), c.name))
        if friends and _standing(enc, me):
            return CastPlan("bless", (me.id, *(c.id for c in friends[:2])))
    return None


def _weapon_plan(enc, srd: Srd, me: Combatant, ready: dict) -> CastPlan | None:
    if WEAPON not in ready:
        return None
    foes = [c for c in _in_range(enc, srd, me, ready[WEAPON][1]) if enc._weapon_reaches(me.id, c.id)]
    return CastPlan(WEAPON, (min(foes, key=_most_hurt).id,)) if foes else None
