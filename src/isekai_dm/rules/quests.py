"""The numbers of a quest (Plan 17): how dangerous its fights may be, and what it pays. House rules, tuned by
tests/test_quest_balance.py with plain beginner's play."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng, parse, roll
from isekai_dm.rules.items import GP
from isekai_dm.rules.treasure import COIN_DICE, COIN_DIVISOR, Treasure, random_item
from isekai_dm.srd import Srd

DIFFICULTIES = ("easy", "normal", "hard", "deadly")
# The part of a campaign fight's XP budget one quest fight may use, by how many are playing: easy, normal, hard
SHARE = {1: (0.25, 0.35, 0.50), 2: (0.15, 0.40, 0.50), 3: (0.35, 0.50, 0.60), 4: (0.40, 0.50, 0.60)}
MOST_FIGHTS = {"easy": 1, "normal": 2, "hard": 3, "deadly": 2}
SOLO_FIGHTS = 2                                    # the most in a solo quest
SOLO_ENEMIES = 1                                   # against someone alone, a second enemy decides the fight
RAID_SHARE, RAID_FIGHTS = 0.35, 2                  # a raid's guards: their part of the budget, and the fights with them
RAID_COINS, RAID_PER_ITEM = 2.0, 3                 # what a raid pays: one Rare item, and one Uncommon for every three
PAIR_XP = 50                                       # the most two enemies may be worth against one newcomer
COINS = {"easy": 0.25, "normal": 0.5, "hard": 0.75, "deadly": 1.5}      # in average campaign fights


@dataclass(frozen=True)
class Limits:
    budget: int                                    # the most XP one fight's enemies may be worth
    fights: int                                    # how many are left
    enemies: int | None                            # the most enemies at once, if there's a limit


def can_die(quest: dict) -> bool:
    """Only a solo quest is safe, and a Deadly one isn't."""
    return quest["kind"] != "solo" or quest["difficulty"] == "deadly"


def protects(quest: dict) -> bool:
    """Whoever falls here is out cold, not dying. In a raid that holds until the whole raid falls."""
    return quest["kind"] == "raid" or not can_die(quest)


def limits(quest: dict, full: int, players: int) -> Limits:
    """What this quest's next fight may be. `full` is a campaign fight's budget for those still playing. A raid's boss
    fight has numbers of its own (rules/raids.py)."""
    if quest["kind"] == "raid":
        left = 0 if quest.get("boss_fight") else max(0, RAID_FIGHTS - quest["fights"])
        return Limits(round(full * RAID_SHARE), left, players)
    step = min(DIFFICULTIES.index(quest["difficulty"]), 2)
    most = MOST_FIGHTS[quest["difficulty"]]
    if quest["kind"] == "solo":
        most = min(most, SOLO_FIGHTS)
    return Limits(round(full * SHARE[min(max(players, 1), 4)][step]), max(0, most - quest["fights"]),
                  SOLO_ENEMIES if players <= 1 else None)


def quest_reward(srd: Srd, quest: dict, full: int, fighters: Sequence[Character], rng: Rng) -> Treasure:
    """What the quest itself pays, on top of what its fights left. One item for the whole group; a raid's has more."""
    kind, difficulty = quest["kind"], quest["difficulty"]
    dice = roll(parse(COIN_DICE), rng).total
    copper = max(GP, int(full * dice * GP * (RAID_COINS if kind == "raid" else COINS[difficulty])) // COIN_DIVISOR)
    if kind == "raid":
        kinds = ["Rare", *["Uncommon"] * (len(fighters) // RAID_PER_ITEM)]
        return Treasure(copper, tuple(random_item(srd, k, fighters, rng) for k in kinds))
    if difficulty == "easy" and rng.randint(1, 2) == 1:
        return Treasure(copper)
    # alone, nobody shares it: only a Deadly quest is worth an Uncommon item
    fine = difficulty == "deadly" or (difficulty == "hard" and kind == "adventure")
    return Treasure(copper, (random_item(srd, "Uncommon" if fine else "Common", fighters, rng),))
