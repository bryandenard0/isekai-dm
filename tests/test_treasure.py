"""Plan 13, Task 6: how much treasure a fight gives, and who takes it."""
import random
from collections import Counter
from dataclasses import replace

import pytest

from isekai_dm.bot.pregens import build_pregen
from isekai_dm.rules import gear
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.items import CATALOGUE, GP, Item, item_name, rarity, usable_by
from isekai_dm.rules.treasure import Treasure, roll_treasure, share
from isekai_dm.srd import load_srd

SRD = load_srd()
GOBLIN = {"xp": 50, "challenge_rating": 0.25}
ROLLS = 20_000


def heroes(*names):
    return [build_pregen(SRD, n) for n in names]


def test_coins_follow_the_xp():
    party, rng = heroes("kaito", "mira"), random.Random(1)
    got = [roll_treasure(SRD, [GOBLIN] * 3, party, rng).copper for _ in range(ROLLS // 4)]
    assert min(got) == 150 * 2 * 100 // 25 and max(got) == 150 * 8 * 100 // 25          # XP × 2d4 ÷ 25, in gold
    assert sum(got) / len(got) == pytest.approx(30 * GP, rel=0.02)                      # 15 gp each at level 1
    assert roll_treasure(SRD, [{"xp": 0, "challenge_rating": 0}], party, rng).copper == GP


@pytest.mark.parametrize("cr, shares", [
    (0.25, {None: 60, "Common": 35, "Uncommon": 5}),
    (0.5, {None: 45, "Common": 35, "Uncommon": 18, "Rare": 2}),
    (1, {None: 45, "Common": 35, "Uncommon": 18, "Rare": 2}),
    (2, {None: 30, "Common": 30, "Uncommon": 32, "Rare": 8})])
def test_the_item_table(cr, shares):
    party, rng = heroes("goro"), random.Random(7)
    found = Counter()
    for _ in range(ROLLS):
        items = roll_treasure(SRD, [{"xp": 10, "challenge_rating": 0}, {"xp": 10, "challenge_rating": cr}], party,
                              rng).items
        assert len(items) <= 1
        found[rarity(items[0]) if items else None] += 1
    assert set(found) == set(shares)
    for what, percent in shares.items():
        assert found[what] * 100 / ROLLS == pytest.approx(percent, abs=1.5), what


def test_a_roll_for_every_two_fighters():
    rng, most = random.Random(3), Counter()
    for n, names in ((1, ("goro",)), (2, ("goro", "mira")), (3, ("goro", "mira", "kaito"))):
        for _ in range(400):
            most[n] = max(most[n], len(roll_treasure(SRD, [{"xp": 10, "challenge_rating": 2}], heroes(*names),
                                                     rng).items))
    assert most == {1: 1, 2: 1, 3: 2}


def test_common_only():
    rng = random.Random(2)
    kinds = Counter(rarity(i) for _ in range(1000) for i in roll_treasure(
        SRD, [{"xp": 10, "challenge_rating": 2}], heroes("goro"), rng, common_only=True).items)
    assert set(kinds) == {"Common"} and 640 < kinds["Common"] < 760


@pytest.mark.parametrize("party", [
    [replace(build_pregen(SRD, "mei"), class_index="monk", armor=None)], heroes("rin"), heroes("goro", "sora", "kaito", "rin", "mira")], ids=["monk", "wizard", "mixed"])
def test_someone_can_always_use_it(party):
    rng, seen = random.Random(4), set()
    for _ in range(2000):
        for item in roll_treasure(SRD, [{"xp": 10, "challenge_rating": 2}], party, rng).items:
            assert any(usable_by(SRD, ch, item) for ch in party), item
            assert item_name(SRD, item)
            seen.add(item.key)
            if item.base:                         # the type of something a fighter already uses
                assert item.base in {i.base or i.key for ch in party for i in gear.items_of(SRD, ch)}
    assert "potion-of-healing" in seen and "diamond" not in seen
    if len(party) > 1:                            # everything in the catalogue can be found by someone
        assert seen >= {k for k, m in CATALOGUE.items() if m.rarity}


def test_the_d20s():
    kaito, sora, mira = heroes("kaito", "sora", "mira")
    scroll = Item("", "spell-scroll", spell="cure-wounds")
    got, lines = share(SRD, Treasure(0, (scroll,)), [kaito, sora], FixedRng([]))
    assert "Sora" in lines[0] and "only one who can use it" in lines[0] and "Kaito" not in lines[0]
    assert gear.items_of(SRD, got["Sora"])[-1].key == "spell-scroll"
    potion = Item("", "potion-of-healing")
    got, lines = share(SRD, Treasure(0, (potion,)), [kaito, sora, mira], FixedRng([14, 3, 14, 5, 9]))
    assert lines == ["🎲 Potion of Healing: Kaito 14, Sora 3, Mira 14; tied, again: Kaito 5, Mira 9. **Mira takes it.**"]
    assert gear.items_of(SRD, got["Mira"])[-1].key == "potion-of-healing"


def test_coins_are_split_evenly():
    party = heroes("kaito", "sora", "mira")
    got, lines = share(SRD, Treasure(1000, ()), party, FixedRng([]))
    assert [got[n].copper for n in ("Kaito", "Sora", "Mira")] == [334, 333, 333]
    assert "10 gp" in lines[0]
    got, lines = share(SRD, Treasure(0, ()), party, FixedRng([]))
    assert lines == []


def test_something_no_one_can_use_still_goes_to_someone():
    mail = Item("", "chain-mail")
    wizards = [replace(ch, name=n) for ch, n in zip(heroes("rin", "rin"), ("Ada", "Bo"), strict=True)]
    got, lines = share(SRD, Treasure(0, (mail,)), wizards, FixedRng([4, 12]))
    assert "Bo takes it" in lines[0] and gear.items_of(SRD, got["Bo"])[-1].key == "chain-mail"
