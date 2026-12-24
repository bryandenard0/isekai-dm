"""Druid features in a fight: Wild Shape and the Circle of the Land's Land's Aid."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.bard import spend_a_slot
from isekai_dm.combat.combatant import Combatant, _speed, combatant_save
from isekai_dm.combat.hp import apply_hit, heal
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.spellcasting import spell_save_dc
from isekai_dm.srd import Srd, SrdLookupError

PHYSICAL = ("str", "dex", "con")
LANDS_AID = "land-lands-aid"


@dataclass
class WildForm:
    beast: str
    saved_ac: int
    saved_speed: int
    saved_scores: dict[str, int]
    saved_saves: dict[str, int]


def beast_skill(srd: Srd, beast: str, skill: str | None) -> int | None:
    """A Beast stat block's listed skill bonus, if it lists one."""
    if not skill:
        return None
    key = f"skill-{srd.skill(skill)['index']}"
    return next((p["value"] for p in srd.monster(beast).get("proficiencies", [])
                 if p["proficiency"]["index"] == key), None)


LANDS_AID_RANGE = 60


class DruidFeatures:
    """Druid actions, mixed into Encounter (which provides combatants, turns, rng, use, _get, after_damage)."""

    wild_forms: dict[str, WildForm]

    def wild_shape(self, srd: Srd, form: str) -> str:
        """Bonus Action: shift into a known Beast form (or into another one while already shifted)."""
        druid = self.actor
        ch = druid.character
        if ch is None or "wild-shape" not in uses_left(srd, ch):
            raise ActionError(f"{druid.name} doesn't have Wild Shape (Druid level 2).")
        try:
            beast = srd.monster(form)
        except SrdLookupError as e:
            raise ActionError(str(e)) from e
        if beast["index"] not in ch.wild_forms:
            known = ", ".join(srd.monster(f)["name"] for f in ch.wild_forms)
            raise ActionError(f"{druid.name} doesn't know the {beast['name']} form. Known forms: {known}.")
        if uses_left(srd, ch)["wild-shape"] == 0:
            raise ActionError(f"{druid.name} has no Wild Shape left; one use returns on a Short Rest.")
        require_can_act(druid)
        self.use("bonus_action")
        if druid.id in self.wild_forms:
            self._end_wild_shape(druid)
        druid.character = ch = spend(srd, ch, "wild-shape")
        self.wild_forms[druid.id] = WildForm(beast["index"], druid.ac, druid.speed, dict(druid.ability_scores),
                                             dict(druid.save_bonuses))
        pb = proficiency_bonus(ch.level)
        beast_saves = {p["proficiency"]["index"].removeprefix("saving-throw-"): p["value"]
                       for p in beast.get("proficiencies", []) if p["proficiency"]["index"].startswith("saving-throw-")}
        for a in PHYSICAL:
            druid.ability_scores[a] = beast[{"str": "strength", "dex": "dexterity", "con": "constitution"}[a]]
            own = modifier(druid.ability_scores[a]) + (pb if a in ch.save_proficiencies else 0)
            druid.save_bonuses[a] = (max(own, beast_saves.get(a, modifier(druid.ability_scores[a])))
                                     + sum(v for _, v in gear.save_parts(ch)))      # worn gear goes on working
        druid.ac = beast["armor_class"][0]["value"] + sum(v for _, v in gear.protection(ch))
        druid.speed = _speed(beast["speed"])
        druid.temp_hp = max(druid.temp_hp, ch.level)
        left = uses_left(srd, ch)["wild-shape"]
        return (f"🐾 {druid.name} shifts into a {beast['name']}: AC {druid.ac}, {druid.temp_hp} temporary HP. "
                f"({left} Wild Shape left)")

    def _lands_aid_area(self, druid, creatures: list, at: str | None) -> None:
        """Land's Aid on a board: a 10-foot-radius Sphere centered within 60 ft, with a clear line to it; every
        creature named must be in the Sphere and not shielded from its center by walls."""
        from isekai_dm.combat.areas import area_squares
        from isekai_dm.combat.board import BoardError, cover

        board = self.board
        if board is None:
            if at is not None:
                raise ActionError("at= needs a battle board.")
            return
        if at is None:
            raise ActionError("Land's Aid fills a 10-foot-radius Sphere: place it with at= (a square within 60 ft).")
        try:
            point = board.square(at)
        except BoardError as e:
            raise ActionError(str(e)) from None
        here = board.positions[druid.id]
        d = board.distance(here, point)
        if d > LANDS_AID_RANGE:
            raise ActionError(f"{point} is {d} ft away, out of Land's Aid's range ({LANDS_AID_RANGE} ft).")
        if point != here and cover(board, here, point).level == "total":
            raise ActionError(f"There's no clear line from {druid.name} to {point}.")
        squares = area_squares(board, "sphere", 10, origin=point)
        for c in creatures:
            sq = board.positions.get(c.id)
            if sq is None or sq not in squares or (sq != point and cover(board, point, sq).level == "total"):
                raise ActionError(f"{c.name} isn't in the Sphere.")

    def lands_aid(self, srd: Srd, target_ids: list[str], heal_id: str | None, *, at: str | None = None) -> list[str]:
        """Magic action, one Wild Shape use: 2d6 Necrotic to chosen creatures (Con save for half), and one
        creature regains 2d6 HP. Allowed in Wild Shape (it isn't a spell). On a board, `at` centers its
        10-foot-radius Sphere within 60 ft, and every creature named must be in it."""
        druid = self.actor
        ch = druid.character
        if ch is None or LANDS_AID not in druid.features:
            raise ActionError(f"{druid.name} doesn't have Land's Aid (Circle of the Land, Druid level 3).")
        if not target_ids:
            raise ActionError("Choose at least one creature for Land's Aid's thorns.")
        if uses_left(srd, ch)["wild-shape"] == 0:
            raise ActionError(f"{druid.name} has no Wild Shape left for Land's Aid.")
        targets = [self._get(t) for t in dict.fromkeys(target_ids)]
        healed = self._get(heal_id) if heal_id is not None else None
        if healed is not None and healed.dead:
            raise ActionError(f"{healed.name} is dead; Land's Aid can't heal them.")
        self._lands_aid_area(druid, targets + ([healed] if healed is not None else []), at)
        require_can_act(druid)
        if not self.turns[druid.id].action:
            raise ActionError("You've already used your action this turn.")
        self.use("action")
        druid.character = spend(srd, ch, "wild-shape")
        dc = spell_save_dc(srd, ch)
        damage = roll(DiceExpr(2, 6), self.rng).total
        notes: list[str] = []
        for t in targets:
            save = combatant_save(t, "con", dc, self.rng, dodging=self.turns[t.id].dodging, harm=True)
            report = apply_hit(t, [(damage // 2 if save.success else damage, "necrotic")], nonlethal=self.nonlethal)
            verb, shown = ("saves" if save.success else "fails"), ("automatic failure" if save.auto_fail
                                                                    else save.shown)
            notes.append(f"🌸 {t.name} {verb} {shown} vs DC {dc} and takes {report.taken} necrotic damage.")
            notes += self.after_damage(t.id, report)
        if healed is not None:
            notes.append(f"🌸 {healed.name} regains {heal(healed, roll(DiceExpr(2, 6), self.rng).total)} HP.")
        return notes

    def wild_resurgence(self, srd: Srd, option: str, level: int | None = None) -> str:
        """No action. "wild-shape": a spell slot becomes a use of Wild Shape when none are left, once a turn.
        "spell-slot": a use of Wild Shape becomes a level 1 slot, once per Long Rest."""
        druid = self.actor
        ch = druid.character
        if ch is None or "druid-wild-resurgence" not in druid.features:
            raise ActionError(f"{druid.name} doesn't have Wild Resurgence (Druid level 5).")
        require_can_act(druid)
        left = uses_left(srd, ch)
        if option == "wild-shape":
            if left["wild-shape"]:
                raise ActionError("Wild Resurgence brings Wild Shape back only when it has no uses left.")
            self._once(druid, "wild-resurgence", "Wild Resurgence")
            level, ch = spend_a_slot(srd, druid, level)
            self._once_per_turn.add((druid.id, "wild-resurgence"))
            spent = {**ch.resources_spent, "wild-shape": ch.resources_spent["wild-shape"] - 1}
            druid.character = replace(ch, resources_spent={k: v for k, v in spent.items() if v})
            return f"🌿 {druid.name} turns a level {level} slot into a use of Wild Shape."
        if not left["wild-shape"]:
            raise ActionError(f"{druid.name} has no uses of Wild Shape left to trade.")
        if not left["wild-resurgence"]:
            raise ActionError("Wild Resurgence gives a spell slot once per Long Rest, and it's been used.")
        ch = spend(srd, spend(srd, ch, "wild-shape"), "wild-resurgence")
        druid.character = replace(ch, created_slots={**ch.created_slots, 1: ch.created_slots.get(1, 0) + 1})
        return f"🌿 {druid.name} turns a use of Wild Shape into a level 1 spell slot."

    def leave_wild_shape(self) -> str:
        """Bonus Action: return to the Druid's own shape."""
        druid = self.actor
        if druid.id not in self.wild_forms:
            raise ActionError(f"{druid.name} isn't in Wild Shape.")
        self.use("bonus_action")
        return self._end_wild_shape(druid)

    def _end_wild_shape(self, druid: Combatant) -> str:
        form = self.wild_forms.pop(druid.id)
        druid.ac, druid.speed = form.saved_ac, form.saved_speed
        druid.ability_scores.update({a: form.saved_scores[a] for a in PHYSICAL})
        druid.save_bonuses.update({a: form.saved_saves[a] for a in PHYSICAL})
        return f"🐾 {druid.name}'s Wild Shape ends."

    def _wild_shape_lapses(self) -> list[str]:
        """Wild Shape ends when the Druid drops to 0 HP, dies or is Incapacitated."""
        notes = []
        for druid_id in list(self.wild_forms):
            druid = self.combatants[druid_id]
            if druid.dead or druid.hp == 0 or "incapacitated" in druid.conditions:
                notes.append(self._end_wild_shape(druid))
        return notes
