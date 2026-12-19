import json
from collections import Counter

from isekai_dm.gifts.generate import DATA_PATH, GIFT_SEED, generate_library
from isekai_dm.gifts.library import gift, load_library
from isekai_dm.gifts.parts import BUDGETS, DRAWBACKS, QUOTAS, RANKS, SAMPLES, power


def test_quotas_met():
    lib = load_library()
    assert len(lib.gifts) == 1000
    assert Counter(g.rank for g in lib.gifts) == Counter(QUOTAS)
    assert [g.id for g in lib.gifts] == [f"gift-{i:04d}" for i in range(1, 1001)]
    assert gift("gift-0001") is lib.gifts[0]


def test_every_gift_in_budget_and_rank_matched():
    for g in load_library().gifts:
        lo, hi = BUDGETS[g.rank]
        assert lo <= g.power == power(g.effect, g.magnitude, g.trigger, g.theme) <= hi, g
        assert DRAWBACKS[g.drawback].rank == g.rank, g
        assert (g.quest is not None) == (g.rank in ("A", "S")), g


def test_no_two_too_close():
    gifts = load_library().gifts
    assert len({(g.effect, g.magnitude, g.trigger, g.theme) for g in gifts}) == 1000
    assert len({g.name for g in gifts}) == 1000


def test_rejections_counted():
    summary = load_library().summary
    assert summary["kept"] == QUOTAS
    for reason in ("over_budget", "under_budget", "too_close"):
        assert set(summary[reason]) == set(RANKS)
    assert sum(summary["over_budget"].values()) > 0


def test_samples_in_library():
    by_name = {g.name: g for g in load_library().gifts}
    for s in SAMPLES:
        assert by_name[s.name].rank == s.rank
        assert by_name[s.name].flavor == s.flavor


def test_committed_file_matches_generator():
    committed = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    lib = generate_library(GIFT_SEED)
    assert committed["summary"] == lib.summary
    assert committed["gifts"] == [g.to_dict() for g in lib.gifts]
