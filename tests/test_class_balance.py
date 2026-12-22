"""How the two homebrew classes measure up against the SRD's front-line fighters, at levels 1, 3 and 5 (Plan 11b).

Each class plays the same seeded fights alone against foes that never fall, using its suggested kit and picks and the
simple turn a player would take. Two numbers count: damage per round, and rounds until it drops."""
import random
from functools import cache

import pytest
from test_bot_levelups import SRD, kit

from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.combat import ActionError
from isekai_dm.combat.class_features import attacks_per_action
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.reactions import attack_with_reactions
from isekai_dm.rules.features import uses_left

FOES = {1: ("goblin-warrior", 2), 3: ("bugbear-warrior", 2), 5: ("ogre", 2)}
FRONT_LINE = ("Fighter", "Barbarian", "Monk")
NEW = ("Pugilist", "Iaijutsu Practitioner")
FIGHTS, LONGEST = 150, 40
NEAR = {"within_5ft": True, "ranged": False}


def _tries(what) -> bool:
    try:
        what()
    except ActionError:
        return False
    return True


def _turn(enc, me, cls, foe):
    level = me.character.level
    weapon = {"Monk": "Unarmed Strike", "Pugilist": "Unarmed Strike"}.get(cls, (*me.character.weapons, "")[0])
    extra: dict = {}
    if cls == "Barbarian":
        _tries(lambda: enc.extend_rage(SRD) if me.id in enc.rage_added else enc.rage(SRD))
        extra = {"reckless": level >= 2}
    if cls == "Fighter" and me.bloodied:
        _tries(lambda: enc.second_wind(SRD))
    if cls == "Pugilist" and level >= 4 and enc.round == 1:
        _tries(lambda: enc.dig_deep(SRD))

    def attacks():
        for i in range(attacks_per_action(SRD, me, weapon)):
            more = dict(extra) if not enc.turns[me.id].attacks_made else {}
            if cls == "Pugilist" and level >= 5 and i == 0 and uses_left(SRD, me.character)["moxie"]:
                more["haymaker"] = True
            enc.attack(SRD, foe.id, weapon, **NEAR, **more)
    attacks()
    if cls == "Fighter" and level >= 2 and enc.round == 1:
        enc.action_surge(SRD)
        attacks()
    if cls == "Monk":
        _tries(lambda: enc.flurry_of_blows(SRD, [foe.id])) or _tries(lambda: enc.bonus_unarmed_strike(SRD, foe.id))
    if cls == "Pugilist":
        _tries(lambda: enc.one_two_punch(SRD, [foe.id])) or _tries(lambda: enc.bonus_punch(SRD, foe.id))
    if cls == "Iaijutsu Practitioner":
        _tries(lambda: enc.sheathe(SRD))


def _fight(ch, cls, seed):
    """(damage dealt, rounds until down)."""
    rng = random.Random(seed)
    me = from_character(SRD, ch)
    me.protected = True                             # down is down: no death saves
    index, count = FOES[ch.level]
    foes = [from_monster(SRD, index, combatant_id=f"foe-{i}") for i in range(count)]
    for f in foes:
        f.hp = f.max_hp = 100_000
    enc = Encounter([me, *foes], rng)
    enc.auto_reactions = {me.id: []}
    blows = {f.id: next(a["name"] for a in SRD.monster(index)["actions"]
                        if "attack_bonus" in a and "Melee" in a["desc"]) for f in foes}
    enc.start_turn()
    while me.conscious and enc.round <= LONGEST:
        if enc.actor is me:
            _turn(enc, me, cls, foes[0])
        else:
            attack_with_reactions(enc, SRD, me.id, blows[enc.current], **NEAR)
        if me.conscious:
            enc.end_turn()
            enc.start_turn()
    return sum(f.max_hp - f.hp for f in foes), enc.round


@cache
def measured(cls: str, level: int) -> tuple[float, float]:
    ch = kit(cls, "Soldier")
    while ch.level < level:
        ch, _ = apply_level_up(SRD, ch)
    results = [_fight(ch, cls, seed) for seed in range(FIGHTS)]
    rounds = sum(r for _, r in results)
    return sum(d for d, _ in results) / rounds, rounds / FIGHTS


# Known to be outside the range, and reported rather than tuned: with one attack a turn and no Weapon Refinement (it
# comes with treasure), the Practitioner's level 5 damage is a little under 70% of the Fighter's. The mark is strict,
# so the test says so when a change brings it into range.
LOW = pytest.mark.xfail(strict=True, reason="Iaijutsu Practitioner 5 deals a little less than the range allows")
MEASURES = ("damage a round", "rounds standing")


@pytest.mark.parametrize(("cls", "level", "what"), [
    pytest.param(c, n, w, marks=LOW if (c, n, w) == (NEW[1], 5, MEASURES[0]) else ())
    for c in NEW for n in FOES for w in MEASURES])
def test_the_new_classes_are_in_the_front_lines_range(cls, level, what):
    at = MEASURES.index(what)
    mine, theirs = measured(cls, level)[at], [measured(c, level)[at] for c in FRONT_LINE]
    low, high = 0.7 * min(theirs), 1.3 * max(theirs)
    assert low <= mine <= high, f"{cls} {level}: {what} {mine:.1f}, outside {low:.1f} to {high:.1f}"
