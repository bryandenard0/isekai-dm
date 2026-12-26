"""The buttons under "What can I do?": a turn built by pressing. Each kind of action is a short chain of questions (which
weapon, then which enemy) that ends in the same plan step its slash command makes. Nothing is kept between presses: a
button carries the answers so far, and the chain is asked again from the start."""
from __future__ import annotations

import hashlib
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from isekai_dm.bot.fights import (
    GRIPS,
    KIND_TO_ALLIES,
    Fight,
    FightError,
    _harmful,
    attack_names,
    castable,
    fighter_of,
    plan_digest,
)
from isekai_dm.bot.options import (
    BONUS,
    EXTRA,
    MAIN,
    ONE_ATTACK,
    WHOLE_TURN,
    ability_branch,
    attack_reach,
    item_cost,
    visible_foes,
)
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import (
    HOUND_ORDERS,
    NEXT_ATTACK,
    NEXT_SPELL,
    ON_HIT,
    Ability,
    abilities_for,
    ability_uses,
)
from isekai_dm.combat.area_spells import ZONE_SPELLS, is_self_area
from isekai_dm.combat.areas import DIRECTION_WORDS, area_squares
from isekai_dm.combat.blessings import BOONS
from isekai_dm.combat.board import BoardError, Square, cheapest_path, neighbors, reachable, shortest_path
from isekai_dm.combat.class_features import attacks_per_action
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.combat.item_use import POTIONS, usable_items
from isekai_dm.combat.lasting import STRIKES_AGAIN
from isekai_dm.present.board_text import _hidden_spots
from isekai_dm.rules import gear
from isekai_dm.rules.features import free_cast, uses_left
from isekai_dm.rules.items import item_name
from isekai_dm.rules.spellcasting import is_pact_caster, slots_left
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

PAGE = 20                       # choices on one message: Discord takes 25 buttons, and some are for getting around
LABEL = 80                      # Discord's limit for a button's words
SLOT_AMOUNTS = {"regain-inspiration", "divine-smite", "convert-spell-slot"}    # their number is a slot's level
ACTIONS = ("dash", "disengage", "dodge", "hide", "search", "help", "escape")     # each takes the whole action
PLAIN_ACTIONS = (("Dash", "dash"), ("Disengage", "disengage"), ("Dodge", "dodge"), ("Hide", "hide"))


@dataclass(frozen=True)
class Choice:
    label: str
    value: Any


@dataclass(frozen=True)
class Question:
    text: str
    choices: tuple[Choice, ...] = ()
    typed: bool = False          # a square can be typed instead


Script = Generator[Question, Any, dict]


def token(c: Choice) -> str:
    """A choice's short name in a button's id. It comes from what it stands for, so it never slips to a neighbor."""
    return hashlib.sha1(repr(c.value).encode()).hexdigest()[:6]


def stamp(fight: Fight) -> str:
    """Tells this round of this fight from every other."""
    return hashlib.sha1(repr((fight.party, fight.round, sorted(fight.enc.combatants))).encode()).hexdigest()[:6]


def plan_mark(fight: Fight, player: str) -> str:
    return plan_digest(fight.plans.get(fight.fighters[player], []))


