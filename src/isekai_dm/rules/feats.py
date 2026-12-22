"""The level 4 choice: raise ability scores, or take one of the feats the engine plays out. Also who has a feat: a
background gives one too."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.abilities import modifier, normalize_ability
from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import Srd, SrdLookupError

FEATS = ("alert", "grappler", "savage-attacker", "skilled")
WAITING = ("magic-initiate",)                    # needs a second spell list
GRAPPLER_SCORE = 13
ABILITY_FEAT_LEVEL = 4
SCORE_CAP = 20
SKILLED_COUNT = 3


def background_feat(srd: Srd, ch: Character) -> str | None:
    return (srd.background(ch.background_index).get("feat") or {}).get("index")


def has_feat(srd: Srd, ch: Character, index: str) -> bool:
    return index in ch.feats or index == background_feat(srd, ch)


def feat_names(srd: Srd, ch: Character) -> list[str]:
    """The feats that do something in play: the background's first, then the ones chosen."""
    owned = dict.fromkeys(f for f in (background_feat(srd, ch), *ch.feats) if f in FEATS)
    return [srd.feat(f)["name"] for f in owned]


def raise_abilities(ch: Character, increase: dict[str, int]) -> Character:
    """+2 to one ability or +1 to two, none above 20. A better Constitution modifier counts for every level."""
    try:
        points = {normalize_ability(a): n for a, n in increase.items()}
    except (KeyError, ValueError) as e:
        raise CreationError(str(e)) from e
    if len(points) != len(increase) or sorted(points.values()) not in ([2], [1, 1]):
        raise CreationError("An Ability Score Improvement is +2 to one ability, or +1 to two.")
    scores = dict(ch.ability_scores)
    for ability, n in points.items():
        scores[ability] += n
        if scores[ability] > SCORE_CAP:
            raise CreationError(f"{ability.upper()} can't go above {SCORE_CAP}.")
    hp = (modifier(scores["con"]) - modifier(ch.ability_scores["con"])) * ch.level
    return replace(ch, ability_scores=scores, max_hp=ch.max_hp + hp, current_hp=ch.current_hp + hp)


def take_feat(srd: Srd, ch: Character, name: str, skills=()) -> Character:
    try:
        record = srd.feat(name)
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    index = record["index"]
    needs = (record.get("prerequisites") or {}).get("minimum_level", 0)
    if needs > ch.level:
        raise CreationError(f"{record['name']} needs level {needs}.")
    if index in WAITING:
        raise CreationError(f"{record['name']} comes with a later update. For now: {_choices(srd)}.")
    if index not in FEATS:
        raise CreationError(f"{record['name']} isn't a level {ABILITY_FEAT_LEVEL} choice. Choose from: "
                            f"{_choices(srd)}.")
    if index != "skilled" and has_feat(srd, ch, index):
        raise CreationError(f"{ch.name} already has {record['name']}.")
    if index == "skilled":
        ch = _skilled(srd, ch, list(skills))
    elif skills:
        raise CreationError("Only Skilled picks new skills.")
    if index == "grappler":
        ch = _grappler(ch)
    return replace(ch, feats=(*ch.feats, index))


def _grappler(ch: Character) -> Character:
    """Grappler: +1 to Strength or Dexterity. An odd score goes up first (its modifier rises), then the higher one."""
    scores = {a: ch.ability_scores[a] for a in ("str", "dex")}
    if max(scores.values()) < GRAPPLER_SCORE:
        raise CreationError(f"Grappler needs Strength or Dexterity {GRAPPLER_SCORE} or higher.")
    open_to = [a for a, n in scores.items() if n < SCORE_CAP]
    if not open_to:
        return ch
    best = max(open_to, key=lambda a: (scores[a] % 2 and scores[a] >= GRAPPLER_SCORE, scores[a]))
    return replace(ch, ability_scores={**ch.ability_scores, best: scores[best] + 1})


def _choices(srd: Srd) -> str:
    return ", ".join(srd.feat(f)["name"] for f in FEATS)


def _skilled(srd: Srd, ch: Character, names: list[str]) -> Character:
    try:
        new = {srd.skill(n)["index"] for n in names} - ch.skill_proficiencies
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    if len(names) != SKILLED_COUNT or len(new) != SKILLED_COUNT:
        raise CreationError(f"Skilled gives {SKILLED_COUNT} new skills, ones {ch.name} isn't proficient in yet.")
    return replace(ch, skill_proficiencies=ch.skill_proficiencies | new)


def level_choice(srd: Srd, ch: Character, increase: dict[str, int] | None, feat: str | None, skills) -> Character:
    """Apply the choice of the level `ch` has just reached. Raises CreationError."""
    if ch.level != ABILITY_FEAT_LEVEL:
        if increase is not None or feat is not None or skills:
            raise CreationError(f"The choice of ability scores or a feat comes at level {ABILITY_FEAT_LEVEL}.")
        return ch
    if increase is not None and feat is not None:
        raise CreationError("Raise ability scores or take a feat, not both.")
    if increase is None and feat is None:
        raise CreationError(f"At level {ABILITY_FEAT_LEVEL} a character raises ability scores or takes a feat.")
    if feat is not None:
        return take_feat(srd, ch, feat, skills)
    if skills:
        raise CreationError("Only Skilled picks new skills.")
    return raise_abilities(ch, increase)
