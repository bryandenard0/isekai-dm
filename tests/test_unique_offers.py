"""New characters are offered the 120 unique Gifts; the old library stays readable for its holders (Plan 11d, Task 7)."""
import random

import pytest

from isekai_dm.bot.admin import gift_switch, switched_off_text
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.void_text import gift_offer_text
from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import by_rank, find, gift, load_library, unique_library
from isekai_dm.gifts.model import UniqueGift
from isekai_dm.gifts.pool import GiftPool
from isekai_dm.present.gift_explain import offer_lines

OLD = load_library().gifts


def test_offers_come_only_from_the_120():
    ids = {g.id for g in unique_library()}
    assert {g.id for r in "CBAS" for g in by_rank(r)} == ids and len(ids) == 120
    rng = random.Random(1)
    for _ in range(300):
        pool = GiftPool()
        assert {g.id for g in pool.roll_offers("p", rng)} <= ids


def test_a_set_of_three_always_holds_one_for_fights():
    rng, all_fight, with_story = random.Random(2), 0, 0
    for _ in range(3000):
        where = [g.where for g in GiftPool().roll_offers("p", rng)]
        assert "fight" in where
        with_story += "story" in where
        all_fight += where.count("fight") == 3
    assert with_story and all_fight                      # both kinds still turn up


def test_only_story_gifts_left_still_gives_three():
    pool = GiftPool()
    pool.disabled = {g.id for g in unique_library() if g.where == "fight"}
    assert {g.where for g in pool.roll_offers("p", random.Random(3))} == {"story"}


def test_a_creation_holding_old_offers_can_still_pick_one():
    pool = GiftPool.from_dict({"offers": {"u1": [g.id for g in OLD[:3]]}})
    assert pool.pick("u1", "Hana", OLD[1].id) == OLD[1]
    assert OLD[1].name in gift_offer_text(OLD[1].id)


def test_a_sibling_can_still_inherit_an_old_gift():
    pool = GiftPool.from_dict({"holders": {OLD[0].id: ["Hana"]}})
    claim = pool.claim_sibling("u2", "Yuki", "Hana")
    assert pool.approve(claim.id) == OLD[0] and pool.holders_of(OLD[0].id) == ("Hana", "Yuki")


def test_a_dead_holders_old_gift_is_never_offered_again():
    pool = GiftPool.from_dict({"holders": {OLD[0].id: ["Hana"]}})
    assert pool.died("Hana") == OLD[0].id
    rng = random.Random(4)
    for _ in range(500):
        assert OLD[0].id not in {g.id for g in pool.roll_offers("p", rng)}
        pool.release("p")


def test_a_dead_holders_unique_gift_comes_back():
    pool = GiftPool()
    [first, *_] = pool.roll_offers("p", random.Random(5))
    pool.pick("p", "Hana", first.id)
    assert not pool.is_free(first.id)
    pool.died("Hana")
    assert pool.is_free(first.id)


@pytest.mark.parametrize(("name", "says"), [("Paper Double", "⚔️ In a fight"), ("Night's Ledger", "📖 In the story")])
def test_the_card_says_where_it_works(name, says):
    text = gift_offer_text(find(name).id)
    assert says in text and "Drawback:" in text and find(name).flavor not in ("", None)
    assert any(says in line for line in offer_lines(find(name)))


def test_an_old_card_is_unchanged():
    assert "In a fight" not in gift_offer_text(OLD[0].id) and "In a fight" not in "\n".join(offer_lines(OLD[0]))


def test_the_admin_switch_finds_both_kinds():
    store = SqliteStore()
    old = next(g for g in OLD if g.name.lower() not in {u.name.lower() for u in unique_library()})
    assert "switched off" in gift_switch(store, "g", old.name, False)
    assert "switched off" in gift_switch(store, "g", "Paper Double", False)
    assert old.name in switched_off_text(store, "g") and "Paper Double" in switched_off_text(store, "g")
    assert "back in the pool" in gift_switch(store, "g", "Paper Double", True)


def test_a_ready_made_character_gets_a_unique_gift():
    from isekai_dm.bot.pregens import take_pregen
    from isekai_dm.srd import load_srd
    for seed in range(20):
        ch, offers = take_pregen(load_srd(), SqliteStore(), "g", "u1", "mira", random.Random(seed))
        best = max("CBAS".index(g.rank) for g in offers)
        got = gift(ch.gift_id)
        assert isinstance(got, UniqueGift) and "CBAS".index(got.rank) == best
        same = [g for g in offers if "CBAS".index(g.rank) == best]
        assert got.where == "fight" or all(g.where == "story" for g in same)     # a tie goes to the fight Gift


def test_a_full_world_says_so():
    pool = GiftPool()
    pool.disabled = {g.id for g in unique_library()}
    with pytest.raises(GiftError, match="Every Gift"):
        pool.roll_offers("p", random.Random(6))

