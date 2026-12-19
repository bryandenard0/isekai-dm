"""Teaching tips for checks and saves, written by the rules engine from the roll's own breakdown. Every number in a
tip is one of the roll's parts, so a tip cannot teach a rule wrong."""
from __future__ import annotations

from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character
from isekai_dm.rules.resolve import EXPERTISE, PROFICIENCY, CheckResult
from isekai_dm.srd import Srd

LESSON_CHECK = "ability-check"
LESSON_SAVE = "saving-throw"
_END = "Meet or beat the DC to succeed."


def _signed(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def tip_key(r: CheckResult) -> str:
    if r.kind == "save":
        return f"save:{r.ability}"
    return f"skill:{r.skill}" if r.skill else f"ability:{r.ability}"


def lesson_of(r: CheckResult) -> str:
    return LESSON_SAVE if r.kind == "save" else LESSON_CHECK


def check_tip(srd: Srd, ch: Character, r: CheckResult) -> str:
    ability = ABILITY_NAMES[r.ability]
    parts = dict(r.parts)
    mod = parts.pop(ability)
    prof = parts.pop(PROFICIENCY, None)
    expertise = parts.pop(EXPERTISE, None)
    extras = " ".join(f"{label} adds {_signed(v)}." for label, v in parts.items())
    extras = f"{extras} " if extras else ""
    name = ch.name
    if r.kind == "save":
        cls = srd.cls(ch.class_index)["name"]
        if prof is not None:
            body = (f"Roll a d20 and add the {ability} save bonus: the {ability} modifier {_signed(mod)}, plus the "
                    f"proficiency bonus {_signed(prof)}, because {cls}s are trained in {ability} saves.")
        else:
            body = (f"Roll a d20 and add the {ability} save bonus, which is just the {ability} modifier "
                    f"{_signed(mod)}: {cls}s aren't trained in {ability} saves.")
        return (f"💡 A saving throw is {name} resisting something. {body} {extras}{_END} "
                f"On your sheet: Saving Throws, {ability}.")
    if r.skill is None:
        return (f"💡 An ability check with no skill uses the {ability} modifier ({_signed(mod)}). {extras}Roll a "
                f"d20, add it, and meet or beat the DC. On your sheet: Abilities, {ability}.")
    skill = srd.skill(r.skill)["name"]
    head = f"💡 An ability check tests what {name} can do. {skill} uses {ability}: roll a d20 and add the {ability} " \
           f"modifier {_signed(mod)}"
    if prof is not None:
        bonus = prof + (expertise or 0)
        doubled = ", doubled by Expertise" if expertise is not None else ""
        body = f"{head}, plus the proficiency bonus {_signed(bonus)}, because {name} is trained in {skill}{doubled}."
    else:
        body = f"{head}. {name} isn't trained in {skill}, so there's no proficiency bonus."
    return f"{body} {extras}{_END} On your sheet: Skills, {skill}."
