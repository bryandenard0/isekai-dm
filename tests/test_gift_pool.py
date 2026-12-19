import json
import random
from collections import Counter

import pytest

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import by_rank
from isekai_dm.gifts.pool import GiftPool


def test_offer_ranks_follow_odds():
    pool, rng = GiftPool(), random.Random(1)
    ranks = Counter()
    for _ in range(3334):
        ranks.update(g.rank for g in pool.roll_offers("p1", rng))
        pool.release("p1")
    total = sum(ranks.values())
    for rank, odds in {"C": 50, "B": 30, "A": 15, "S": 5}.items():
        assert abs(100 * ranks[rank] / total - odds) < 2, (rank, ranks)


def test_three_different_free_gifts():
    pool, rng = GiftPool(), random.Random(2)
    first = pool.roll_offers("p1", rng)
    assert len({g.id for g in first}) == 3
    held = pool.pick("p1", "Kaito", first[0].id)
    pool.disable(by_rank("C")[5].id)
    for i in range(200):
        offers = pool.roll_offers(f"p{i + 2}", rng)
        ids = {g.id for g in offers}
        assert held.id not in ids and by_rank("C")[5].id not in ids
    reserved = [gid for p, ids in pool.offers.items() for gid in ids]
    assert len(reserved) == len(set(reserved))  # no Gift offered to two players at once


def test_pick_takes_and_returns():
    pool, rng = GiftPool(), random.Random(3)
    offers = pool.roll_offers("p1", rng)
    with pytest.raises(GiftError, match="wasn't offered"):
        pool.pick("p1", "Kaito", by_rank("S")[0].id if by_rank("S")[0] not in offers else by_rank("S")[1].id)
    got = pool.pick("p1", "Kaito", offers[1].id)
    assert got == offers[1]
    assert pool.gift_of("Kaito") == offers[1].id
    assert pool.holders_of(offers[1].id) == ("Kaito",)
    assert not pool.is_free(offers[1].id)
    assert pool.is_free(offers[0].id) and pool.is_free(offers[2].id)
    assert "p1" not in pool.offers


def test_open_offers_block_reroll():
    pool, rng = GiftPool(), random.Random(4)
    pool.roll_offers("p1", rng)
    with pytest.raises(GiftError, match="already has three offers"):
        pool.roll_offers("p1", rng)


def test_release():
    pool, rng = GiftPool(), random.Random(5)
    offers = pool.roll_offers("p1", rng)
    pool.release("p1")
    assert all(pool.is_free(g.id) for g in offers)
    pool.roll_offers("p1", rng)


def test_rank_exhausted_falls_back():
    pool = GiftPool()
    for i, g in enumerate(by_rank("S")):
        pool.holders[g.id] = [f"holder-{i}"]

    class AlwaysS(random.Random):
        def randint(self, a, b):
            return 100 if (a, b) == (1, 100) else super().randint(a, b)

    offers = pool.roll_offers("p1", AlwaysS(6))
    assert [g.rank for g in offers] == ["A", "A", "A"]


def test_death_returns_gift():
    pool, rng = GiftPool(), random.Random(7)
    g = pool.roll_offers("p1", rng)[0]
    pool.pick("p1", "Kaito", g.id)
    assert pool.died("Kaito") == g.id
    assert pool.is_free(g.id) and pool.gift_of("Kaito") is None
    assert pool.died("Nobody") is None


def test_disabled_never_offered():
    pool, rng = GiftPool(), random.Random(8)
    for g in by_rank("S")[:49]:
        pool.disable(g.id)
    last = by_rank("S")[49]
    assert not pool.is_free(by_rank("S")[0].id)
    seen = set()
    for _ in range(300):
        seen |= {g.id for g in pool.roll_offers("p1", rng) if g.rank == "S"}
        pool.release("p1")
    assert seen == {last.id}
    pool.enable(by_rank("S")[0].id)
    assert pool.is_free(by_rank("S")[0].id)


def test_pool_round_trips():
    pool, rng = GiftPool(), random.Random(9)
    g = pool.roll_offers("p1", rng)[0]
    pool.pick("p1", "Kaito", g.id)
    pool.roll_offers("p2", rng)
    pool.disable(by_rank("B")[0].id)
    back = GiftPool.from_dict(json.loads(json.dumps(pool.to_dict())))
    assert back.to_dict() == pool.to_dict()
    assert back.gift_of("Kaito") == g.id


def test_disabled_while_offered_cant_be_picked():
    pool, rng = GiftPool(), random.Random(10)
    offers = pool.roll_offers("p1", rng)
    pool.disable(offers[0].id)
    with pytest.raises(GiftError, match="switched off"):
        pool.pick("p1", "Kaito", offers[0].id)
    assert pool.pick("p1", "Kaito", offers[1].id) == offers[1]
