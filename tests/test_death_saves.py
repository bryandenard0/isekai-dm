"""Death for graduates (Plan 10): the engine's death saves, the time of death, Revivify, finishing the dying and
stabilizing a dying ally."""
from dataclasses import replace

import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage, death_save, revivify
from isekai_dm.rules.dice import FixedRng


def _down(c):
    apply_damage(c, c.hp, "slashing")
    assert c.hp == 0 and not c.dead and not c.stable
    return c


# --- the SRD's rules, as a checklist -------------------------------------------------------------------
def test_a_20_regains_1_hp(srd, kaito):
    k = _down(from_character(srd, kaito))
    assert death_save(k, FixedRng([20])).regained_hp and k.hp == 1 and k.conscious


def test_a_1_is_two_failures(srd, kaito):
    k = _down(from_character(srd, kaito))
    death_save(k, FixedRng([1]))
    assert k.death_failures == 2 and not k.dead


def test_three_successes_make_you_stable_and_three_failures_kill(srd, kaito):
    k = _down(from_character(srd, kaito))
    for _ in range(3):
        death_save(k, FixedRng([12]))
    assert k.stable and not k.dead
    k2 = _down(from_character(srd, kaito))
    for _ in range(3):
        death_save(k2, FixedRng([5]))
    assert k2.dead


def test_damage_at_0_hp_is_a_failure_and_a_critical_two(srd, kaito):
    k = _down(from_character(srd, kaito))
    apply_damage(k, 1, "slashing")
    assert k.death_failures == 1
    apply_damage(k, 1, "slashing", critical=True)
    assert k.dead


def test_massive_damage_kills(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, k.hp + k.max_hp, "slashing")
    assert k.dead


# --- the time of death ---------------------------------------------------------------------------------
def _fight(srd, *chars):
    cs = [from_character(srd, ch) for ch in chars] + [from_monster(srd, "goblin-warrior", combatant_id="goblin-1")]
    rolls = [20 - 5 * i for i in range(len(cs))]    # characters first in initiative, in the order given
    return Encounter(cs, FixedRng(rolls)), cs


def test_a_death_records_its_round(srd, kaito):
    enc, (k, _g) = _fight(srd, kaito)
    enc.start_turn()
    apply_damage(k, k.hp + k.max_hp, "slashing")
    enc.end_turn()
    assert k.dead and k.died_round == 1


def test_an_old_combatant_without_died_round_loads(srd, kaito):
    k = from_character(srd, kaito)
    del k.__dict__["died_round"]
    assert k.died_round is None


# --- Revivify --------------------------------------------------------------------------------------------
def test_revivify_within_a_minute_with_a_diamond(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, k.hp + k.max_hp, "slashing")
    k.died_round = 3
    revivify(k, 13, diamond=True)
    assert not k.dead and k.hp == 1 and k.conscious and k.died_round is None


def test_revivify_too_late_without_a_diamond_or_on_the_living(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, k.hp + k.max_hp, "slashing")
    k.died_round = 1
    with pytest.raises(ActionError, match="Too late: Revivify works within a minute of death."):
        revivify(k, 12, diamond=True)
    with pytest.raises(ActionError, match="Revivify needs a diamond worth 300 gp, and it's used up."):
        revivify(k, 2, diamond=False)
    with pytest.raises(ActionError, match="isn't dead"):
        revivify(from_character(srd, kaito), 1, diamond=True)


# --- finishing the dying ----------------------------------------------------------------------------------
def test_finish_dying_rolls_until_stable_or_dead(srd, kaito, mira):
    enc, (k, m, _g) = _fight(srd, kaito, mira)
    _down(k)
    _down(m)
    enc.rng = FixedRng([12, 3, 15, 4, 11, 2])      # Kaito, Mira, Kaito, Mira, Kaito (stable), Mira (dead)
    notes = enc.finish_dying()
    assert k.stable and m.dead
    assert notes[0] == "Kaito makes a death saving throw: 12 (success)."
    assert len(notes) == 8 and notes[-3:] == ["Kaito is stable.", "Mira makes a death saving throw: 2 (failure).",
                                              "Mira has died."]


def test_finish_dying_is_the_same_for_the_same_seed(srd, kaito):
    import random
    results = []
    for _ in range(2):
        enc, (k, _g) = _fight(srd, kaito)
        _down(k)
        enc.rng = random.Random(7)
        results.append((enc.finish_dying(), k.dead, k.stable))
    assert results[0] == results[1]


