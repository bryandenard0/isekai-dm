"""A quest's budget, its fights and its reward (Plan 17)."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot import fights
from isekai_dm.bot.fights import FightError, start_fight
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.quests import add_quest
from isekai_dm.bot.store import SqliteStore
from isekai_dm.rules.items import rarity, usable_by
from isekai_dm.rules.quests import SHARE, limits, quest_reward

G = "g"
TEXT = {"title": "The Bell", "giver": "Wen", "place": "Saltmere", "hook": "It rings.", "goal": "Stop it.",
        "secret": "A twin."}


def leveled(srd, ch, level):
    from isekai_dm.bot.levelups import suggested_choices
    from isekai_dm.rules.levelup import level_up
    while ch.level < level:
        ch = level_up(srd, ch, **suggested_choices(srd, ch).kwargs)
    return ch


def layout(monster="goblin-warrior", count=1):
    return {"reason": "A test.", "enemies": [{"monster": monster, "count": count,
                                              "squares": [f"{c}1" for c in "ABCDEF"[:count]]}],
            "size": [10, 10], "party_start": ["A9", "B9", "C9", "D9"], "light": "bright", "surprise": "none"}


@pytest.fixture
def group(srd, kaito, mira, rin, sora):
    """A function that makes a quest with this many level 3 graduates on it."""
    def make(n=1, kind=None, difficulty="normal", level=3):
        store = SqliteStore()
        for p, ch in zip("1234"[:n], (kaito, mira, rin, sora), strict=False):
            store.save_character(G, p, leveled(srd, ch, level))
            change_profile(store, G, ch.name, lambda pr: pr.update(graduated=True))
        q = add_quest(store, G, {**TEXT, "kind": kind or ("solo" if n == 1 else "adventure"), "difficulty": difficulty},
                      "board", 1.0)
        store.save_quest(G, {**q, "status": "on"})
        store.save_party(G, {"name": "❖1", "quest": "1", "title": "The Bell", "leader": "1", "members": list("1234"[:n]),
                             "invites": [], "thread": "t"})
        return store
    return make


def begin(srd, store, spec, n, seed=1):
    return start_fight(srd, store, G, "❖1", spec, random.Random(seed), 1.0, players=set("1234"[:n]))


def test_the_budget():
    for players, shares in SHARE.items():
        for difficulty, part in zip(("easy", "normal", "hard"), shares, strict=True):
            q = {"kind": "adventure", "difficulty": difficulty, "fights": 0}
            assert limits(q, 1000, players).budget == round(1000 * part)
        assert list(shares) == sorted(shares)
    deadly, hard = ({"kind": "solo", "difficulty": d, "fights": 0} for d in ("deadly", "hard"))
    assert limits(deadly, 1000, 1) == limits(hard, 1000, 1)
    assert limits({"kind": "adventure", "difficulty": "hard", "fights": 1}, 900, 3).fights == 2


def test_refused(srd, group):
    with pytest.raises(FightError, match="one enemy"):
        begin(srd, group(), layout(count=2), 1)
    with pytest.raises(FightError, match="can face"):
        begin(srd, group(2, difficulty="easy"), layout("scout", count=2), 2)
    store = group(2, difficulty="easy")
    begin(srd, store, layout(), 2)
    assert store.load_quest(G, "1")["fights"] == 1
    store.delete_fight(G, "❖1")
    with pytest.raises(FightError, match="no more fights"):
        begin(srd, store, layout(), 2)


def test_a_refused_layout_counts_for_nothing(srd, group):
    store = group(2)
    with pytest.raises(FightError):
        begin(srd, store, {**layout(), "party_start": ["Z99"]}, 2)
    assert store.load_quest(G, "1")["fights"] == 0


def test_solo_falls(srd, group):
    def protected(store, n=1):
        fight = begin(srd, store, layout(), n)
        return {fight.enc.combatants[name].protected for name in fight.fighters.values()}
    assert protected(group(difficulty="hard")) == {True}
    assert protected(group(difficulty="deadly")) == {False}
    assert protected(group(2), 2) == {False}


def test_one_left_of_an_adventure_can_die_and_faces_one(srd, group):
    store = group(1, kind="adventure")
    with pytest.raises(FightError, match="one enemy"):
        begin(srd, store, layout(count=2), 1)
    fight = begin(srd, store, layout(), 1)
    assert not fight.enc.combatants["Kaito"].protected


def test_the_campaign_is_unchanged(srd, group):
    store = group(2)
    store.save_party(G, {"name": "Lanterns", "leader": "1", "members": ["1", "2"], "invites": [], "thread": "p"})
    with pytest.raises(FightError, match="this party can face 450 at most"):
        start_fight(srd, store, G, "Lanterns", layout("scout", 5), random.Random(1), 1.0, players={"1", "2"})
    fight = start_fight(srd, store, G, "Lanterns", layout("scout", 4), random.Random(1), 1.0, players={"1", "2"})
    assert not fight.enc.combatants["Kaito"].protected and store.load_quest(G, "1")["fights"] == 0


def test_the_reward(srd, kaito, mira):
    def pays(kind, difficulty, seeds=60):
        q = {"kind": kind, "difficulty": difficulty, "fights": 0}
        return [quest_reward(srd, q, 450, [kaito, mira], random.Random(s)) for s in range(seeds)]

    def kinds(found):
        return {rarity(i) for t in found for i in t.items}

    def coins(found):
        return sum(t.copper for t in found)
    easy, normal, hard = (pays("adventure", d) for d in ("easy", "normal", "hard"))
    assert 15 < sum(bool(t.items) for t in easy) < 45 and all(t.items for t in normal + hard)
    assert (kinds(easy), kinds(normal), kinds(hard)) == ({"Common"}, {"Common"}, {"Uncommon"})
    assert coins(easy) < coins(normal) < coins(hard)
    assert all(usable_by(srd, kaito, i) or usable_by(srd, mira, i) for t in hard for i in t.items)
    assert kinds(pays("solo", "hard")) == {"Common"} and kinds(pays("solo", "deadly")) == {"Uncommon"}


def test_deadly_pays_best(srd, kaito):
    def coins(kind, difficulty, players):
        q = {"kind": kind, "difficulty": difficulty, "fights": 0}
        return sum(quest_reward(srd, q, 225 * players, [kaito], random.Random(s)).copper for s in range(50)) / players
    assert coins("solo", "deadly", 1) > 1.5 * coins("solo", "hard", 1)
    assert coins("solo", "deadly", 1) > 1.5 * coins("adventure", "hard", 2)


def test_treasure_stays_in_bounds(srd, kaito):
    """A quest, its fights included, gives each player no more coins than three campaign fights at the full budget."""
    from isekai_dm.rules.treasure import COIN_DIVISOR
    for level in (3, 4, 5):
        full = fights.XP_PER_FIGHTER[level]
        campaign = full * 5 / COIN_DIVISOR
        for players, shares in SHARE.items():
            for d, part in zip(("easy", "normal", "hard"), shares, strict=True):
                q = {"kind": "solo" if players == 1 else "adventure", "difficulty": d, "fights": 0}
                one = limits(q, full, players)
                quest = sum(quest_reward(srd, q, full, [kaito], random.Random(s)).copper for s in range(200)) / 200 / 100
                assert quest + one.fights * part * campaign <= 3 * campaign, (level, players, d)


@pytest.mark.parametrize(("raiders", "fine"), [(2, 0), (5, 1), (6, 2), (8, 2)])
def test_a_raids_reward(srd, kaito, mira, raiders, fine):
    raid = {"kind": "raid", "difficulty": "hard", "fights": 2}
    hard = {"kind": "adventure", "difficulty": "hard", "fights": 2}
    group = [replace(ch, name=f"{ch.name} {i}") for i in range(4) for ch in (kaito, mira)][:raiders]
    found = [quest_reward(srd, raid, 225 * raiders, group, random.Random(s)) for s in range(30)]
    for t in found:
        assert sorted(rarity(i) for i in t.items) == ["Rare"] + ["Uncommon"] * fine
        assert all(any(usable_by(srd, ch, i) for ch in group) for i in t.items)
    less = [quest_reward(srd, hard, 225 * raiders, group, random.Random(s)) for s in range(30)]
    assert 2.4 < sum(t.copper for t in found) / sum(t.copper for t in less) < 2.9
