"""Where the fight asks the unique Gifts whether they answer. Mixed into Encounter, which calls these hooks at the start
and end of turns, around attacks and damage, and on every step. What a Gift does lives in passive.py and answers.py."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.conditions import effective_speed, remove_condition
from isekai_dm.combat.sight import CANDLE, OWN_DARK, Light, Zone
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.model import UniqueGift, growth_steps, unique_uses
from isekai_dm.gifts.tricks import actions, all_tricks, answers, passive, strikes
from isekai_dm.rules.gift_uses import gift_uses_left

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.combat.encounter import Encounter

ROOTED, STATUE, FROZEN = "gift-rooted", "gift-statue", "gift-frozen"
STONES, ICE, TIDE = "gift:loose-stones", "gift:frost-print", OWN_DARK   # Zone.spell of the Gifts' zones


class TrickFeatures(passive.PassiveTricks, actions.ActionTricks, strikes.StrikeTricks, answers.AnswerTricks):
    """`lasting_gifts` holds what outlasts the moment: {"trick", "by", "ends": "start" | "end" | "fight", "who": whose
    turn it counts, "left": how many of those, "undo": [(kind, creature, what)], ...}."""

    def _wake_gifts(self: Encounter) -> None:
        """As the fight begins."""
        for c in self.combatants.values():
            c.fight = self
            g = holds(c.character, "pocket-candle")
            if g is not None and self.board is not None:
                self.lights.append(Light(CANDLE, g.number(c.character.level), 0, carrier=c.id))
            self._remember_turn(c)

    # --- who has what, and is it ready ---------------------------------------------------------------------
    def _trick_left(self: Encounter, c: Combatant, g: UniqueGift) -> int | None:
        if g.per == "fight":
            return unique_uses(g, c.character.level) - self.fight_gifts.get(c.id, 0)
        return gift_uses_left(c.character)

    def _trick_ready(self: Encounter, c: Combatant, trick: str, *, awake: bool = True) -> UniqueGift | None:
        """This creature's Gift, if it has this trick and it can work right now."""
        g = holds(c.character, trick)
        if g is None or c.dead or (awake and (not c.conscious or "incapacitated" in c.conditions)):
            return None
        left = self._trick_left(c, g)
        if left is not None and (left < 1 or "gift" in (self.auto_reactions or {}).get(c.id, ())):
            return None
        return g

    def _holders(self: Encounter, trick: str, *, awake: bool = True) -> list[tuple[Combatant, UniqueGift]]:
        """Everyone whose Gift of this kind is ready, in the order they joined the fight."""
        found = ((c, self._trick_ready(c, trick, awake=awake)) for c in self.combatants.values() if c.character)
        return [(c, g) for c, g in found if g is not None]

    def _spend_trick(self: Encounter, c: Combatant, g: UniqueGift) -> None:
        if g.per == "fight":
            self.fight_gifts[c.id] = self.fight_gifts.get(c.id, 0) + 1
        elif g.uses is not None:
            self._spend_gift(c)

    def _pay_trick(self: Encounter, c: Combatant, g: UniqueGift) -> list[str]:
        """A Gift answered by itself: one use, and its price."""
        self._spend_trick(c, g)
        self.reacted.append((c.id, "gift"))
        return self._gift_drawback(c, g) + self._gift_tip()

    def may_react(self: Encounter, cid: str) -> bool:
        """A Reaction is left, and no Stillwater Hush holds it."""
        return self.turns[cid].reaction and not self._hushed(cid)

    def _hushed(self: Encounter, cid: str) -> bool:
        return any(self.combatants[x["by"]].conscious and self._gift_near(x["by"], cid, 15)
                   for x in self.lasting_gifts if x["trick"] == "stillwater-hush")

    def _gift_near(self: Encounter, a: str, b: str, feet: int) -> bool:
        if self.board is None or a == b:
            return True
        at = self.board.positions
        return a in at and b in at and self.board.distance_between(a, b) <= feet

    # --- what lasts ----------------------------------------------------------------------------------------
    def _last(self: Encounter, trick: str, by: str, ends: str, who: str | None = None, left: int = 1,
              **more) -> dict:
        entry = {"trick": trick, "by": by, "ends": ends, "who": who or by, "left": left, "undo": [], **more}
        self.lasting_gifts.append(entry)
        return entry

    def _next_end(self: Encounter, who: str) -> int:
        """How many of `who`'s turn ends make "the end of their next turn"."""
        return 2 if who == self.current else 1

    def _lasting(self: Encounter, trick: str, by: str) -> dict | None:
        return next((x for x in self.lasting_gifts if x["trick"] == trick and x["by"] == by), None)

    def _tick_gifts(self: Encounter, when: str, who: str) -> list[str]:
        """One more start or end of `who`'s turn: end what has run its course."""
        lines: list[str] = []
        for x in [x for x in self.lasting_gifts if x["ends"] == when and x["who"] == who]:
            x["left"] -= 1
            if x["left"] < 1 and x in self.lasting_gifts:
                self.lasting_gifts.remove(x)
                lines += self._gift_over(x)
        return lines

    def _gift_over(self: Encounter, x: dict) -> list[str]:
        lines: list[str] = []
        for kind, cid, what in x["undo"]:
            c = self.combatants[cid]
            if kind == "effect":
                c.effects.discard(what)
            elif what in c.conditions:
                remove_condition(c, what)
                lines.append(f"🌀 {c.name} is no longer {what.title()}.")
        if x.get("zone"):
            self._drop_zone(x["zone"], x["by"])
        land = {"falling-star": self._star_lands, "not-yet": self._time_runs_out, "delayed-thunder": self._thunder_lands,
                "rewound-step": self._rewind}.get(x["trick"])
        return lines + (land(x) if land else [])

    # --- zones ---------------------------------------------------------------------------------------------
    def _lay_zone(self: Encounter, kind: str, spell: str, squares, by: str, name: str) -> None:
        self.zones.append(Zone(kind, frozenset(squares), by, spell, name))
        self._roughen()

    def _drop_zone(self: Encounter, spell: str, by: str) -> None:
        self.zones = [z for z in self.zones if not (z.spell == spell and z.caster_id == by)]
        self._roughen()

    def _roughen(self: Encounter) -> None:
        self.board.rough = frozenset(sq for z in self.zones if z.kind in ("stones", "vines") for sq in z.squares)

    # --- turns ---------------------------------------------------------------------------------------------
    def _remember_turn(self: Encounter, c: Combatant) -> None:
        """Where a turn began, for Rewound Step."""
        at = self.board.positions.get(c.id) if self.board is not None else None
        self.turn_began[c.id] = (at, frozenset(c.conditions))

    def _tricks_turn_start(self: Encounter, c: Combatant) -> list[str]:
        self._remember_turn(c)
        lines = self._strike_up() if self.round == 1 else []
        if self.round == 1 and c.id in self.combatants:
            song = next((x for x in self.lasting_gifts if x["trick"] == "marching-song"
                         and self.combatants[x["by"]].side == c.side), None)
            if song and effective_speed(c, c.speed):
                self.turns[c.id].movement += song["feet"]
        return [*lines, *self._green_hour(c), *self._nape_prickle(c), *self._drain_gifts()]

    def _tricks_turn_end(self: Encounter, who: str) -> list[str]:
        c = self.combatants[who]
        return [*self._thorns(c), *self._orchard(c), *self._tick_gifts("end", who), *self._drain_gifts()]

    def _drain_gifts(self: Encounter) -> list[str]:
        """What Gifts did in the middle of something that couldn't say so."""
        lines, self.gift_notes = self.gift_notes, []
        return lines

    def _trade_places(self: Encounter) -> None:
        """Borrowed Second: a new round begins with the turn order changed."""
        for a, b in self.trades:
            i, j = self.order.index(a), self.order.index(b)
            self.order[i], self.order[j] = b, a
        self.trades = []

    def _another_turn(self: Encounter) -> bool:
        """Stopped Clock: the turn that just ended is followed by another of the same creature's."""
        who, self.again = self.again, None
        c = self.combatants.get(who) if who else None
        if c is None or who != self.current or not c.conscious:
            return False
        c.effects.add(FROZEN)
        self._last("stopped-clock", who, "end", undo=[("effect", who, FROZEN)])
        return True

    # --- what a Gift forbids ---------------------------------------------------------------------------------
    def _no_blows(self: Encounter, c: Combatant) -> None:
        if STATUE in c.effects:
            raise ActionError(f"{c.name} stands like a statue and can't attack.")
        if FROZEN in c.effects:
            raise ActionError(f"The clock has stopped: {c.name} can't attack or deal damage this turn.")

    def _no_harm(self: Encounter, c: Combatant) -> None:
        """Stopped Clock also stops what hurts without an attack."""
        if FROZEN in c.effects:
            self._no_blows(c)

    def drawn_to(self: Encounter, foe_id: str) -> str | None:
        """All Eyes: the only creature this one can attack."""
        return next((x["by"] for x in self.lasting_gifts
                     if x["trick"] == "all-eyes" and foe_id in x["foes"] and self.combatants[x["by"]].conscious), None)

    def _only_target(self: Encounter, attacker: Combatant, target: Combatant) -> None:
        only = self.drawn_to(attacker.id)
        if only is not None and only != target.id:
            raise ActionError(f"{attacker.name} can attack only {self.combatants[only].name}.")

    # --- using one -------------------------------------------------------------------------------------------
    def _use_trick(self: Encounter, srd, c: Combatant, g: UniqueGift, step: dict) -> list[str]:
        """Check, spend, then do it: a refusal costs nothing."""
        t = all_tricks()[g.trick]
        if t.run is None:
            raise ActionError(f"{g.name} fires by itself.")
        if t.next_attack:
            raise ActionError(f"{g.name} works with an attack: use attack(gift=True).")
        left = self._trick_left(c, g)
        if left is not None and left < 1:
            raise ActionError(f"{g.name} has no uses left until a {'Short' if g.per == 'short' else 'Long'} Rest.")
        require_can_act(c)
        effect = t.run(self, srd, c, g, step)
        if g.when == "bonus":
            self.use("bonus_action")
        self._spend_trick(c, g)
        lines = effect()
        lines[0] = f"🌀 {g.name}: {lines[0]}"
        price = [] if t.late_price else self._gift_drawback(c, g)
        return [*lines, *price, *self._gift_tip(), *self._drain_gifts()]

    def _help_reach(self: Encounter, c: Combatant) -> int:
        """How far away they can Help with an attack (Helping Elbow)."""
        g = holds(c.character, "helping-elbow")
        return g.number(c.character.level) if g else 5

    # --- getting up -------------------------------------------------------------------------------------------
    def stand_up(self: Encounter) -> list[str]:
        """The current creature stands up from Prone for half its Speed (5 feet with Cat's Landing), if it can."""
        c, turn = self.actor, self.turns[self.current]
        speed = effective_speed(c, c.speed)
        if "prone" not in c.conditions or not c.conscious or "incapacitated" in c.conditions or not speed:
            return []
        cat = holds(c.character, "cats-landing")
        cost = 5 if cat else speed // 2
        if turn.movement < cost:
            return []
        turn.movement -= cost
        remove_condition(c, "prone")
        bonus = 5 * growth_steps(c.character.level) if cat else 0
        turn.movement += bonus
        how = f"🌀 Cat's Landing: {c.name} is on their feet again" if cat else f"🧍 {c.name} stands up"
        return [f"{how} ({cost} ft{f', then {bonus} ft more movement' if bonus else ''})."]