def pages(q: Question) -> int:
    return max(1, -(-len(q.choices) // PAGE))


def page_of(q: Question, page: int) -> tuple[Choice, ...]:
    return q.choices[page * PAGE:(page + 1) * PAGE]


def follow(fight: Fight, srd: Srd, player: str, path: tuple[str, ...]) -> Question | dict:
    """Answer the questions with `path` (tokens, or =C4 for a typed square): the next question, or the finished step.
    Raises FightError when it can't go on."""
    script = _script(_Turn(fight, srd, player))
    try:
        q = next(script)
        for answer in path:
            q = script.send(_answer(fight, q, answer))
    except StopIteration as done:
        return done.value
    return q


def _answer(fight: Fight, q: Question, answer: str) -> Any:
    if answer.startswith("=") and q.typed:
        try:
            return str(fight.enc.board.square(answer[1:]))
        except BoardError as e:
            raise FightError(str(e)) from e
    for c in q.choices:
        if token(c) == answer:
            return c.value
    raise FightError("That isn't possible any more. Choose again.")


class _Turn:
    """One fighter's turn as planned so far: where the plan leaves them, and who is near from there."""
    def __init__(self, fight: Fight, srd: Srd, player: str) -> None:
        self.fight, self.srd, self.me = fight, srd, fighter_of(fight, player)
        self.enc, self.board, self.ch = fight.enc, fight.enc.board, self.me.character
        self.plan = fight.plans.get(self.me.id, [])
        self.seen_foes = [c for _, c in visible_foes(fight, self.me)]
        self.blocked = frozenset(self.board.positions[c.id] for c in self.seen_foes)
        self.spot, self.feet = self._after_plan()

    def _after_plan(self) -> tuple[Square, int]:
        spot, speed = self.board.positions[self.me.id], effective_speed(self.me, self.me.speed)
        feet = speed
        for s in self.plan:
            if s["kind"] == "dash" or s.get("option") == "dash" and s.get("name") not in HOUND_ORDERS:
                feet += speed
            elif s["kind"] == "move":
                goal = self.board.square(s["square"])
                found = shortest_path(self.board, spot, goal, blocked=self.blocked, extra=self.enc._drag_cost(self.me))
                feet -= found[0] if found else 0
                spot = goal
        return spot, max(0, feet)

    def feet_to(self, c: Combatant) -> int:
        return 0 if c is self.me else self.board.distance(self.spot, self.board.positions[c.id])

    def foes(self) -> list[Combatant]:
        return sorted(self.seen_foes, key=lambda c: (self.feet_to(c), c.name))

    def friends(self) -> list[Combatant]:
        return sorted((c for c in self.enc.combatants.values() if c.side == self.me.side and c is not self.me
                       and not c.dead and not c.left and c.id in self.board.positions),
                      key=lambda c: (self.feet_to(c), c.name))

    def who(self, people: list[Combatant], reach: int | None = None, long: int = 0) -> tuple[Choice, ...]:
        """A choice for each of them, saying how far they are and whether that is too far."""
        out = []
        for c in people:
            if c is self.me:
                out.append(Choice("Yourself", c.id))
                continue
            d = self.feet_to(c)
            far = "" if reach is None or d <= reach else ", Disadvantage" if d <= long else ", out of reach"
            hurt = f", {c.hp}/{c.max_hp} HP" if c.side == self.me.side else ""
            out.append(Choice(f"{c.name} ({d} ft{hurt}{far})", c.id))
        return tuple(out)


@dataclass(frozen=True)
class _Left:
    """What the plan leaves. It says something is gone only when that is sure: the engine has the last word."""
    attack: bool
    action: bool
    bonus: bool
    quicken: bool                # the action is gone, but one more spell could still be quickened


def _left(t: _Turn) -> _Left:
    known = {p.name: p.casting for p in _spells(t)}
    mine = {a.key: a for a in abilities_for(t.srd, t.ch)}
    items = {i.id: i for i in gear.items_of(t.srd, t.ch)}
    costs = []                                         # what each step takes, in the words abilities use
    for s in t.plan:
        if s["kind"] in ("attack", *GRIPS):
            costs.append(ONE_ATTACK)
        elif s["kind"] in ACTIONS:
            costs.append(MAIN)
        elif s["kind"] == "cast":
            costs.append(known.get(s["spell"], "").replace("_", " "))
        elif s["kind"] == "use" and s["item"] in items:
            costs.append(item_cost(t.srd, items[s["item"]]))
        elif s.get("name") in mine:
            costs.append(mine[s["name"]].cost)
    names = [s.get("name") for s in t.plan]
    quickened = "quickened" in names
    bonus = not (quickened or BONUS in costs or WHOLE_TURN in costs)
    if t.me.id in t.enc.wild_forms or "gift" in names:
        return _Left(True, True, bonus, False)
    actions, swings = 1 + names.count("action-surge"), costs.count(ONE_ATTACK)
    others = costs.count(MAIN) + costs.count(WHOLE_TURN) - quickened
    each = max((attacks_per_action(t.srd, t.me, w) for w in attack_names(t.fight, t.me, [])), default=1)
    used = -(-swings // each) + others
    return _Left(-(-(swings + 1) // each) + others <= actions, used < actions, bonus,
                 used == actions and bonus and "quickened" in mine)


def _script(t: _Turn) -> Script:
    kinds = {"Move": _move} if t.feet else {}
    kinds |= {name: branch for name, choices, branch in (("Main action", _main_choices, _main),
              ("Bonus action", _bonus_choices, _bonus), ("Extras", _extra_choices, _extra)) if choices(t)}
    kind = yield Question("What do you do?", tuple(Choice(k, k) for k in kinds))
    return (yield from kinds[kind](t))


# --- the main action, the bonus action, and what costs neither ------------------------------------------------
def _main_choices(t: _Turn) -> tuple[Choice, ...]:
    left = _left(t)
    out = [Choice("Attack", "attack")] if left.attack else []
    if (left.action or left.quicken) and _can_cast(t) and _spells(t, "action"):
        out.append(Choice("Cast a spell" if left.action else "Cast a spell, then add Quickened Spell", "cast"))
    if _abilities(t, MAIN):
        out.append(Choice("Use an ability", "ability"))
    if left.action and _items(t, MAIN):
        out.append(Choice("Use an item", "item"))
    if left.action:
        out += [*(Choice(label, kind) for label, kind in PLAIN_ACTIONS), Choice("Help", "help")]
    if left.attack:
        out += [Choice("Grapple", "grapple"), Choice("Shove back", "push"), Choice("Knock down", "prone")]
    if left.action and _heard(t):
        out.append(Choice("Search", "search"))
    if left.action and (t.enc.grapplers_of(t.me.id) or t.enc._vines_on(t.me) is not None):
        out.append(Choice("Break free", "escape"))
    return tuple(out)


def _main(t: _Turn) -> Script:
    kind = yield Question("What's your main action?", _main_choices(t))
    if kind == "attack":
        return (yield from _attack(t))
    if kind == "cast":
        spells = {p.name: p for p in _spells(t, "action")}
        name = yield Question("Which spell?", tuple(_spell_choice(p, p.name) for p in spells.values()))
        return (yield from _cast(t, spells[name]))
    if kind == "ability":
        mine = {a.key: a for a in _abilities(t, MAIN)}
        return (yield from _ability(t, mine[(yield Question("Which ability?", tuple(_ability_choice(t, a, a.key)
                                                                                      for a in mine.values())))]))
    if kind == "item":
        items = _items(t, MAIN)
        return (yield from _item(t, items[(yield Question("Use which item?", tuple(
            Choice(item_name(t.srd, i), key) for key, i in items.items())))]))
    return (yield from _plain(t, kind))


def _bonus_choices(t: _Turn) -> tuple[Choice, ...]:
    if not _left(t).bonus:
        return ()
    spells = _spells(t, "bonus_action") if _can_cast(t) else []
    return (*(_ability_choice(t, a, ("ability", a.key)) for a in _abilities(t, BONUS)),
            *(_spell_choice(p, ("cast", p.name)) for p in spells),
            *(Choice(item_name(t.srd, i), ("item", key)) for key, i in _items(t, BONUS).items()))


def _bonus(t: _Turn) -> Script:
    kind, what = yield Question("What's your bonus action?", _bonus_choices(t))
    if kind == "cast":
        return (yield from _cast(t, next(p for p in _spells(t, "bonus_action") if p.name == what)))
    if kind == "item":
        return (yield from _item(t, _items(t, BONUS)[what]))
    return (yield from _ability(t, next(a for a in _abilities(t, BONUS) if a.key == what)))


def _extra_choices(t: _Turn) -> tuple[Choice, ...]:
    return (*(_ability_choice(t, a, a.key) for a in _abilities(t, EXTRA)),
            *((Choice("Let go", "release"),) if t.me.grappling else ()))


def _extra(t: _Turn) -> Script:
    key = yield Question("These use neither your main action nor your bonus action. Which one?", _extra_choices(t))
    if key == "release":
        return {"kind": "release"}
    return (yield from _ability(t, next(a for a in _abilities(t, EXTRA) if a.key == key)))


# --- moving -------------------------------------------------------------------------------------------------
def _move(t: _Turn) -> Script:
    if not t.feet:
        raise FightError(f"{t.me.name} has no movement left this turn. Dash gives you more.")
    extra = t.enc._drag_cost(t.me)
    shown = [c for c in t.enc.combatants.values() if c is not t.me and c.id in t.board.positions
             and not t.enc._hidden_from(t.me, c)]
    taken = frozenset(t.board.positions[c.id] for c in shown)
    spots = reachable(t.board, t.spot, t.feet, blocked=t.blocked, occupied=taken, extra=extra)
    choices: dict[str, Choice] = {}                # by square: two ways to the same one are one button
    for c in [*t.foes(), *t.friends()]:
        there = t.board.positions[c.id]
        beside = [sq for sq in neighbors(t.board, there) if sq not in taken]
        if t.spot in beside:
            continue
        found = cheapest_path(t.board, t.spot, beside, blocked=t.blocked, extra=extra)
        stop = next((sq for sq in reversed(found[1]) if sq in spots), None) if found else None
        if stop is not None:
            choices.setdefault(str(stop), Choice(f"{'Next to' if stop in beside else 'Toward'} {c.name}: {stop}", str(stop)))
    foes = [t.board.positions[c.id] for c in t.foes()]
    if foes and spots:
        def gap(sq: Square) -> int:
            return min(t.board.distance(sq, f) for f in foes)
        back = max(sorted(spots), key=lambda sq: (gap(sq), -spots[sq]))
        if gap(back) > gap(t.spot):
            choices.setdefault(str(back), Choice(f"Away from the enemy: {back}", str(back)))
    square = yield Question(f"Where to? You're at {t.spot}, with {t.feet} ft to move.", tuple(choices.values()), typed=True)
    return {"kind": "move", "square": square}


# --- attacking ----------------------------------------------------------------------------------------------
def _some_foe(t: _Turn, text: str, reach: int | None = None, long: int = 0) -> Generator[Question, Any, str]:
    if not t.seen_foes:
        raise FightError("There's no enemy that you can see.")
    return (yield Question(text, t.who(t.foes(), reach, long)))


def _attack(t: _Turn) -> Script:
    reach: dict[str, tuple[str, int, int]] = {}
    for weapon in dict.fromkeys(attack_names(t.fight, t.me, t.plan)):
        try:
            reach[weapon] = attack_reach(t.fight, t.srd, t.me, weapon)
        except ActionError:                        # a shape they take earlier in the plan has other attacks
            reach[weapon] = ("", 1000, 1000)
    weapon = yield Question("Attack with what?", tuple(Choice(f"{w} ({how})" if how else w, w)
                                                       for w, (how, _, _) in reach.items()))
    target = yield from _some_foe(t, f"Attack who with the {weapon}?", *reach[weapon][1:])
    return {"kind": "attack", "target": target, "weapon": weapon}


# --- spells -------------------------------------------------------------------------------------------------
def _can_cast(t: _Turn) -> bool:
    return "rage" not in t.me.effects and t.me.id not in t.enc.wild_forms


def _spells(t: _Turn, *casting: str) -> list[SpellProfile]:
    """What they can cast on a turn: all of it, or only what takes an "action" or a "bonus_action"."""
    found = [spell_profile(t.srd, name) for name in castable(t.srd, t.ch)]
    return sorted((p for p in found if p.casting in (casting or ("action", "bonus_action"))), key=lambda p: (p.level, p.name))


def _spell_choice(p: SpellProfile, value: Any) -> Choice:
    return Choice(f"{p.name} ({f'level {p.level}' if p.level else 'cantrip'})", value)


def _cast(t: _Turn, p: SpellProfile) -> Script:
    slot = yield from _slot(t, p)
    return {"kind": "cast", "spell": p.name, "slot": slot, **(yield from _where(t, p))}


def _slot(t: _Turn, p: SpellProfile) -> Generator[Question, Any, int | None]:
    """The slot to say, or None for the one the rules would take anyway."""
    held = t.enc.concentration.get(t.me.id)
    if p.level == 0 or (p.index in STRIKES_AGAIN and held is not None and held.spell == p.index):
        return None
    if (free := free_cast(t.srd, t.ch, p.index)) and uses_left(t.srd, t.ch).get(free[1], 0) > 0:
        return None
    have = [n for n, left in sorted(slots_left(t.srd, t.ch).items()) if left and n >= p.level]
    if not have:
        raise FightError(f"You have no spell slots left for {p.name}. Cantrips are free.")
    if is_pact_caster(t.ch):
        return None
    if len(have) > 1 and (p.per_slot or p.per_slot_projectiles):
        return (yield Question(f"Which slot for {p.name}? A bigger one makes it stronger.",
                               tuple(Choice(f"Level {n} slot", n) for n in have)))
    return have[0] if have[0] != p.level else None


def _where(t: _Turn, p: SpellProfile) -> Generator[Question, Any, dict]:
    """Who a spell is for, or where its area goes: only what this spell asks for."""
    reach = t.enc._spell_range(t.me, p)
    if p.area is not None and (p.kind == "save" or p.index in ZONE_SPELLS):
        return (yield from (_aim(t, p) if is_self_area(p) else _point(t, p, reach)))
    if _harmful(p):
        return {"target": (yield from _some_foe(t, f"{p.name} at who?", reach or None))}
    near, everyone = [t.me, *t.friends()], [t.me, *t.friends(), *t.foes()]
    if p.kind == "heal":
        many = (Choice("Whoever is hurt most", None),) if (p.max_targets or 1) > 1 else ()
        return {"target": (yield Question(f"{p.name} on who?", (*many, *t.who(near, reach))))}
    if p.index in ("spare-the-dying", "revivify"):
        fallen = [c for c in t.enc.combatants.values() if c.side == t.me.side and c is not t.me and c.hp == 0
                  and c.id in t.board.positions]
        if not fallen:
            raise FightError(f"Nobody needs {p.name} now.")
        return {"target": (yield Question(f"{p.name} on who?", t.who(fallen, reach)))}
    if p.kind == "save":                           # friends cast these on friends
        return {"target": (yield Question(f"{p.name} on who?", t.who(everyone, reach or None)))}
    if p.range_ft == 0:
        return {}
    if p.index in BOONS:
        return {"target": (yield Question(f"{p.name} on who?", t.who(near, reach)))}
    return {"target": (yield Question(f"{p.name} on who?", (Choice("No one: just cast it", None), *t.who(everyone, reach))))}


def _caught(t: _Turn, squares: frozenset[Square]) -> tuple[list[Combatant], list[Combatant]]:
    return ([c for c in t.foes() if t.board.positions[c.id] in squares],
            [c for c in t.friends() if t.board.positions[c.id] in squares])


def _catch_words(foes: list[Combatant], friends: list[Combatant]) -> str:
    words = ", ".join(c.name for c in foes) or "no enemy"
    return f"{words} ⚠️ and {', '.join(c.name for c in friends)}" if friends else words


def _aim(t: _Turn, p: SpellProfile) -> Generator[Question, Any, dict]:
    rows = []
    for aim, word in DIRECTION_WORDS.items():
        foes, friends = _caught(t, area_squares(t.board, *p.area, origin=t.spot, aim=aim))
        rows.append((len(friends) - len(foes), Choice(f"{word.capitalize()}: {_catch_words(foes, friends)}", aim)))
    rows.sort(key=lambda r: r[0])
    return {"aim": (yield Question(f"Which way does {p.name} go? The names are who it would catch.", tuple(c for _, c in rows)))}


def _point(t: _Turn, p: SpellProfile, reach: int | None) -> Generator[Question, Any, dict]:
    choices = {}
    for c in [*t.foes(), *([t.me] if p.index in ZONE_SPELLS else [])]:
        sq = t.spot if c is t.me else t.board.positions[c.id]
        if reach is not None and t.board.distance(t.spot, sq) > reach:
            continue
        foes, friends = _caught(t, area_squares(t.board, *p.area, origin=sq))
        choices.setdefault(str(sq), Choice(f"{sq}: {_catch_words(foes, friends)}", str(sq)))
    return {"square": (yield Question(f"Where does {p.name} land? The names are who it would catch.",
                                      tuple(choices.values()), typed=True))}


# --- abilities ----------------------------------------------------------------------------------------------
def _abilities(t: _Turn, branch: str) -> list[Ability]:
    """The abilities of one branch that the plan leaves room for. What rides on an attack or a spell waits for one."""
    left, kinds = _left(t), {s["kind"] for s in t.plan}
    room = {MAIN: left.action, ONE_ATTACK: left.attack, WHOLE_TURN: left.action and left.bonus, BONUS: left.bonus}
    needs = {NEXT_ATTACK: "attack", ON_HIT: "attack", NEXT_SPELL: "cast"}
    return [a for a in abilities_for(t.srd, t.ch) if ability_branch(a) == branch and room.get(a.cost, True)
            and (a.timing not in needs or needs[a.timing] in kinds)]


def _ability_choice(t: _Turn, a: Ability, value: Any) -> Choice:
    left = ability_uses(t.srd, t.ch, a)
    return Choice(a.name if left is None else f"{a.name} ({left} left)", value)


def _ability(t: _Turn, a: Ability) -> Script:
    step: dict = {"kind": "ability", "name": a.key}
    if a.options and not a.square:
        plain = () if a.option_needed else (Choice(f"Just {a.name}", None),)
        step["option"] = yield Question(f"{a.name}: which one?", (*plain, *(Choice(o[:1].upper() + o[1:].replace("-", " "), o)
                                                                             for o in a.options)))
    if a.amount and a.key in SLOT_AMOUNTS:
        have = [n for n, left in sorted(slots_left(t.srd, t.ch).items()) if left]
        if len(have) > 1:
            step["amount"] = yield Question(f"{a.name}: which spell slot?", tuple(Choice(f"Level {n} slot", n) for n in have))
    if a.square:
        past = () if a.key == "gift" else t.who(t.foes())
        nowhere = () if a.square_needed else (Choice("No square", None),)
        where = yield Question(f"{a.name}: where?" + (" Or name the foe to pass." if past else ""), (*nowhere, *past), typed=True)
        if where in t.enc.combatants:
            return {**step, "target": where}
        step["option"] = where
    step["target"] = yield from _ability_target(t, a, step.get("option"))
    return step


def _ability_target(t: _Turn, a: Ability, option: str | None) -> Generator[Question, Any, str | None]:
    if a.target is None or (a.key in HOUND_ORDERS and option in ("dash", "disengage")):
        return None
    if a.target == "strike" and any(s["kind"] == "attack" for s in t.plan):
        return None                                # the plan's attack says who
    if a.key == "gift":
        return (yield Question(f"{a.name} on who?", t.who([t.me, *t.friends(), *t.foes()])))
    if a.key in KIND_TO_ALLIES and option not in ("harm", "radiant", "necrotic"):
        near = t.friends() if a.key == "bardic-inspiration" else [t.me, *t.friends()]      # you can't inspire yourself
        if not near:
            raise FightError(f"{a.name} is for a friend, and none is here.")
        return (yield Question(f"{a.name} on who?", t.who(near)))
    return (yield from _some_foe(t, f"{a.name} on who?"))


# --- items --------------------------------------------------------------------------------------------------
def _items(t: _Turn, cost: str) -> dict[str, Any]:
    """What can be used at this cost, by id: one of each name, without what the plan has used up."""
    gone = {s["item"] for s in t.plan if s.get("one_use")}
    out: dict[str, Any] = {}
    for i in usable_items(t.srd, t.ch):
        if item_cost(t.srd, i) == cost and i.id not in gone and item_name(t.srd, i) not in {item_name(t.srd, x) for x in out.values()}:
            out[i.id] = i
    return out


def _item(t: _Turn, item: Any) -> Script:
    step = {"kind": "use", "item": item.id}
    if item.spell:
        return {**step, **(yield from _where(t, spell_profile(t.srd, item.spell)))}
    if item.key == gear.MISSILES:
        step["amount"] = yield Question("How many charges? Each one after the first adds a dart.",
                                        tuple(Choice(f"{n} charge{'s' if n > 1 else ''}", n) for n in (1, 2, 3)))
        return {**step, "target": (yield from _some_foe(t, "At who?"))}
    if item.key in POTIONS:
        return {**step, "target": (yield Question(f"{item_name(t.srd, item)}: for who?", t.who([t.me, *t.friends()], 5)))}
    return step


# --- everything anyone can do ---------------------------------------------------------------------------------
def _heard(t: _Turn) -> dict[str, Square]:
    """The hidden foes whose square their own board shows them."""
    return {cid: sq for cid, sq in _hidden_spots(t.enc, t.me.id).items()
            if sq is not None and t.enc.combatants[cid].side != t.me.side}


def _plain(t: _Turn, kind: str) -> Script:
    heard = _heard(t)
    if kind == "search":
        return {"kind": kind, "target": (yield Question("Search where?", tuple(Choice(f"Near {sq}", cid) for cid, sq in heard.items())))}
    if kind == "help":
        return {"kind": kind, "target": (yield Question("Help a friend who is down, or help everyone against an enemy.",
                                                        t.who([*t.friends(), *t.foes()], 5)))}
    if kind == "grapple":
        return {"kind": kind, "target": (yield from _some_foe(t, "Grapple who?", 5))}
    if kind in ("push", "prone"):
        text = "Shove who back?" if kind == "push" else "Knock who down?"
        return {"kind": "shove", "option": kind, "target": (yield from _some_foe(t, text, 5))}
    return {"kind": kind}
