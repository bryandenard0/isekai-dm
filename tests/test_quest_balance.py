"""Quest fights with plain beginner's play: the ready-made characters walk up and swing, with no spells or Gifts. Losing
one in a group can mean death, so each size and difficulty keeps a share of wins (Plan 17)."""
import itertools
import random

import pytest
from test_caster_balance import PLAIN, SRD, _fight, party_at

from isekai_dm.bot.fights import XP_PER_FIGHTER, cr_cap
from isekai_dm.rules.quests import DIFFICULTIES, SHARE, limits

LEAST = {"group": {"easy": 85, "normal": 70, "hard": 55}, "solo": {"easy": 70, "normal": 65, "hard": 55, "deadly": 55}}
FIGHTS = {1: 72, 2: 72, 3: 48, 4: 36}               # big groups take longer to play out


def lineup(budget: int, level: int, most: int, seed: int) -> list[str]:
    """Plain monsters drawn at random until the budget or the number allowed is used up."""
    rng, out = random.Random(seed), []
    while len(out) < most:
        fits = [xp for xp, names in PLAIN.items()
                if xp <= budget and all(SRD.monster(n)["challenge_rating"] <= cr_cap(level) for n in names)]
        if not fits:
            break
        xp = rng.choice(fits)
        out.append(rng.choice(PLAIN[xp]))
        budget -= xp
    return out


@pytest.mark.parametrize("level", [3, 4, 5])
@pytest.mark.parametrize("players", SHARE)
def test_quests_are_fair(players, level):
    groups = list(itertools.combinations(range(4), players))
    said, bad = [], []
    for difficulty in DIFFICULTIES if players == 1 else DIFFICULTIES[:3]:
        quest = {"kind": "solo" if players == 1 else "adventure", "difficulty": difficulty, "fights": 0}
        one, won = limits(quest, players * XP_PER_FIGHTER[level], players), 0
        for n in range(FIGHTS[players]):
            enemies = lineup(one.budget, level, one.enemies or 8, n)
            assert enemies, (level, difficulty)
            heroes = [party_at(level)[i] for i in groups[n % len(groups)]]
            won += _fight(heroes, enemies, n)
        rate, least = 100 * won / FIGHTS[players], LEAST["solo" if players == 1 else "group"][difficulty]
        said.append(f"{difficulty} {rate:.0f}")
        if rate < least:
            bad.append(difficulty)
    print(players, level, said)
    assert not bad, said
