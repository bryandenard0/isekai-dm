"""Movement on the battle board: moving along the cheapest path, opportunity attacks, reach and ranges."""
from __future__ import annotations

import re
from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import _monster_action
from isekai_dm.combat.board import (
    COVER_BONUS,
    DIFFICULT,
    NO_COVER,
    BoardError,
    Cover,
    Square,
    cover,
    shortest_path,
    step_cost,
)
from isekai_dm.combat.combatant import holding_back, stat_block
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.combat.sight import can_see
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.model import growth_steps
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd, SrdLookupError


@dataclass(frozen=True)
class MoveResult:
    moved: bool
    path: tuple[str, ...]
    cost: int
    left: int
    provoked: tuple[str, ...] = ()
    attacks: tuple = ()          # opportunity attacks rolled (CombatAttack)
    offers: tuple[str, ...] = ()  # characters who may take an opportunity attack
    notes: tuple[str, ...] = ()


class MovementFeatures:
    """Movement, mixed into Encounter (which provides board, combatants, turns, current)."""

    def _need_board(self):
        if self.board is None:
            raise ActionError("This fight has no board.")
        return self.board

    def position(self, combatant_id: str) -> str | None:
        if self.board is None or combatant_id not in self.board.positions:
            return None
        return str(self.board.positions[combatant_id])

    def _enemy_squares(self, mover) -> frozenset[Square]:
        return frozenset(sq for cid, sq in self.board.positions.items()
                         if self.combatants[cid].side != mover.side and not self.combatants[cid].dead
                         and self.combatants[cid].hp > 0 and "incapacitated" not in self.combatants[cid].conditions)

    def _plan_move(self, mover, to: str) -> tuple[int, tuple[Square, ...], Square]:
        """Check a move and find its path. Raises ActionError with the refusal copy; changes nothing."""
        board = self._need_board()
        try:
            goal = board.square(to)
        except BoardError as e:
            raise ActionError(str(e)) from e
        if board.terrain_at(goal) == "wall":
            raise ActionError(f"{goal} is a wall.")
        occupant = board.occupant(goal)
        if occupant is not None and occupant != mover.id:
            raise ActionError(f"{goal} is taken by {self.combatants[occupant].name}.")
        if effective_speed(mover, mover.speed) == 0 or "incapacitated" in mover.conditions:
            raise ActionError(f"{mover.name} can't move right now (speed 0).")
        climb = self._lasting("wall-walker", mover.id) is not None
        found = shortest_path(board, board.positions[mover.id], goal, extra=self._drag_cost(mover), climb=climb,
                              blocked=frozenset() if climb else self._enemy_squares(mover))
        if found is None:
            raise ActionError(f"There's no path to {goal}.")
        cost, path = found
        turn = self.turns[mover.id]
        left = turn.movement + turn.free_move
        if cost > left:
            tow = f" with {self.combatants[mover.grappling].name} in tow" if mover.grappling else ""
            raise ActionError(f"{goal} is {cost} ft away by the shortest path{tow}; {mover.name} has {left} ft of "
                              "movement left.")
        return cost, path, goal

    def move(self, srd: Srd, to: str, *, combatant_id: str | None = None, confirm: bool = False) -> MoveResult:
        """Move along the cheapest path. Raises ActionError (nothing moves) when the move can't be made."""
        mover = self._get(combatant_id or self.current)
        if mover.id != self.current:
            raise ActionError(f"It's not {mover.name}'s turn.")
        cost, path, goal = self._plan_move(mover, to)
        return self._walk(srd, mover, cost, path, goal, confirm=confirm)

    def _sharing(self, mover) -> bool:
        """The mover is passing through an ally's square, where it can't stop."""
        here = self.board.positions[mover.id]
        return any(sq == here and cid != mover.id and not self.combatants[cid].dead
                   for cid, sq in self.board.positions.items())

    def _provocations(self, srd: Srd, mover, start: Square, path: tuple[Square, ...],
                      free: int = 0) -> list[tuple[int, str]]:
        """(step index, enemy id) for each enemy whose reach the mover leaves along `path` (each enemy once). The first
        `free` feet provoke nothing (Withdraw, Tactical Shift)."""
        if self.turns[mover.id].disengaged:
            return []
        out: list[tuple[int, str]] = []
        seen: set[str] = set()
        prev, walked, tow = start, 0, self._drag_cost(mover)
        for i, sq in enumerate(path):
            walked += step_cost(self.board, sq) + tow
            if walked <= free:
                prev = sq
                continue
            for cid, at in self.board.positions.items():
                e = self.combatants[cid]
                if (cid in seen or cid == mover.grappling or e.side == mover.side or e.dead or e.hp == 0 or "incapacitated" in e.conditions
                        or "addled" in e.effects or holding_back(e) or not _has_melee(srd, e)
                        or not self.may_react(cid) or self.drawn_to(cid) not in (None, mover.id)
                        or not can_see(self, srd, cid, mover.id)):
                    continue  # (an Opportunity Attack needs a creature you can see leaving your reach)
                reach = reach_of(srd, e)
                if self.board.distance(prev, at) <= reach < self.board.distance(sq, at):
                    seen.add(cid)
                    out.append((i, cid))
            prev = sq
        return out

    def _walk(self, srd: Srd, mover, cost: int, path: tuple[Square, ...], goal: Square, *,
              confirm: bool) -> MoveResult:
        start = self.board.positions[mover.id]
        self.offers.clear()
        self.offer_squares.clear()
        turn = self.turns[mover.id]
        provoked = self._provocations(srd, mover, start, path, turn.free_move)
        if provoked and not confirm:
            names = [self.combatants[cid].name for _, cid in provoked]
            if len(names) == 1:
                warn = f"{names[0]}'s reach, so it can make an opportunity attack"
            else:
                warn = f"{' and '.join(n + "'s" for n in names)} reach, so they can make opportunity attacks"
            return MoveResult(False, tuple(str(s) for s in path), cost, turn.movement,
                              provoked=tuple(cid for _, cid in provoked),
                              notes=(f"⚠️ Moving to {goal} leaves {warn}. Move anyway, or Disengage first?",))
        turn.moved = True
        attacks, offers, walked = [], [], []
        spent, towed = 0, mover.grappling
        spotted: list[str] = []
        at_step = {i: [cid for j, cid in provoked if j == i] for i, _ in provoked}
        knocked, upright = False, "prone" not in mover.conditions
        whisked = None                             # the square they had reached when a Gift took them elsewhere
        for i, sq in enumerate(path):
            before = self.board.positions[mover.id]
            for cid in at_step.get(i, []):  # the attack lands as the mover leaves `prev`
                reactor = self.combatants[cid]
                if reactor.kind == "monster":
                    attacks.append(self._monster_opportunity(srd, reactor, mover))
                else:
                    offers.append(cid)
                    self.offers[cid] = mover.id
                    self.offer_squares[cid] = self.board.positions[mover.id]  # the square being left
            if mover.hp == 0 or mover.dead:
                break
            knocked = knocked or (upright and i in at_step and "prone" in mover.conditions)
            if knocked and not self._sharing(mover):               # a hound's bite brought it down
                break
            if self.board.positions[mover.id] != before:           # Coward's Door: the walk is over
                whisked = before
                break
            step = step_cost(self.board, sq) + self._drag_cost(mover)
            free = min(step, turn.free_move)
            if step - free > turn.movement and not self._sharing(mover):
                break  # something slowed it on the way
            among = self._among_spirits()
            walked.append(sq)
            spent += step
            turn.free_move -= free
            turn.movement = max(0, turn.movement - (step - free))
            left = self.board.positions[mover.id]
            self.board.positions[mover.id] = sq
            self._trail(mover, left)
            if self.hide_totals and sq != path[-1]:  # crossing open ground gives a hider away on the spot
                spotted += self._reveal_hidden(srd)
            spotted += self._spirit_entries(among)
            answers, fell = self._gift_steps(mover, left, sq)
            spotted += answers
            if (fell or knocked) and not self._sharing(mover):
                break
        turn.free_move = 0  # it was one move, right away
        loose = self._settle_drag(mover)
        where = whisked or self.board.positions[mover.id]
        tow = f", dragging {self.combatants[towed].name} along," if towed and mover.grappling == towed else ""
        notes = [f"🏃 {mover.name} moves{tow} to {where} ({spent} ft, {turn.movement} ft left)."] if walked else []
        notes += loose
        if any(self.board.terrain_at(sq) in DIFFICULT or sq in self.board.rough for sq in walked):
            notes.append("Difficult terrain costs double.")
        notes += spotted + self._reveal_hidden(srd)
        if walked:
            notes += self._listen(srd, mover.id)
        return MoveResult(True, tuple(str(s) for s in walked), spent, turn.movement,
                          provoked=tuple(cid for _, cid in provoked), attacks=tuple(attacks), offers=tuple(offers),
                          notes=tuple(notes))

    def _monster_opportunity(self, srd: Srd, monster, mover):
        action = next(a["name"] for a in stat_block(srd, monster).get("actions", [])
                      if "attack_bonus" in a and "Melee" in a.get("desc", ""))
        from isekai_dm.combat.reactions import attack_with_reactions
        return attack_with_reactions(self, srd, mover.id, action, within_5ft=True, ranged=False,
                                     attacker_id=monster.id, reaction=True, _opportunity=True)

    def take_opportunity(self, srd: Srd, reactor_id: str, weapon: str):
        """Take an offered opportunity attack against the creature that just left this character's reach."""
        reactor = self._get(reactor_id)
        if reactor_id not in self.offers:
            raise ActionError(f"{reactor.name} has no opportunity attack to take right now.")
        target_id = self.offers[reactor_id]
        result = self.attack(srd, target_id, weapon, within_5ft=True, ranged=False, attacker_id=reactor_id,
                             reaction=True, _opportunity=True)
        self.offers.pop(reactor_id, None)
        left = self.offer_squares.pop(reactor_id, None)
        target = self.combatants[target_id]
        if (target.hp == 0 or target.dead) and left is not None and self.board.occupant(left) is None:
            self.board.positions[target_id] = left  # it falls where it was leaving
        return result