def test_a_tender_with_spare_the_dying_stabilizes_at_once(srd, kaito, sora):
    sora = replace(sora, cantrips=("sacred-flame", "spare-the-dying"))
    enc, (k, _s, _g) = _fight(srd, kaito, sora)
    _down(k)
    enc.rng = FixedRng([5])                          # one failed save, then Sora casts Spare the Dying
    notes = enc.finish_dying(tender_id="Sora")
    assert k.stable and k.death_failures == 0
    assert notes[-1] == "Sora casts Spare the Dying: Kaito is stable."


def test_a_tender_without_it_makes_the_medicine_check(srd, kaito, mira):
    enc, (k, _m, _g) = _fight(srd, kaito, mira)
    _down(k)
    enc.rng = FixedRng([5, 4, 6, 9])                 # fail, Mira's check 4+1 (miss), fail, Mira's check 9+1 = 10
    notes = enc.finish_dying(tender_id="Mira")
    assert k.stable and not k.dead
    assert "Mira tends Kaito: Medicine 10 against DC 10, a success. Kaito is stable." in notes


# --- saving a dying ally (Task 2) --------------------------------------------------------------------
from isekai_dm.combat.board import Board

pytestmark = pytest.mark.usefixtures("no_feats")


def _boarded(srd, *chars, squares=("A1", "A2", "A3")):
    """Characters on a board in initiative order (the first acts first), and a goblin far away."""
    enc, cs = _fight(srd, *chars)
    board = Board(8, 8)
    for c, sq in zip(cs, (*squares[:len(chars)], "H8"), strict=True):
        board.positions[c.id] = board.square(sq)
    enc.board = board
    enc.start_turn()
    return enc, cs


def test_help_with_medicine_stabilizes_a_dying_ally(srd, sora, kaito):
    enc, (_s, k, _g) = _boarded(srd, sora, kaito)
    _down(k)
    enc.rng = FixedRng([5])                          # 5 + Wis 3 + proficiency 2 = 10: Sora is proficient
    result, note = enc.stabilize_ally("Kaito")
    assert result.total == 10 and k.stable
    assert note == "Sora tends Kaito: Medicine 10 against DC 10, a success. Kaito is stable."
    assert not enc.turns["Sora"].action


def test_a_low_medicine_check_uses_the_action_and_changes_nothing(srd, mira, kaito):
    enc, (_m, k, _g) = _boarded(srd, mira, kaito)
    _down(k)
    enc.rng = FixedRng([3])
    _result, note = enc.stabilize_ally("Kaito")
    assert not k.stable and note.endswith("not enough.") and not enc.turns["Mira"].action


def test_help_on_an_ally_is_refused_with_a_reason(srd, mira, kaito):
    enc, (_m, k, _g) = _boarded(srd, mira, kaito, squares=("A1", "A5"))
    _down(k)
    with pytest.raises(ActionError, match="Kaito is too far away: you need to be within 5 feet."):
        enc.stabilize_ally("Kaito")
    enc2, (_m2, k2, _g2) = _boarded(srd, mira, kaito)
    with pytest.raises(ActionError, match="Kaito is still standing"):
        enc2.stabilize_ally("Kaito")
    apply_damage(k2, k2.hp + k2.max_hp, "slashing")
    with pytest.raises(ActionError, match="Kaito is dead"):
        enc2.stabilize_ally("Kaito")
    assert enc2.turns["Mira"].action                   # a refusal spends nothing


def test_spare_the_dying_stabilizes_at_15_feet_and_not_at_20(srd, sora, kaito):
    sora = replace(sora, cantrips=("sacred-flame", "spare-the-dying"))
    enc, (_s, k, _g) = _boarded(srd, sora, kaito, squares=("A1", "A4"))
    _down(k)
    r = enc.cast(srd, "Spare the Dying", targets=["Kaito"])
    assert k.stable and "Kaito is stable." in r.notes
    enc2, (_s2, k2, _g2) = _boarded(srd, sora, kaito, squares=("A1", "A5"))
    _down(k2)
    with pytest.raises(ValueError, match="out of Spare the Dying's range"):
        enc2.cast(srd, "Spare the Dying", targets=["Kaito"])
    enc3, (_s3, _k3, _g3) = _boarded(srd, sora, kaito, squares=("A1", "A2"))
    with pytest.raises(ValueError, match="Kaito isn't at 0 hit points"):
        enc3.cast(srd, "Spare the Dying", targets=["Kaito"])


def test_healing_wakes_the_dying_and_clears_their_saves(srd, kaito):
    from isekai_dm.combat.hp import heal
    k = _down(from_character(srd, kaito))
    death_save(k, FixedRng([4]))
    heal(k, 3)
    assert k.conscious and k.death_failures == 0 and k.death_successes == 0
