"""Cleric features in a fight: Channel Divinity (Divine Spark, Turn Undead, Preserve Life)."""
from __future__ import annotations

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import IMPLIES, add_condition, remove_condition
from isekai_dm.combat.hp import apply_hit, heal
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.spellcasting import spell_save_dc
from isekai_dm.srd import Srd

SPARK_MODES = ("heal", "radiant", "necrotic")
TURNED = ("frightened", "incapacitated")
PRESERVE_LIFE = "life-preserve-life"


class ClericFeatures:
    """Cleric actions, mixed into Encounter (which provides combatants, turns, rng, use, _get, after_damage)."""

    turned: dict[str, str]  # turned Undead -> the Cleric who turned it

    def _channel_divinity_ready(self, srd: Srd) -> Combatant:
        cleric = self.actor
        ch = cleric.character
        if ch is None or ch.class_index != "cleric" or "channel-divinity" not in uses_left(srd, ch):
            raise ActionError(f"{cleric.name} doesn't have a Cleric's Channel Divinity (Cleric level 2).")
        if uses_left(srd, ch)["channel-divinity"] == 0:
            raise ActionError(f"{cleric.name} has no Channel Divinity left; one use returns on a Short Rest.")
        require_can_act(cleric)
        if not self.turns[cleric.id].action:
            raise ActionError("You've already used your action this turn.")
        return cleric

    def _spend_channel_divinity(self, srd: Srd, cleric: Combatant) -> None:
        self.use("action")
        cleric.character = spend(srd, cleric.character, "channel-divinity")

    def divine_spark(self, srd: Srd, target_id: str, mode: str) -> str:
        """Magic action: heal 1d8 + Wis, or deal it as Radiant/Necrotic damage (Con save for half)."""
        if mode not in SPARK_MODES:
            raise ActionError("Divine Spark can 'heal', or deal 'radiant' or 'necrotic' damage.")
        cleric = self._channel_divinity_ready(srd)
        if mode != "heal":
            self._no_harm(cleric)
        target = self._get(target_id)
        if target.dead:
            raise ActionError(f"{target.name} is dead; Divine Spark can't reach them.")
        self._require_within(cleric, target, 30, "Divine Spark", srd=srd, see=True)
        self._spend_channel_divinity(srd, cleric)
        amount = max(0, roll(DiceExpr(1, 8), self.rng).total + modifier(cleric.ability_scores["wis"]))
        head = f"✨ {cleric.name}'s Divine Spark: {target.name}"
        if mode == "heal":
            return f"{head} regains {heal(target, amount)} HP."
        dc = spell_save_dc(srd, cleric.character)
        save = combatant_save(target, "con", dc, self.rng, dodging=self.turns[target.id].dodging, harm=True)
        if save.success:
            amount //= 2
        report = apply_hit(target, [(amount, mode)], nonlethal=self.nonlethal)
        verb = "saves" if save.success else "fails"
        shown = "automatic failure" if save.auto_fail else save.shown
        lines = [f"{head} {verb} {shown} vs DC {dc} and takes {report.taken} {mode} damage."]
        return "\n".join(lines + self.after_damage(target.id, report))

    def turn_undead(self, srd: Srd, target_ids: list[str]) -> list[str]:
        """Magic action: each chosen Undead makes a Wis save or is Frightened and Incapacitated."""
        if not target_ids:
            raise ActionError("Name at least one Undead to turn.")
        if len(set(target_ids)) != len(target_ids):
            raise ActionError("A creature is listed twice; name each one once.")
        cleric = self._channel_divinity_ready(srd)
        targets = [self._get(t) for t in target_ids]
        for t in targets:
            if t.monster_index is None or srd.monster(t.monster_index).get("type") != "undead":
                raise ActionError(f"{t.name} isn't Undead; Turn Undead only affects Undead.")
            if t.dead:
                raise ActionError(f"{t.name} is already destroyed.")
            self._require_within(cleric, t, 30, "Turn Undead")
        self._spend_channel_divinity(srd, cleric)
        dc = spell_save_dc(srd, cleric.character)
        notes = []
        sear = 0
        if "cleric-sear-undead" in cleric.features:  # one roll for all of them
            sear = roll(DiceExpr(max(1, modifier(cleric.ability_scores["wis"])), 8), self.rng).total
        for t in targets:
            save = combatant_save(t, "wis", dc, self.rng, dodging=self.turns[t.id].dodging)
            shown = "automatic failure" if save.auto_fail else save.shown
            if save.success:
                notes.append(f"☀️ {t.name} saves {shown} vs DC {dc} and holds its ground.")
                continue
            if sear:  # before it's turned, so the damage doesn't end the turning
                report = apply_hit(t, [(sear, "radiant")], nonlethal=self.nonlethal)
                notes.append(f"☀️ Sear Undead: {t.name} takes {report.taken} radiant damage.")
                notes += self.after_damage(t.id, report)
                if t.dead or t.hp == 0:
                    notes.append(f"☀️ {t.name} is destroyed.")
                    continue
            for cond in TURNED:
                add_condition(t, cond)
            self.turned[t.id] = cleric.id
            notes.append(f"☀️ {t.name} fails {shown} vs DC {dc} and is turned: Frightened and Incapacitated.")
        return notes

    def preserve_life(self, srd: Srd, allotments: dict[str, int]) -> str:
        """Magic action: split up to 5 x Cleric level HP among Bloodied creatures, none above half its max."""
        if not allotments:
            raise ActionError("Name at least one creature to heal with Preserve Life.")
        cleric = self.actor
        if cleric.character is None or PRESERVE_LIFE not in cleric.features:
            raise ActionError(f"{cleric.name} doesn't have Preserve Life (Life Domain, Cleric level 3).")
        cleric = self._channel_divinity_ready(srd)
        pool = 5 * cleric.character.level
        targets = [(self._get(t), n) for t, n in allotments.items()]
        total = sum(n for _, n in targets)
        if total > pool:
            raise ActionError(f"Preserve Life's pool is {pool} HP; you allotted {total}.")
        for t, n in targets:
            if n < 1:
                raise ActionError(f"Give {t.name} at least 1 HP, or leave them out.")
            if t.dead:
                raise ActionError(f"{t.name} is dead; Preserve Life can't reach them.")
            self._require_within(cleric, t, 30, "Preserve Life")
            half = t.max_hp // 2
            if t.hp > half:
                raise ActionError(f"{t.name} isn't Bloodied ({t.hp}/{t.max_hp} HP); Preserve Life heals only the "
                                  "Bloodied.")
            if t.hp + n > half:
                raise ActionError(f"Preserve Life can raise {t.name} only to half their max ({half} HP); "
                                  f"give at most {half - t.hp}.")
        self._spend_channel_divinity(srd, cleric)
        healed = ", ".join(f"{t.name} regains {heal(t, n)} HP" for t, n in targets)
        return f"🌿 {cleric.name}'s Preserve Life: {healed}."

    def _free_turned(self, undead_id: str) -> list[str]:
        undead = self.combatants[undead_id]
        del self.turned[undead_id]
        remove_condition(undead, "frightened")
        if not any(src in undead.conditions for src, implied in IMPLIES.items() if "incapacitated" in implied):
            remove_condition(undead, "incapacitated")  # keep it while Paralyzed, Stunned, etc. still imply it
        return [] if undead.dead else [f"{undead.name} shakes off Turn Undead."]

    def _turn_undead_lapses(self) -> list[str]:
        """Turned creatures are freed when their Cleric is Incapacitated or dies."""
        notes: list[str] = []
        for undead_id, cleric_id in list(self.turned.items()):
            cleric = self.combatants[cleric_id]
            if cleric.dead or cleric.hp == 0 or "incapacitated" in cleric.conditions:
                notes += self._free_turned(undead_id)
        return notes
