import itertools

from isekai_dm.gifts.parts import (
    BUDGETS,
    DRAWBACKS,
    EFFECTS,
    QUOTAS,
    RANK_ODDS,
    RANKS,
    SAMPLES,
    THEMES,
    TRIGGERS,
    power,
)

CONTROL = {"charmed", "frightened", "incapacitated", "paralyzed", "petrified", "stunned", "unconscious"}


def test_ranks_odds_budgets_quotas():
    assert RANKS == ("C", "B", "A", "S")
    assert RANK_ODDS == {"C": 50, "B": 30, "A": 15, "S": 5}
    assert QUOTAS == {"C": 500, "B": 300, "A": 150, "S": 50}
    assert sum(QUOTAS.values()) == 1000
    lows = [BUDGETS[r] for r in RANKS]
    for (lo1, hi1), (lo2, hi2) in itertools.pairwise(lows):
        assert lo1 <= hi1 < lo2 <= hi2


def test_power_adds_costs():
    effect, trigger, theme = EFFECTS["bonus-damage"], TRIGGERS["hit-pb"], THEMES["void"]
    assert power("bonus-damage", 2, "hit-pb", "void") == effect.magnitudes[1][1] + trigger.cost + theme.cost == 5


def test_triggers_fit_effects():
    for effect in EFFECTS.values():
        fits = [t for t in TRIGGERS.values() if t.when in effect.when]
        assert fits, effect.key
        if "hit" in effect.when:
            assert "attacked" not in effect.when


def test_drawbacks_by_rank():
    for rank in RANKS:
        assert [d for d in DRAWBACKS.values() if d.rank == rank], rank
    for d in DRAWBACKS.values():
        assert d.heat == (d.rank == "S")


def test_drawbacks_never_take_control_or_kill():
    for d in DRAWBACKS.values():
        assert not (d.conditions & CONTROL), d.key
        text = d.text.lower()
        if "hp" in text:
            assert "never below 1" in text
        assert (d.lessened is not None) == (d.rank in ("A", "S")), d.key


def test_samples_fit_their_budgets():
    ranks = {s.name: s.rank for s in SAMPLES}
    assert ranks == {"Hound's Nose": "C", "Ember Veins": "B", "Second Heartbeat": "A", "Stillwater Eye": "S"}
    for s in SAMPLES:
        lo, hi = BUDGETS[s.rank]
        assert lo <= power(s.effect, s.magnitude, s.trigger, s.theme) <= hi, s.name
        assert DRAWBACKS[s.drawback].rank == s.rank
        assert TRIGGERS[s.trigger].when in EFFECTS[s.effect].when


def test_themes():
    assert len(THEMES) == 24
    for t in THEMES.values():
        assert t.damage and t.opposite and t.weak_save in ("str", "dex", "con", "int", "wis", "cha")
        assert len(t.words) >= 3