REACH_RE = re.compile(r"reach (\d+) ft\.")


def reach_of(srd: Srd, c) -> int:
    """How far a creature's melee attacks reach: 10 ft with a Reach weapon or a long monster reach, else 5."""
    if c.character is not None:
        far = 5 if c.fight is not None and c.fight._lasting("long-arm", c.id) else 0
        best = 5 + far
        for w in c.character.weapons:
            record = srd.equipment(resolve_weapon(srd, w).rules_index)
            if any(p["index"] == "reach" for p in record.get("properties", [])):
                best = 10 + far
        return best
    reaches = [int(m.group(1)) for a in stat_block(srd, c).get("actions", [])
               for m in [REACH_RE.search(a.get("desc", ""))] if m]
    return max(reaches, default=5)


RANGE_RE = re.compile(r"range (\d+)(?:/(\d+))? ft\.")


@dataclass(frozen=True)
class Geometry:
    distance: int
    within_5ft: bool
    ranged: bool
    ally_adjacent: bool
    disadvantage: tuple[str, ...] = ()
    advantage: tuple[str, ...] = ()
    cover: Cover = NO_COVER
    notes: tuple[str, ...] = ()  # the cover note and any teaching tips, for the attack's notes

    @property
    def cover_bonus(self) -> int:
        return COVER_BONUS.get(self.cover.level, 0)


