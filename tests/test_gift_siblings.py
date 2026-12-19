import json
import random

import pytest

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import by_rank, find
from isekai_dm.gifts.pool import GiftPool


def _pool_with(holder="Kaito", name="Second Heartbeat"):
    pool = GiftPool()
    pool.holders[find(name).id] = [holder]
    return pool, find(name)


def test_claim_pending_then_approved():
    pool, g = _pool_with()
    claim = pool.claim_sibling("p2", "Aiko", "Kaito")
    assert claim.status == "pending"
    assert pool.claim_status("p2") == "The goddess considers the claim."
    assert pool.gift_of("Aiko") is None
    got = pool.approve(claim.id)
    assert got == g
    assert pool.holders_of(g.id) == ("Kaito", "Aiko")
    assert pool.family_quest(g.id) == ("Kaito", "Aiko")
    assert pool.claim_status("p2") is None


def test_family_quest_only_for_a_and_s():
    pool, g = _pool_with(name="Ember Veins")
    pool.approve(pool.claim_sibling("p2", "Aiko", "Kaito").id)
    assert pool.family_quest(g.id) is None


def test_claim_denied_and_withdrawn():
    pool, _ = _pool_with()
    claim = pool.claim_sibling("p2", "Aiko", "Kaito")
    with pytest.raises(GiftError, match="claim"):
        pool.roll_offers("p2", random.Random(1))
    pool.deny(claim.id)
    assert pool.gift_of("Aiko") is None
    pool.roll_offers("p2", random.Random(1))
    pool.release("p2")
    pool.claim_sibling("p3", "Ren", "Kaito")
    pool.withdraw("p3")
    pool.roll_offers("p3", random.Random(2))
    with pytest.raises(GiftError, match="no open claim"):
        pool.approve(claim.id)


def test_bloodline_cap():
    pool, g = _pool_with()
    for player, name in (("p2", "Aiko"), ("p3", "Ren")):
        pool.approve(pool.claim_sibling(player, name, "Kaito").id)
    with pytest.raises(GiftError, match="3 living members"):
        pool.claim_sibling("p4", "Yui", "Kaito")
    pool.died("Ren")
    late = pool.claim_sibling("p4", "Yui", "Aiko")
    other = pool.claim_sibling("p5", "Sora", "Kaito")
    pool.approve(late.id)
    with pytest.raises(GiftError, match="3 living members"):
        pool.approve(other.id)
    assert pool.holders_of(g.id) == ("Kaito", "Aiko", "Yui")


def test_claim_needs_living_holder():
    pool, _ = _pool_with()
    with pytest.raises(GiftError, match="holds no Gift"):
        pool.claim_sibling("p2", "Aiko", "Nobody")
    claim = pool.claim_sibling("p2", "Aiko", "Kaito")
    pool.died("Kaito")
    with pytest.raises(GiftError, match="holds no Gift"):
        pool.approve(claim.id)


def test_gift_returns_after_last_member_dies():
    pool, g = _pool_with()
    pool.approve(pool.claim_sibling("p2", "Aiko", "Kaito").id)
    assert pool.died("Kaito") is None and not pool.is_free(g.id)
    assert pool.died("Aiko") == g.id and pool.is_free(g.id)


def test_claim_blocks_offers():
    pool, _ = _pool_with()
    pool.roll_offers("p2", random.Random(3))
    with pytest.raises(GiftError, match="three offers"):
        pool.claim_sibling("p2", "Aiko", "Kaito")
    pool.claim_sibling("p3", "Ren", "Kaito")
    with pytest.raises(GiftError, match="claim"):
        pool.claim_sibling("p3", "Ren", "Kaito")


def test_claims_round_trip():
    pool, _ = _pool_with()
    pool.claim_sibling("p2", "Aiko", "Kaito")
    pool.disable(by_rank("C")[0].id)
    back = GiftPool.from_dict(json.loads(json.dumps(pool.to_dict())))
    assert back.to_dict() == pool.to_dict()
    assert back.claim_status("p2") == "The goddess considers the claim."


def test_a_switched_off_gift_is_not_inherited():
    pool, g = _pool_with()
    claim = pool.claim_sibling("p2", "Aiko", "Kaito")
    pool.disable(g.id)
    with pytest.raises(GiftError, match="switched off"):
        pool.approve(claim.id)
    assert pool.claims                                   # still open: the admin can switch it back on, or deny
    with pytest.raises(GiftError, match="switched off"):
        pool.claim_sibling("p3", "Ren", "Kaito")
    pool.enable(g.id)
    assert pool.approve(claim.id) == g
