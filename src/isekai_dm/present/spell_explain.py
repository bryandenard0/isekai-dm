"""Plain-language lines for spells: who cast what, each target's roll and result, slots left."""
from __future__ import annotations

import re

from isekai_dm.combat.casting import MONSTER_SPELLS
from isekai_dm.combat.spells import DOES_NOT_SLEEP, POTENT_NOTE, SpellResult, TargetOutcome
from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character
from isekai_dm.rules.spellcasting import max_slots, slots_left
from isekai_dm.srd import Srd


def _damage_words(amount: int, damage_type: str) -> str:
    return f"{amount} {damage_type} damage" if damage_type else f"{amount} damage"


def _fate(o: TargetOutcome, name: str) -> str:
    d = o.damage
    if d is None:
        return ""
    if d.died:
        return f" {name} is defeated."
    if d.knocked_out:
        return f" {name} is knocked out."
    if d.dropped_to_zero:
        return f" {name} falls unconscious!"
    return ""


def _attack_line(o: TargetOutcome, name: str) -> str:
    d20, bonus = o.attack_roll, o.attack_bonus
    sign = "+" if bonus >= 0 else "-"
    head = f"→ {name}: {d20.total} {sign} {abs(bonus)} = {d20.total + bonus} vs AC {o.target_ac}."
    if not o.hit:
        if o.damage is not None and POTENT_NOTE in o.notes:
            return f"{head} Miss. {_potent(o)}{_fate(o, name)}"
        return f"{head} Miss."
    verdict = "Critical hit" if o.critical else "Hit"
    agonizing = next((n for n in o.notes if n.startswith(AGONIZING)), None)
    extra = f" (Agonizing Blast +{agonizing.split('+')[1].split()[0]})" if agonizing else ""
    return f"{head} {verdict} for {_damage_words(o.damage.taken, o.damage.damage_type)}{extra}.{_fate(o, name)}"


AGONIZING = "Agonizing Blast:"


def _potent(o: TargetOutcome) -> str:
    return f"Potent Cantrip: {_damage_words(o.damage.taken, o.damage.damage_type)} (half)."


def _failure_effects(o: TargetOutcome) -> str:
    parts = []
    if o.damage is not None:
        parts.append(f"{_damage_words(o.damage.taken, o.damage.damage_type)}.")
    parts += [f"{c.title()}." for c in o.conditions]
    return " ".join(parts) or "the spell takes effect (see below)."


def _save_line(o: TargetOutcome, name: str, half: bool) -> str:
    s = o.save
    if s.roll is None and any(n.endswith(DOES_NOT_SLEEP) for n in s.reasons):
        return f"→ {name} {DOES_NOT_SLEEP}"
    if s.roll is None and s.success:  # Careful Spell
        return f"→ {name} succeeds automatically (Careful Spell)."
    if s.auto_fail:
        match = re.search(r"while (\w+)", s.reasons[0]) if s.reasons else None
        why = f" ({match.group(1)})" if match else ""
        return f"→ {name} automatically fails{why}. {_failure_effects(o)}{_fate(o, name)}"
    head = f"→ {name}: {ABILITY_NAMES[s.ability]} save {s.shown} vs DC {s.dc}."
    if s.success:
        if o.damage is not None and half:
            kind = f" {o.damage.damage_type}" if o.damage.damage_type else ""
            return f"{head} Success: half damage, {o.damage.taken}{kind}.{_fate(o, name)}"
        if o.damage is not None and POTENT_NOTE in o.notes:
            return f"{head} Success: {_potent(o)}{_fate(o, name)}"
        return f"{head} Success: no effect."
    return f"{head} Failure: {_failure_effects(o)}{_fate(o, name)}"


def _is_area_note(note: str) -> bool:
    """An area spell's summary ("... catches ..."), a creature shielded from it, or its cover on a save."""
    return (" catches " in note and ": a " in note) or " is shielded from the " in note \
        or note.endswith((" catches no one.", " to its Dexterity save."))


def explain_spell(r: SpellResult, names: dict[str, str]) -> str:
    caster = names.get(r.caster_id, r.caster_id)
    cost = "cantrip" if r.slot_level == 0 else "no slot" if r.free else f"level {r.slot_level} slot"
    lines = [f"✨ {caster} calls on {r.spell.name} again{'' if r.innate else ' (no new slot)'}." if r.again
             else f"✨ {caster} casts {r.spell.name}{'' if r.innate else f' ({cost})'}."]
    # where an area landed, and who tried to stop the spell, read before who saved
    area = [n for n in r.notes if _is_area_note(n) or " answers with Counterspell " in n]
    lines += area
    for o in r.outcomes:
        name = names.get(o.target_id, o.target_id)
        for reason in o.notes if o.attack_roll is not None else ():
            if reason == POTENT_NOTE or reason.startswith(AGONIZING):
                continue
            lines.append(f"📘 {reason}")
        if o.attack_roll is not None:
            lines.append(_attack_line(o, name))
        elif o.save is not None:
            lines.append(_save_line(o, name, r.spell.half_on_success))
        elif r.spell.kind == "heal":
            bonus = next((n for n in o.notes if n.startswith("Disciple of Life")), None)
            if o.notes and "dead" in o.notes[0]:
                lines.append(f"→ {name} is dead.")
            elif o.notes and bonus is None:
                lines.append(f"→ {name} is already at full HP.")
            elif bonus:
                extra = bonus.removeprefix("Disciple of Life: ").removesuffix(" HP.")
                lines.append(f"→ {name} regains {o.healed} HP (Disciple of Life {extra}).")
            else:
                lines.append(f"→ {name} regains {o.healed} HP.")
        elif o.damage is not None:
            lines.append(f"→ {name}: hit for {_damage_words(o.damage.taken, o.damage.damage_type)}.{_fate(o, name)}")
    p = r.spell
    show_text = p.kind in ("utility", "rider") or p.level > 0 or (p.kind == "save" and not p.dice
                                                                 and not p.conditions_on_fail)
    for note in r.notes:
        if note in area:
            continue
        if note == p.rules_text:
            if r.innate:           # a foe's spell: one plain sentence, once per casting
                lines += [] if r.again else [f"📜 {MONSTER_SPELLS[p.index]}"]
            elif show_text:
                lines.append(f"📜 {note}")
        else:
            lines.append(note)
    return "\n".join(lines)


def render_slots(srd: Srd, ch: Character) -> str:
    """'Slots left: level 1 ●○ · level 2 ●●' (● available, ○ spent); '' for non-casters."""
    full, left = max_slots(srd, ch), slots_left(srd, ch)
    if not full:
        return ""
    groups = [f"level {n} " + "●" * left[n] + "○" * (full[n] - left[n]) for n in sorted(full)]
    return "Slots left: " + " · ".join(groups)