class GeometryFeatures:
    """Reach, range and adjacency from the board, and forced movement; mixed into Encounter."""

    def _attack_shape(self, srd: Srd, attacker, weapon: str, ranged: bool | None) -> tuple[bool, int, tuple[int, int]]:
        """(ranged?, melee reach, (normal, long) range) of an attack, with what Long Arm and Homeward Steel add. Raises
        ActionError for an impossible choice."""
        is_ranged, reach, (normal, long) = self._plain_shape(srd, attacker, weapon, ranged)
        if self._lasting("long-arm", attacker.id):
            reach += 5
        if not is_ranged:
            return False, reach, (reach, reach)
        steel = holds(attacker.character, "homeward-steel")
        if steel is not None and self._thrown(srd, attacker, weapon):
            more = 5 * growth_steps(attacker.character.level)
            normal, long = normal + more, max(long, normal + more)
        return True, reach, (normal, long)

    def _thrown(self, srd: Srd, attacker, weapon: str) -> bool:
        """Whether a ranged attack with this weapon is a throw."""
        if attacker.id in self.wild_forms:
            return False
        try:
            record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
        except SrdLookupError:
            return False
        return any(p["index"] == "thrown" for p in record.get("properties", []))

    def _plain_shape(self, srd: Srd, attacker, weapon: str, ranged: bool | None) -> tuple[bool, int, tuple[int, int]]:
        beast = self.wild_forms[attacker.id].beast if attacker.id in self.wild_forms else None
        if attacker.character is not None and beast is None:
            try:
                record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
            except Exception:  # noqa: BLE001 - unarmed strikes and other non-weapon attacks
                return bool(ranged), 5, (5, 5)
            cats = {c["index"] for c in record.get("equipment_categories", [])}
            props = {p["index"] for p in record.get("properties", [])}
            reach = 10 if "reach" in props else 5
            if "ranged-weapons" in cats:
                if ranged is False:
                    raise ActionError(f"The {weapon} is a ranged weapon; it can't make a melee attack.")
                r = record["range"]
                return True, reach, (r["normal"], r.get("long", r["normal"]))
            if ranged:
                if "thrown" not in props:
                    raise ActionError(f"The {weapon} can't be thrown.")
                r = record["throw_range"]
                return True, reach, (r["normal"], r.get("long", r["normal"]))
            return False, reach, (reach, reach)
        action = _monster_action(srd, attacker, weapon, beast)
        desc = action.get("desc", "")
        reach_m, range_m = REACH_RE.search(desc), RANGE_RE.search(desc)
        reach = int(reach_m.group(1)) if reach_m else 5
        is_ranged = desc.startswith("Ranged") or (desc.startswith("Melee or Ranged") and bool(ranged))
        if is_ranged and range_m:
            normal = int(range_m.group(1))
            return True, reach, (normal, int(range_m.group(2) or normal))
        return False, reach, (reach, reach)

    def _threatened(self, c) -> bool:
        """An enemy who can act is within 5 feet (ranged attacks have Disadvantage)."""
        return any(self._can_threaten(o) and o.side != c.side and self.board.distance_between(c.id, o.id) <= 5
                   for o in self.combatants.values() if o.id in self.board.positions)

    @staticmethod
    def _can_threaten(o) -> bool:
        return not o.dead and o.hp > 0 and "incapacitated" not in o.conditions

    def _geometry(self, srd: Srd, attacker, target, weapon: str, ranged: bool | None, *,
                  opportunity: bool = False) -> Geometry:
        board = self.board
        for c in (attacker, target):
            if c.id not in board.positions:
                raise ActionError(f"{c.name} isn't on the board.")
        dist = board.distance_between(attacker.id, target.id)
        is_ranged, reach, (normal, long) = self._attack_shape(srd, attacker, weapon, ranged)
        reasons: list[str] = []
        if not is_ranged:
            if dist > reach and not opportunity:
                raise ActionError(f"{target.name} is {dist} ft away; the {weapon} reaches {reach} ft.")
        else:
            if dist > long:
                raise ActionError(f"{target.name} is {dist} ft away, past the {weapon}'s long range ({long} ft).")
            if dist > normal:
                reasons.append(f"{target.name} is past the {weapon}'s normal range ({normal} ft)")
            if dist > 5 and self._threatened(attacker):
                reasons.append(f"an enemy is within 5 feet of {attacker.name}")
        ally = any(o.id != attacker.id and o.side == attacker.side and self._can_threaten(o)
                   and o.id in board.positions and board.distance_between(o.id, target.id) <= 5
                   for o in self.combatants.values())
        found = self._cover(attacker, target)
        if found.level == "total" and not opportunity:
            raise ActionError(f"{target.name} has total cover from {attacker.name}.")
        notes = self._cover_notes(attacker, target, found)
        advantage, unseen = self._sight(srd, attacker, target)
        reasons += unseen
        if advantage or unseen:
            notes += tuple(x for x in (self.teach("unseen"),) if x)
        return Geometry(dist, dist <= 5, is_ranged, ally, tuple(reasons), advantage, found, notes)

    def _cover(self, attacker, target) -> Cover:
        """The cover the target has from the attacker: walls, and the living creatures in between."""
        board = self.board
        bodies = frozenset(board.positions[o.id] for o in self.combatants.values()
                           if o.id not in (attacker.id, target.id) and not o.dead and o.id in board.positions)
        found = cover(board, board.positions[attacker.id], board.positions[target.id], creatures=bodies)
        if found.level == "none" and attacker.side != target.side:
            for o in self.combatants.values():                 # beside a Living Wall
                if (o.id != target.id and o.side == target.side and o.conscious and self._lasting("living-wall", o.id)
                        and self._gift_near(o.id, target.id, 5)):
                    return Cover("half", creatures=(board.positions[o.id],))
        return found

    def _cover_notes(self, attacker, target, found: Cover) -> tuple[str, ...]:
        if found.level in ("none", "total"):
            return ()
        if found.walls:
            source = f"the wall at {found.walls[0]}"
        else:
            blocker = self.combatants[self.board.occupant(found.creatures[0])]
            hidden = blocker.id in self.hide_totals and blocker.side != attacker.side
            source = "an unseen creature" if hidden else blocker.name
        note = f"{target.name} has {found.level} cover from {source}: +{COVER_BONUS[found.level]} AC."
        return tuple(x for x in (note, self.teach("cover")) if x)

    def _sight(self, srd: Srd, attacker, target) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """(advantage, disadvantage) reasons from who can see whom (2024 Unseen Attackers and Targets).
        Not added where a condition (Invisible, Blinded) already gives the same thing."""
        from isekai_dm.combat.sight import can_see

        advantage: tuple[str, ...] = ()
        disadvantage: tuple[str, ...] = ()
        if ("invisible" not in target.conditions and "blinded" not in attacker.conditions
                and not can_see(self, srd, attacker.id, target.id)):
            disadvantage = (f"{attacker.name} can't see {target.name}",)
        if ("invisible" not in attacker.conditions and "blinded" not in target.conditions
                and not can_see(self, srd, target.id, attacker.id)):
            advantage = (f"{target.name} can't see {attacker.name}",)
        return advantage, disadvantage

    def _board_kwargs(self, srd: Srd, attacker, target, weapon: str, ranged: bool = False) -> dict:
        """For attacks resolved outside attack(): check reach/range on a board (raises before anything is spent)
        and return the derived keyword arguments for _resolve_attack."""
        self._no_blows(attacker)
        self._only_target(attacker, target)
        if self.board is None:
            return {}
        if target.id in self.hide_totals and target.side != attacker.side:
            raise ActionError(f"You can't see {target.name}; it's hidden.")
        geo = self._geometry(srd, attacker, target, weapon, ranged)
        return {"within_5ft": geo.within_5ft, "ranged": geo.ranged, "ally_adjacent": geo.ally_adjacent,
                "disadvantage_from": geo.disadvantage, "advantage_from": geo.advantage,
                "cover_bonus": geo.cover_bonus, "board_notes": geo.notes}

    def push(self, target_id: str, away_from_id: str, feet: int) -> str:
        """Forced movement straight away from a creature, square by square; stops at a wall, a creature or the
        board's edge. Returns the copy."""
        board = self.board
        target = self.combatants[target_id]
        firm = self._unmoved(target)
        if firm:
            return firm
        src, at = board.positions[away_from_id], board.positions[target_id]
        dc = (at.col > src.col) - (at.col < src.col)
        dr = (at.row > src.row) - (at.row < src.row)
        why = None
        for _ in range(feet // 5):
            nxt = Square(at.col + dc, at.row + dr)
            if not board.in_bounds(nxt):
                why = "the board's edge"
            elif board.terrain_at(nxt) == "wall":
                why = "a wall"
            elif board.occupant(nxt) is not None:
                why = f"{self.combatants[board.occupant(nxt)].name} is in the way"
            if why:
                break
            at = nxt
        if at == board.positions[target_id]:
            return f"{target.name} is pushed but can't move ({why})."
        among = self._among_spirits()
        board.positions[target_id] = at
        from isekai_dm.srd import load_srd

        return " ".join([f"{target.name} is pushed to {at}.", *self._reveal_hidden(load_srd()),
                         *self._spirit_entries(among), *self._grapple_lapses()])


def _has_melee(srd: Srd, c) -> bool:
    """Can this creature make a melee attack (and so an opportunity attack)? Characters always can."""
    if c.character is not None:
        return True
    return any("attack_bonus" in a and "Melee" in a.get("desc", "")
               for a in stat_block(srd, c).get("actions", []))
