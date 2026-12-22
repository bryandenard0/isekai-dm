"""Gifts that are always on, or that answer something small by themselves the first time it comes up."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.movement import reach_of
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.tricks import Trick, gift_dc
from isekai_dm.gifts.tricks.common import dice
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.srd import load_srd

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.combat.encounter import Encounter

TRICKS = tuple(Trick(key, moment) for key, moment in (
    ("cats-landing", "always"), ("first-to-the-door", "fight_start"), ("pocket-candle", "fight_start"),
    ("homeward-steel", "always"), ("stubborn-boots", "always"), ("tripwire-shadow", "always"),
    ("steady-pulse", "save"), ("possums-mercy", "down"), ("weatherwise", "hurt"), ("nape-prickle", "turn_start"),
    ("helping-elbow", "always"), ("marching-song", "fight_start"),
))


class PassiveTricks:
    # --- being moved or knocked down --------------------------------------------------------------------------
    def _stands_firm(self: Encounter, c: Combatant) -> str:
        """Stubborn Boots: the first thing that would move them or knock them Prone doesn't."""
        g = self._trick_ready(c, "stubborn-boots")
        if g is None:
            return ""
        self.gift_notes += self._pay_trick(c, g)
        return f"{c.name}'s Stubborn Boots hold: they don't budge."

    def _unmoved(self: Encounter, c: Combatant) -> str:
        """Why a push doesn't move this creature, or ""."""
        if self._lasting("living-wall", c.id):
            return f"{c.name} is a Living Wall and can't be moved."
        return self._stands_firm(c)

    # --- moving ------------------------------------------------------------------------------------------------
    def _gift_steps(self: Encounter, mover: Combatant, left, sq) -> tuple[list[str], bool]:
        """One step of a walk, from `left` to `sq`: (what Gifts did, whether the mover fell)."""
        lines: list[str] = []
        trail = self._lasting("frost-print", mover.id)
        if trail is not None and mover.id == self.current and trail["turn"] == self.round:
            from isekai_dm.gifts.tricks.hooks import ICE
            for z in self.zones:
                if z.spell == ICE and z.caster_id == mover.id:
                    z.squares = z.squares | {left}
        if mover.conscious:
            for c, g in self._holders("tripwire-shadow"):
                at = self.board.positions.get(c.id)
                if c.side == mover.side or at is None:
                    continue
                reach = reach_of(load_srd(), c)
                if self.board.distance(left, at) <= reach < self.board.distance(sq, at):
                    turn = self.turns[mover.id]
                    turn.movement = max(0, turn.movement - 10)
                    lines += [(f"🌀 Tripwire Shadow: {mover.name} stumbles leaving {c.name}'s reach and loses 10 ft of "
                              "movement."), *self._pay_trick(c, g)]
        slipped = self._slip(mover, sq)
        return lines + slipped[0], slipped[1]

    def _slip(self: Encounter, c: Combatant, sq) -> tuple[list[str], bool]:
        """A foe on Frost Print's ice: a Dexterity save or Prone."""
        from isekai_dm.gifts.tricks.hooks import ICE
        layer = next((self.combatants[z.caster_id] for z in self.zones if z.spell == ICE and sq in z.squares
                      and self.combatants[z.caster_id].side != c.side), None)
        if layer is None or c.down or "prone" in c.conditions:
            return [], False
        dc = gift_dc(layer.character)
        save = combatant_save(c, "dex", dc, self.rng, dodging=self.turns[c.id].dodging)
        shown = "an automatic failure" if save.auto_fail else f"{save.total} against DC {dc}"
        if save.success:
            return [f"❄️ {c.name} keeps their footing on the ice (Dexterity save: {shown})."], False
        fell, why = add_condition(c, "prone")
        return [f"❄️ {c.name} slips on the ice (Dexterity save: {shown}) and falls Prone." if fell else f"❄️ {why}"], fell

    # --- the start of a turn -------------------------------------------------------------------------------------
    def _strike_up(self: Encounter) -> list[str]:
        """Marching Song, as the first round begins."""
        if self.marched:
            return []
        self.marched = True
        ready = self._holders("marching-song")
        if not ready:
            return []
        c, g = max(ready, key=lambda x: x[1].number(x[0].character.level))
        feet = g.number(c.character.level)
        self._last("marching-song", c.id, "fight", feet=feet)
        return [f"🌀 Marching Song: {c.name}'s whole party has {feet} ft more speed this round.", *self._pay_trick(c, g)]

    def _nape_prickle(self: Encounter, c: Combatant) -> list[str]:
        g = holds(c.character, "nape-prickle")
        if g is None or self.board is None or not c.conscious:
            return []
        feet = g.number(c.character.level)
        if not any(o.side != c.side and o.conscious and self._gift_near(c.id, o.id, feet)
                   for o in (self.combatants[x] for x in self.hide_totals)):
            return []
        return [f"🌀 Nape Prickle: something hidden is within {feet} ft of {c.name}."]

    # --- damage and saves ------------------------------------------------------------------------------------------
    def _weathered(self: Encounter, c: Combatant, kind: str) -> bool:
        """Weatherwise: the first fire or cold damage of the day is halved."""
        g = self._trick_ready(c, "weatherwise", awake=False) if kind in ("fire", "cold") else None
        if g is None:
            return False
        self.gift_notes += [f"🌀 Weatherwise: the {kind} damage to {c.name} is halved.", *self._pay_trick(c, g)]
        return True

    def _steady(self: Encounter, c: Combatant, save) -> int:
        """Steady Pulse: 1d4 on a Concentration save that would fail by little enough for it to matter."""
        g = self._trick_ready(c, "steady-pulse")
        if g is None or save.success or save.auto_fail or save.total + 4 < save.dc:
            return 0
        n = roll(DiceExpr(1, 4), self.rng).total
        self.gift_notes += [f"🌀 Steady Pulse: {c.name} adds {n} to the save.", *self._pay_trick(c, g)]
        return n

    # --- what Bonus Action Gifts leave running ------------------------------------------------------------------------
    def _green_hour(self: Encounter, c: Combatant) -> list[str]:
        """A Bloodied ally of the holder, still up, starts a turn within 10 feet."""
        from isekai_dm.combat.hp import heal
        for x in self.lasting_gifts:
            me = self.combatants[x["by"]]
            if (x["trick"] == "green-hour" and me.conscious and c.id != me.id and c.side == me.side and c.conscious
                    and c.bloodied and self._gift_near(me.id, c.id, 10)):
                return [f"🌀 Green Hour: {c.name} regains {heal(c, dice(self, x['dice']))} HP."]
        return []

    def _thorns(self: Encounter, c: Combatant) -> list[str]:
        """Bramble Pelt: a foe ends its turn beside the holder."""
        from isekai_dm.gifts.tricks.common import hurt
        lines = []
        for x in list(self.lasting_gifts):
            me = self.combatants[x["by"]]
            if (x["trick"] == "bramble-pelt" and me.conscious and c.side != me.side and c.conscious
                    and self._gift_near(me.id, c.id, 5)):
                taken, after = hurt(self, c, dice(self, x["dice"]), "piercing")
                lines += [f"🌀 Bramble Pelt: {c.name} takes {taken} piercing damage.", *after]
        return lines

    def _orchard(self: Encounter, c: Combatant) -> list[str]:
        """Blade Orchard: the floating blade strikes the nearest foe in sight as the holder's turn ends."""
        from isekai_dm.gifts.tricks.common import hurt
        x = self._lasting("blade-orchard", c.id)
        if x is None or not c.conscious:
            return []
        foe = self._nearest_foe(c, 30)
        if foe is None:
            return []
        taken, after = hurt(self, foe, dice(self, x["dice"]), "force")
        return [f"🌀 Blade Orchard: the floating blade strikes {foe.name} for {taken} force damage.", *after]

    def _nearest_foe(self: Encounter, c: Combatant, feet: int, *, start: str | None = None, skip: str | None = None):
        """The closest standing foe of `c` that it can see, measured from `start` (default: from `c` itself)."""
        start = start or c.id
        foes = [o for o in self.combatants.values() if o.side != c.side and o.conscious and o.id != skip
                and not self._hidden_from(c, o) and self._gift_near(start, o.id, feet)]
        if self.board is None:
            return foes[0] if foes else None
        return min(foes, key=lambda o: (self.board.distance_between(start, o.id), o.hp, o.name), default=None)
