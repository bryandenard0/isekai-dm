import json

import pytest

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import (
    CONDITIONS,
    add_condition,
    attack_context,
    check_context,
    d20_penalty,
    effective_speed,
    normalize_condition,
    remove_condition,
    save_context,
)
from isekai_dm.rules.dice import RollMode
from isekai_dm.srd import SrdLookupError
from isekai_dm.srd.loader import DATA_DIR


def pair(srd, kaito):
    return from_character(srd, kaito), from_monster(srd, "goblin-warrior", combatant_id="goblin-1")


def test_condition_list_matches_data():
    data = json.loads((DATA_DIR / "5e-SRD-Conditions.json").read_text())
    assert set(CONDITIONS) == {c["index"] for c in data}


def test_poisoned_attacker(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "Poisoned")
    ctx = attack_context(k, g, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.DISADVANTAGE and ctx.reasons == ("Disadvantage: Kaito is Poisoned.",)


def test_prone_target_near_and_far(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(g, "prone")
    assert attack_context(k, g, within_5ft=True, ranged=False).mode is RollMode.ADVANTAGE
    assert attack_context(k, g, within_5ft=False, ranged=True).mode is RollMode.DISADVANTAGE


def test_advantage_and_disadvantage_cancel(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "poisoned")
    add_condition(g, "restrained")
    ctx = attack_context(k, g, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.NORMAL and len(ctx.reasons) == 2


def test_invisible_attacker_and_target(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "invisible")
    assert attack_context(k, g, within_5ft=True, ranged=False).mode is RollMode.ADVANTAGE
    assert attack_context(g, k, within_5ft=True, ranged=False).mode is RollMode.DISADVANTAGE


def test_grappled_attacker(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "grappled")
    assert attack_context(k, g, within_5ft=True, ranged=False, attacker_grappled_by="goblin-1").mode is RollMode.NORMAL
    assert attack_context(k, g, within_5ft=True, ranged=False,
                          attacker_grappled_by="other").mode is RollMode.DISADVANTAGE


def test_help_gives_advantage(srd, kaito):
    k, g = pair(srd, kaito)
    ctx = attack_context(k, g, within_5ft=True, ranged=False, help_from="Mira")
    assert ctx.mode is RollMode.ADVANTAGE and "Mira" in ctx.reasons[0]


def test_unconscious_target_auto_crit_only_within_5ft(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(g, "unconscious")
    assert attack_context(k, g, within_5ft=True, ranged=False).auto_crit
    assert not attack_context(k, g, within_5ft=False, ranged=True).auto_crit
    assert "prone" in g.conditions and "incapacitated" in g.conditions


def test_stunned_auto_fails_dex_save(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "Stunned")
    assert save_context(k, "dex").auto_fail and not save_context(k, "wis").auto_fail
    assert "incapacitated" in k.conditions


def test_restrained_dex_save_disadvantage(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "restrained")
    assert save_context(k, "Dexterity").mode is RollMode.DISADVANTAGE


def test_poisoned_check_disadvantage(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "poisoned")
    assert check_context(k).mode is RollMode.DISADVANTAGE


def test_dodge_gives_disadvantage_and_dex_advantage(srd, kaito):
    k, g = pair(srd, kaito)
    assert attack_context(k, g, within_5ft=True, ranged=False, target_dodging=True).mode is RollMode.DISADVANTAGE
    assert save_context(g, "dex", dodging=True).mode is RollMode.ADVANTAGE


def test_dodge_lost_when_incapacitated(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(g, "incapacitated")
    ctx = attack_context(k, g, within_5ft=True, ranged=False, target_dodging=True)
    assert ctx.mode is RollMode.NORMAL and not any("Dodg" in r for r in ctx.reasons)


def test_removing_stunned_clears_implied_incapacitated(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "stunned")
    add_condition(k, "paralyzed")
    remove_condition(k, "stunned")
    assert "incapacitated" in k.conditions
    remove_condition(k, "paralyzed")
    assert "incapacitated" not in k.conditions


def test_directly_added_incapacitated_survives_removal_of_source(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "incapacitated")
    add_condition(k, "stunned")
    remove_condition(k, "stunned")
    assert "incapacitated" in k.conditions


def test_ending_unconscious_leaves_prone(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "unconscious")
    remove_condition(k, "unconscious")
    assert "prone" in k.conditions and "incapacitated" not in k.conditions


def test_immune_condition_not_applied(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1")
    applied, note = add_condition(s, "poisoned")
    assert (applied, "poisoned" in s.conditions) == (False, False) and "immune" in note


def test_exhaustion_levels(srd, kaito):
    k, _ = pair(srd, kaito)
    for _ in range(2):
        add_condition(k, "exhaustion")
    assert (k.exhaustion, d20_penalty(k), effective_speed(k, 30)) == (2, -4, 20)
    remove_condition(k, "exhaustion")
    assert k.exhaustion == 1 and "exhaustion" in k.conditions
    for _ in range(5):
        add_condition(k, "exhaustion")
    assert k.dead


def test_speed_zero_conditions(srd, kaito):
    k, _ = pair(srd, kaito)
    add_condition(k, "grappled")
    assert effective_speed(k, 30) == 0


def test_unknown_condition_suggests():
    with pytest.raises(SrdLookupError) as e:
        normalize_condition("poisened")
    assert "poisoned" in str(e.value)
