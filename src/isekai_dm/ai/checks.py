"""The DM's one tool: ask for a check or saving throw. The engine validates the request, rolls it with the character's
real modifiers, posts the roll, and hands the result back for the DM to narrate."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.gifts.prices import drags
from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import combine_modes
from isekai_dm.rules.features import swagger_can_help, swagger_streak
from isekai_dm.rules.gear import check_edge
from isekai_dm.rules.resolve import CheckResult, ability_check, saving_throw
from isekai_dm.srd import Srd
from isekai_dm.srd.loader import SrdLookupError

ABILITY_KEYS = ["str", "dex", "con", "int", "wis", "cha"]
DC_RANGE = (5, 30)

CHECK_TOOL = {
    "name": "request_check",
    "description": ("Ask one character for an ability check or a saving throw. The rules engine rolls it with the "
                    "character's real modifiers and returns the result; narrate the outcome after it returns. "
                    "Use it whenever an action's outcome is uncertain and failure would matter. DCs: 10 easy, "
                    "12 moderate, 15 hard, 20 very hard (5 to 30)."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "character": {"type": "string", "description": "The character's name, as in the party list."},
            "kind": {"type": "string", "enum": ["check", "save"]},
            "ability": {"type": "string", "enum": ABILITY_KEYS},
            "skill": {"type": ["string", "null"],
                      "description": "An SRD skill such as Stealth or Perception, for checks only; null otherwise."},
            "dc": {"type": "integer", "description": "The difficulty class, 5 to 30."},
            "reason": {"type": "string", "description": "What the roll is for, in a few words."},
        },
        "required": ["character", "kind", "ability", "skill", "dc", "reason"],
        "additionalProperties": False,
    },
}


@dataclass(frozen=True)
class CheckOutcome:
    line: str | None      # the roll as posted in the thread; None when refused
    result: str           # the tool_result text for the DM
    is_error: bool
    check: CheckResult | None = None    # the engine's roll, for teaching tips (Plan 6c)
    character: Character | None = None


def _refuse(reason: str) -> CheckOutcome:
    return CheckOutcome(None, reason, True)


def _plus(value: int) -> str:
    return f"+ {value}" if value >= 0 else f"- {-value}"


def resolve_check(srd: Srd, party: dict[str, tuple], call: dict, rng, *, quiet: frozenset[str] = frozenset()) -> CheckOutcome:
    """`party` maps lower-case names to (Character, present). Nothing is rolled unless the whole request is valid.
    `quiet`: the lower-case names of those who switched Swagger Streak off. The outcome's character may have spent it."""
    missing = [k for k in CHECK_TOOL["input_schema"]["required"] if k not in call]
    if missing:
        return _refuse(f"The request is missing {', '.join(missing)}.")
    name = str(call["character"]).strip()
    entry = party.get(name.lower())
    if entry is None:
        return _refuse(f"{name} is not in this party. Ask one of: {', '.join(c.name for c, _ in party.values())}.")
    ch, present = entry
    if not present:
        return _refuse(f"{ch.name} is away and not in this scene.")
    kind = call["kind"]
    if kind not in ("check", "save"):
        return _refuse("kind must be check or save.")
    ability = str(call["ability"]).strip().lower()
    if ability not in ABILITY_NAMES:
        return _refuse(f"'{call['ability']}' is not an ability. Use one of: {', '.join(ABILITY_KEYS)}.")
    dc = call["dc"]
    if not isinstance(dc, int) or not DC_RANGE[0] <= dc <= DC_RANGE[1]:
        return _refuse(f"DC must be between {DC_RANGE[0]} and {DC_RANGE[1]}.")
    skill_name = call["skill"].strip() if isinstance(call["skill"], str) and call["skill"].strip() else None
    skill = None
    if skill_name:
        if kind == "save":
            return _refuse("A saving throw has no skill; send skill as null.")
        try:
            skill = srd.skill(skill_name)
        except SrdLookupError as e:
            return _refuse(str(e).strip("'\""))
        if skill["ability_score"]["index"] != ability:
            uses = ABILITY_NAMES[skill["ability_score"]["index"]]
            return _refuse(f"{skill['name']} uses {uses}, not {ABILITY_NAMES[ability]}.")

    skill_index = skill["index"] if skill else None
    held_back = drags(ch, kind, ability, skill_index) or (kind == "check" and ch.gift_unsteady)
    helps, hinders = check_edge(srd, ch, skill_index) if kind == "check" else ((), ())
    mode = combine_modes(bool(helps), bool(held_back or hinders))
    tired = (("Exhaustion", -2 * ch.exhaustion),) if ch.exhaustion else ()
    if kind == "save":
        r = saving_throw(ch, ability, dc=dc, rng=rng, mode=mode, extra_parts=tired)
        label = f"{ABILITY_NAMES[ability]} save"
    else:
        r = ability_check(srd, ch, ability, dc=dc, rng=rng, skill=skill["name"] if skill else None, mode=mode,
                          extra_parts=tired)
        ch = replace(ch, gift_unsteady=False) if ch.gift_unsteady else ch
        label = f"{skill['name']} ({ABILITY_NAMES[ability]}) check" if skill else f"{ABILITY_NAMES[ability]} check"
    why = [*(["Disadvantage: their Gift's price"] if held_back else []), *(f"Disadvantage: {n}" for n in hinders),
           *(f"Advantage: {n}" for n in helps)]
    line = _line(ch.name, label, r) + (f" ({'; '.join(why)})" if why else "")
    if ch.name.lower() not in quiet and swagger_can_help(srd, ch, r):
        r, ch = swagger_streak(srd, ch, r, rng)
        line = "\n".join([line, *r.notes])
    return CheckOutcome(line, _result(ch.name, label, r), False, r, ch)


def _line(name: str, label: str, r: CheckResult) -> str:
    verdict = "Success!" if r.success else "Failure."
    return f"🎲 {name} · {label}: {r.roll.total} {_plus(r.bonus)} = {r.total} vs DC {r.dc}. {verdict}"


def _result(name: str, label: str, r: CheckResult) -> str:
    article = "an" if label[0] in "AEIOU" else "a"
    return (f"{name} rolled {r.total} against DC {r.dc} on {article} {label}: "
            f"{'success' if r.success else 'failure'}.")
