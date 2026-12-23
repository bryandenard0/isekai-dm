"""The hound of a Pugilist with the Dog and Hound subclass. It fights as a creature of its own, but has no place in the
turn order: it acts on its owner's turn, follows them and Dodges until it gets an order."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.board import Board, Square, reachable
from isekai_dm.combat.combatant import Combatant, from_monster
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.combat.grapple import FISTS, SIZES, size_rank
from isekai_dm.rules.abilities import ABILITIES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import spend
from isekai_dm.rules.hound import CON, hound_ac, hound_max_hp
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.attack import CombatAttack
    from isekai_dm.combat.encounter import Encounter

HOUND = "pugilists-hound"
BITE = "Bite"
ORDERS = ("bite", "dash", "disengage", "help")
GRIPS = ("prone", "grapple", "push")
BITES = {"one-bite": 1, "two-bites": 2}          # One-Two Punch: how many of the two attacks are bites
FAR = 10_000                          # feet: any path at all


def from_hound(srd: Srd, ch: Character, *, protected: bool, side: str = "party") -> Combatant:
    """The hound as it enters a fight. Its Constitution bonus, AC, bite and HP come from its owner."""
    con, pb = modifier(ch.ability_scores["con"]), proficiency_bonus(ch.level)
    c = from_monster(srd, HOUND, combatant_id=f"{ch.name}'s hound", side=side)
    bonuses = {a: (CON if a == "con" else modifier(c.ability_scores[a])) + pb for a in ABILITIES}
    record = srd.monster(HOUND)["actions"][0]
    bite = {**record, "attack_bonus": con + pb, "damage": [{**record["damage"][0], "damage_dice": f"2d4{2 + con:+d}"}]}
    return replace(c, name=ch.hound["name"], owner=ch.name, protected=protected, ac=hound_ac(ch),
                   max_hp=hound_max_hp(ch), hp=ch.hound["hp"], save_bonuses=bonuses, check_bonuses=dict(bonuses),
                   attacks=(bite,), grip_dc=8 + con + pb)


def has_hound(ch: Character) -> bool:
    return ch.hound is not None and not ch.hound["fallen"]


def place_hound(board: Board, combatants: list[Combatant], owner: Combatant, hound: Combatant) -> bool:
    """Set the hound down on the free square nearest its owner by path. False when the board is full."""
    start, taken = board.positions[owner.id], frozenset(board.positions.values())
    foes = frozenset(board.positions[c.id] for c in combatants if c.side != owner.side)
    near = reachable(board, start, FAR, blocked=foes, occupied=taken)
    if not near:
        near = {sq: board.distance(start, sq) for c in range(board.width) for r in range(board.height)
                if (sq := Square(c, r)) not in taken and board.terrain_at(sq) != "wall"}
    if not near:
        return False
    board.positions[hound.id] = min(near, key=lambda sq: (near[sq], board.distance(start, sq), sq.col, sq.row))
    return True


class HoundFeatures:
    """Mixed into Encounter."""

    # --- whose it is --------------------------------------------------------------------------------------
    def _hounds(self: Encounter, owner_id: str) -> list[Combatant]:
        return [c for c in self.combatants.values() if c.owner == owner_id]

    def hound_of(self: Encounter, owner_id: str) -> Combatant | None:
        """The living hound of this creature, up or not."""
        return next((c for c in self._hounds(owner_id) if not c.dead), None)

    def turn_order(self: Encounter) -> list[str]:
        """Everyone in the fight in the order they act, each hound after its owner."""
        out: list[str] = []
        for cid in self.order:
            if cid not in out:
                out += [cid, *(c.id for c in self._hounds(cid))]
        return out

    @contextmanager
    def acting(self: Encounter, cid: str):
        """The hound acts on its owner's turn: for as long as this lasts, it is the current creature."""
        before, self.current = self.current, cid
        try:
            yield self.combatants[cid]
        finally:
            self.current = before

    def leave(self: Encounter, cid: str) -> None:
        """A creature gives up and walks off the board, its hound with it. What it held or concentrated on ends."""
        c = self.combatants[cid]
        self.end_concentration(cid)
        c.dead = c.left = True
        self._end_hiding(cid)
        if self.board is not None:
            self.board.positions.pop(cid, None)
        self._grapple_lapses()
        self._hounds_leave()

    def _hounds_leave(self: Encounter) -> None:
        """A hound whose owner has died runs off, alive."""
        for c in self.combatants.values():
            if c.owner is None or c.dead or not self.combatants[c.owner].dead:
                continue
            c.dead = c.left = True
            self._end_hiding(c.id)
            if self.board is not None:
                self.board.positions.pop(c.id, None)
            self.gift_notes += [f"🐕 With {self.combatants[c.owner].name} gone, {c.name} runs from the fight.",
                                *self._grapple_lapses()]

    # --- its part of the turn --------------------------------------------------------------------------------
    def hound_turn(self: Encounter, srd: Srd) -> list[str]:
        """The rest of the hound's turn, after its owner's: without an order it Dodges and follows. With no one to give
        orders, it fights on by itself."""
        from isekai_dm.combat.tactics import _act
        from isekai_dm.gifts.tricks.hooks import FROZEN
        owner = self.actor
        dog = self.hound_of(owner.id)
        if dog is None or not dog.conscious or owner.dead or FROZEN in owner.effects:
            return []
        with self.acting(dog.id):
            try:
                require_can_act(dog)
            except ActionError as e:
                return [f"💫 {e}"]
            lines, turn = self.stand_up(), self.turns[dog.id]
            alone = not owner.conscious or "incapacitated" in owner.conditions
            if turn.action and (alone or self.fear_source(dog) is not None):
                return lines + _act(self, srd, dog)
            if turn.goal is None and (turn.attacks_made or dog.grappling):     # it stays on its foe
                return lines
            if turn.action:
                self.dodge()
                lines.append(f"🐕 {dog.name} keeps low and Dodges.")
            return lines + self._heel(srd, owner, dog)

    def _heel(self: Encounter, srd: Srd, owner: Combatant, dog: Combatant) -> list[str]:
        """To the side of whoever it was sent to, else the foe its owner fights, else its owner."""
        from isekai_dm.combat.tactics import _approach, _squares_near
        if self.board is None:
            return []
        near = (self.turns[dog.id].goal, self.quarry.get(owner.id))
        goal = next((c for c in (self.combatants.get(n or "") for n in near) if c is not None and self._can_follow(dog, c)),
                    owner)
        if self.board.distance_between(dog.id, goal.id) <= 5:
            return []
        return _approach(self, srd, dog, _squares_near(self.board, self.board.positions[goal.id], 5))

    def _can_follow(self: Encounter, dog: Combatant, c: Combatant) -> bool:
        return c.id in self.board.positions and (c.side == dog.side or (c.conscious and not self._hidden_from(dog, c)))

    # --- orders ------------------------------------------------------------------------------------------------
    def hound_listens(self: Encounter, owner_id: str) -> Combatant:
        """This owner's hound, up and in the fight. Refuses in plain words."""
        dog = next(iter(self._hounds(owner_id)), None)
        if dog is None:
            who = self.combatants[owner_id]
            name = who.character.hound["name"] if who.character and who.character.hound else "a hound"
            raise ActionError(f"{who.name} can't call on {name} in this fight.")
        if dog.down:
            raise ActionError(f"{dog.name} has fallen and can't follow orders.")
        return dog

    def _hound_ready(self: Encounter, srd: Srd) -> Combatant:
        """The current creature's hound, able to follow an order."""
        from isekai_dm.gifts.tricks.hooks import FROZEN
        me = self.actor
        require_can_act(me)
        dog = self.hound_listens(me.id)
        if FROZEN in me.effects:
            raise ActionError(f"The clock has stopped, and {dog.name} with it.")
        require_can_act(dog)
        if self.fear_source(dog) is not None:
            raise ActionError(f"{dog.name} is too frightened to listen.")
        return dog

    def _in_its_reach(self: Encounter, dog: Combatant, t: Combatant) -> None:
        """Refuse a foe the hound can't bite, or can't get next to with the movement it has."""
        if t.side == dog.side:
            raise ActionError(f"{t.name} is on your side. {dog.name} needs a foe.")
        if t.down:
            raise ActionError(f"{t.name} is already down.")
        if self._hidden_from(dog, t):
            raise ActionError(f"{dog.name} can't see {t.name}; it's hidden.")
        if self.board is None or self.board.distance_between(dog.id, t.id) <= 5:
            return
        speed = effective_speed(dog, dog.speed)
        left = self.turns[dog.id].movement - (speed // 2 if "prone" in dog.conditions else 0)
        costs = reachable(self.board, self.board.positions[dog.id], max(0, left), blocked=self._enemy_squares(dog),
                          occupied=frozenset(self.board.positions.values()), extra=self._drag_cost(dog))
        if not speed or not any(self.board.distance(sq, self.board.positions[t.id]) <= 5 for sq in costs):
            raise ActionError(f"{t.name} is out of {dog.name}'s reach this turn.")

    def _to_side(self: Encounter, srd: Srd, dog: Combatant, t: Combatant) -> list[str]:
        from isekai_dm.combat.tactics import _approach, _squares_near
        lines = self.stand_up()
        if self.board is not None and self.board.distance_between(dog.id, t.id) > 5:
            lines += _approach(self, srd, dog, _squares_near(self.board, self.board.positions[t.id], 5))
        return lines

    def order_hound(self: Encounter, srd: Srd, what: str, target_id: str | None = None,
                    then: str = "prone") -> list[str]:
        """A Bonus Action: the hound bites, dashes, disengages or helps. With a target it goes there."""
        if what not in ORDERS:
            raise ActionError(f"A hound knows these orders: {', '.join(ORDERS)}.")
        dog = self._hound_ready(srd)
        t = self._get(target_id) if target_id is not None else None
        if what in ("bite", "help"):
            if t is None:
                raise ActionError("Who? Add a target.")
            if what == "bite":
                self._bite_ready(dog, t, then)
            self._in_its_reach(dog, t)
        self.use("bonus_action")
        if what == "bite":
            return self._bites(srd, dog, t, then)
        turn = self.turns[dog.id]
        turn.action = False
        turn.goal = t.id if t is not None else self.current if what == "disengage" else None
        if what == "dash":
            turn.movement += self._speed_now(dog)
            return [f"💨 {dog.name} dashes."]
        if what == "disengage":
            turn.disengaged = True
            return [f"🦶 {dog.name} slips out of reach: Disengage."]
        with self.acting(dog.id):
            lines = self._to_side(srd, dog, t)
        return [*lines, *self._hound_helps(dog, t)]

    def _hound_helps(self: Encounter, dog: Combatant, t: Combatant) -> list[str]:
        if not self._beside(dog, t):
            return [f"🐕 {dog.name} doesn't get to {t.name}."]
        self.help_marks[t.id] = dog.id
        return [f"🤝 {dog.name} worries at {t.name}: the next attack on it has Advantage."]

    def hounds_bite(self: Encounter, srd: Srd, target_id: str, then: str = "prone") -> list[str]:
        """The hound bites in place of one attack of its owner's Attack action."""
        dog, t = self._hound_ready(srd), self._get(target_id)
        self._bite_ready(dog, t, then)
        self._in_its_reach(dog, t)
        self._pay_attack(srd, self.actor, FISTS, False)
        return self._bites(srd, dog, t, then)

    # --- its owner's Moxie -------------------------------------------------------------------------------------
    def _punch_and_bite(self: Encounter, srd: Srd, target_ids: list[str], bites: int) -> list:
        """One-Two Punch with one bite or two: the same Moxie Point and Bonus Action."""
        dog, t = self._hound_ready(srd), self._get(target_ids[0])
        self._bruiser(srd)
        self._bite_ready(dog, t, "prone")
        self._in_its_reach(dog, t)
        out: list = []
        if bites == 1:
            out += self._punches(srd, [t.id], 1, points=1)
        else:
            self.use("bonus_action")
            self.actor.character = spend(srd, self.actor.character, "moxie")
        for _ in range(bites):
            if not t.down and not dog.down:
                out += self._bites(srd, dog, t, "prone")
        return out

    def _hound_joins(self: Encounter, srd: Srd, t: Combatant) -> list[str]:
        """Stick and Move: the hound helps against the foe beside it, or dashes to that foe."""
        try:
            dog = self._hound_ready(srd)
        except ActionError:
            return []
        if t.down or not self.turns[dog.id].action:
            return []
        turn = self.turns[dog.id]
        turn.action, turn.goal = False, t.id
        if self._beside(dog, t):
            return self._hound_helps(dog, t)
        turn.movement += self._speed_now(dog)
        return [f"💨 {dog.name} dashes for {t.name}."]

    def _beside(self: Encounter, dog: Combatant, t: Combatant) -> bool:
        return dog.conscious and (self.board is None or self.board.distance_between(dog.id, t.id) <= 5)

    # --- its bite ----------------------------------------------------------------------------------------------
    def _bite_ready(self: Encounter, dog: Combatant, t: Combatant, then: str) -> None:
        if then not in GRIPS:
            raise ActionError(f"A bite can also do one of these: {', '.join(GRIPS)}.")
        self._no_blows(dog)
        self._only_target(dog, t)

    def _bites(self: Encounter, srd: Srd, dog: Combatant, t: Combatant, then: str) -> list[str]:
        """One bite, already paid for. The hound walks to its foe first."""
        from isekai_dm.combat.tactics import attack_text
        turn = self.turns[dog.id]
        with self.acting(dog.id):
            lines = self._to_side(srd, dog, t)
            turn.action, turn.goal = False, None
            if t.down or not self._beside(dog, t):
                return [*lines, f"🐕 {dog.name} doesn't get to bite {t.name}."]
            try:
                geo = {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, dog, t, BITE)}
            except ActionError as e:                 # a wall between them
                return [*lines, f"🐕 {e}"]
            turn.attacks_made += 1
            return [*lines, *attack_text(self, self._resolve_attack(srd, dog, t, BITE, attack_action=False, bite=then,
                                                                   **geo))]

    def _bite_lands(self: Encounter, srd: Srd, dog: Combatant, t: Combatant, result: CombatAttack,
                    then: str) -> CombatAttack:
        """A bite that hits someone Large or smaller: a Strength save, or the effect chosen."""
        if not result.hit or t.down or not self._bite_can(srd, dog, t, then):
            return result
        return replace(result, notes=(*result.notes, *self._apply_grip(srd, dog, t, then, abilities=("str",))))

    def _bite_can(self: Encounter, srd: Srd, dog: Combatant, t: Combatant, then: str) -> bool:
        if size_rank(self, srd, t) > SIZES.index("Large"):
            return False
        if then == "prone":
            return "prone" not in t.conditions and "prone" not in t.condition_immunities
        return then != "grapple" or (dog.grappling is None and "grappled" not in t.condition_immunities)
