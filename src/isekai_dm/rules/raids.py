"""The numbers of a raid's boss (Plan 18). Bosses are ordinary SRD monsters; how often they act and how many Hit Points
they have are house rules that follow the raid's size, tuned by tests/test_raid_balance.py."""
from __future__ import annotations

import re

from isekai_dm.srd import Srd

LEVELS = (3, 5)                                    # a boss is drawn for these, and those between
BOSSES = {"giant": ("Ogre", "Ettin", "Hill Giant"), "beast": ("Saber-Toothed Tiger", "Manticore", "Bulette"),
          "undead": ("Ghast", "Wight", "Wraith"), "deep": ("Merrow", "Chuul", "Aboleth"),
          "outlaw": ("Bandit Captain", "Warrior Veteran", "Gladiator")}
FOLLOWERS = {"giant": "Goblin Warrior", "beast": "Wolf", "undead": "Skeleton", "deep": "Sahuagin Warrior",
             "outlaw": "Bandit"}
FOLLOWERS_SHARE = 0.10                             # of a campaign fight's XP budget for this raid


def boss_for(kind: str, levels: list[int]) -> str:
    """The monster behind the boss: by the raiders' average level, rounded down."""
    low, high = LEVELS
    return BOSSES[kind][min(high, max(low, sum(levels) // len(levels))) - low]


def boss_numbers(raiders: int) -> tuple[int, float]:
    """(boss actions a round, how many times the stat block's Hit Points)."""
    return (1 if raiders <= 4 else 2 if raiders <= 6 else 3), max(0.6, raiders / 5)


def boss_speed(srd: Srd, name: str) -> int:
    """Its best of walking, flying and swimming: a Wraith hardly walks, and a Merrow is fought where it swims."""
    speeds = srd.monster(name)["speed"]
    return max(int(m.group()) for k in ("walk", "fly", "swim") if (m := re.search(r"\d+", str(speeds.get(k, "0")))))


def followers(srd: Srd, kind: str, budget: int, raiders: int) -> int:
    """How many stand with the boss."""
    return min(raiders // 2 + 1, max(1, int(budget * FOLLOWERS_SHARE) // srd.monster(FOLLOWERS[kind])["xp"]))
