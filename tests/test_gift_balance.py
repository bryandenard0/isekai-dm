"""Balance rules every unique Gift keeps to (Plan 11d, Task 6). Win rates are measured with tests/gift_sim.py."""
import random
from collections import Counter

import gift_sim
import pytest
from trickkit import on_board

from isekai_dm.combat import ActionError
from isekai_dm.gifts.library import find, unique_library
from isekai_dm.gifts.model import unique_uses
from isekai_dm.gifts.parts import RANK_ODDS, RANKS
from isekai_dm.gifts.tricks import all_tricks, trick

CEILING = {"C": 7, "B": 14, "A": 27, "S": 36}
FIGHTS = 2                                # between long rests
HEALING = {"Returning Tide", "Heart's Exchange", "Green Hour"}

# The average damage one use adds at level 1, before saves, as (the Gift's own number -> damage). A weapon hit is 1d10+3.
WEAPON = 8.5
DAMAGE = {
    "old-grudge": lambda n: n * 3.5, "knuckle-rhyme": lambda n: n * 0.5 * 2, "delayed-thunder": lambda n: n * 3.5,
    "ricochet": lambda n: WEAPON / 2, "nail-rain": lambda n: 2 * n * 3.5 * 0.75, "kindled-blade": lambda n: 2 * n * 3.5,
    "bramble-pelt": lambda n: 3 * n * 3.5, "debt-of-ash": lambda n: 10, "last-word": lambda n: WEAPON * 0.6,
    "second-glance": lambda n: WEAPON * 0.6, "lucky-thirteen": lambda n: WEAPON * 0.05 * 6,
    "answering-steel": lambda n: 2 * WEAPON, "mirror-wound": lambda n: 4.5, "blade-orchard": lambda n: 5 * n * 2.5,
    "storms-ledger": lambda n: 2 * n * 4.5 * 0.75, "giants-minute": lambda n: 5 * 0.6 * n * 2.5,
    "pyre-oath": lambda n: 3 * 0.6 * n * 4.5, "captains-breath": lambda n: WEAPON * 0.6, "hollow-point": lambda n: WEAPON / 2,
    "falling-star": lambda n: n * 3.5, "rising-shadow": lambda n: 3 * 0.6 * WEAPON / 2,
}


def test_damage_stays_under_its_ranks_ceiling():
    dealing = {g.trick for g in unique_library()
               if g.where == "fight" and any(w in g.text for w in ("d4 ", "d6 ", "d8 ")) and "damage" in g.text}
    assert dealing <= set(DAMAGE)                       # a new damage Gift has to be weighed here
    for g in unique_library():
        if g.trick not in DAMAGE:
            continue
        uses = FIGHTS if g.per in ("fight", "always") else unique_uses(g, 1)
        per_rest = DAMAGE[g.trick](g.number(1)) * uses
        assert per_rest <= CEILING[g.rank], f"{g.name}: {per_rest:.1f} a rest, over Rank {g.rank}'s {CEILING[g.rank]}"


def test_healing_stays_rare():
    """Of 20,000 sets of three, few hold a healing Gift, and all of those are S."""
    heals = {g.name for g in unique_library() if "regain" in g.text and " HP" in g.text or g.trick == "hearts-exchange"}
    assert heals == HEALING and all(find(n).rank == "S" for n in heals)
    rng, ranks = random.Random(11), {r: [g.name for g in unique_library() if g.rank == r] for r in RANKS}
    odds = [RANK_ODDS[r] for r in RANKS]
    held = sum(any(rng.choice(ranks[r]) in HEALING for r in rng.choices(RANKS, odds, k=3)) for _ in range(20_000))
    assert 0.02 <= held / 20_000 <= 0.06


ON_ALLIES = [t.key for t in all_tricks().values() if t.target == "ally" and t.key not in ("loud-heart", "hearts-exchange",
                                                                                        "kindled-blade")]


@pytest.mark.usefixtures("no_feats")
@pytest.mark.parametrize("key", ON_ALLIES)
def test_allies_are_only_moved_or_used_when_willing(srd, mira, kaito, key):
    name = next(g.name for g in unique_library() if g.trick == key)
    places = {"start": ["E5", "B6"]} if key == "red-string" else {}
    enc, me, _ = on_board(srd, mira, name, allies=[kaito], g1="F6", **places)
    enc.auto_reactions = {"Mira": [], "Kaito": ["allies-gifts"]}
    where = enc.position("Kaito")
    with pytest.raises(ActionError, match="switched Allies' Gifts off"):
        enc.use_gift(srd, "Kaito", option="K10" if trick(key).square else None)
    assert enc.position("Kaito") == where and enc.turns["Kaito"].reaction and enc._trick_left(me, find(name))
    enc.auto_reactions["Kaito"] = []
    enc.use_gift(srd, "Kaito", option="K10" if trick(key).square else None)


@pytest.mark.parametrize("rank", RANKS)
def test_every_gift_works_in_a_whole_fight(rank):
    """Played through the bot's own path: no crash, and no step that fails with "something went wrong"."""
    for g in unique_library():
        if g.where != "fight" or g.rank != rank:
            continue
        for seed in (3, 4):
            over, said = gift_sim.play(g.name, seed, foes=4)
            assert over in ("party", "enemy", "neither")
            assert not [line for line in said if "something went wrong" in line or "{" in line], g.name


def test_the_tricks_that_a_fight_can_show_are_seen():
    seen = Counter()
    for name in ("Paper Double", "Nail Rain", "Blade Orchard", "Rising Shadow", "Falling Star", "All Eyes"):
        for seed in range(4):
            seen[name] += any(f"🌀 {name}" in line for line in gift_sim.play(name, seed, foes=4)[1])
    assert len([n for n in seen if seen[n]]) == 6


def test_the_dice_in_the_text_are_the_dice_in_the_engine():
    """A Gift lowered in the data but not in its code would promise one die and roll another."""
    import inspect
    import re

    from isekai_dm.gifts.tricks import actions, answers, strikes
    seen = 0
    for g in unique_library():
        wanted = re.findall(r"\{x\}(d\d+)", g.text)
        run = trick(g.trick).run if g.where == "fight" and wanted else None
        if run is None:
            continue
        rolled = re.findall(r"\}(d\d+)", inspect.getsource(run))
        if rolled:
            seen += 1
            assert set(wanted) == set(rolled), g.name
    assert seen >= 8 and actions and answers and strikes
