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


def _sample(name):
    from isekai_dm.gifts.model import Gift
    from isekai_dm.gifts.naming import flavor_for, quest_for
    s = next(x for x in SAMPLES if x.name == name)
    quest = quest_for(s.theme, s.name) if s.rank in ("A", "S") else None
    return Gift("gift-x", s.name, s.rank, s.effect, s.magnitude, s.trigger, s.theme, s.drawback,
                power(s.effect, s.magnitude, s.trigger, s.theme), flavor_for(s.effect, s.theme, s.name), quest)


def test_gift_round_trips():
    import json

    from isekai_dm.gifts.model import Gift
    g = _sample("Second Heartbeat")
    assert Gift.from_dict(json.loads(json.dumps(g.to_dict()))) == g


def test_power_text_grows():
    from isekai_dm.gifts.model import drawback_text, max_uses, power_text
    ember = _sample("Ember Veins")
    assert "+2d6 fire damage" in power_text(ember, 1)
    assert "+3d6 fire damage" in power_text(ember, 3)
    assert "+4d6 fire damage" in power_text(ember, 5)
    assert "2 times per Long Rest" in power_text(ember, 1)
    heart = _sample("Second Heartbeat")
    assert [max_uses(heart, lv) for lv in (1, 3, 5)] == [1, 2, 3]
    assert "2 times per Long Rest" in power_text(heart, 3)
    assert drawback_text(heart) == "Each use gives you a level of Exhaustion."
    assert drawback_text(_sample("Ember Veins")) == "Disadvantage on saving throws against cold damage."
    nose = _sample("Hound's Nose")
    assert max_uses(nose, 5) is None
    assert power_text(nose, 1) == "Always on: Advantage on Survival checks."
    assert power_text(nose, 5).endswith("Advantage on Survival checks, and +2 to them.")


def test_lessened_drawback_text():
    from isekai_dm.gifts.model import drawback_text
    assert "on a d20 roll of 1–10" in drawback_text(_sample("Second Heartbeat"), lessened=True)
    assert "on 1–2" in drawback_text(_sample("Stillwater Eye"), lessened=True)
    assert drawback_text(_sample("Ember Veins"), lessened=True) == drawback_text(_sample("Ember Veins"))


def test_names_are_deterministic():
    from isekai_dm.gifts.naming import flavor_for, name_for, quest_for
    assert name_for("bonus-damage", "ember", set()) == "Ember Veins"
    assert name_for("bonus-damage", "ember", {"Ember Veins"}) == "Ember Fang"
    assert flavor_for("heal", "moon", "Moon Bloom") == flavor_for("heal", "moon", "Moon Bloom")
    assert quest_for("blood", "Second Heartbeat") == quest_for("blood", "Second Heartbeat")
    assert _sample("Ember Veins").quest is None and _sample("Stillwater Eye").quest
    assert _sample("Stillwater Eye").heat and not _sample("Second Heartbeat").heat
