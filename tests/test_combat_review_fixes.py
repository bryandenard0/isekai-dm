"""Findings from the whole-branch review of the combat core."""
import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import monster_attack
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition, attack_context
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage, apply_hit, heal
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.srd import SrdLookupError

pytestmark = pytest.mark.usefixtures("no_feats")


def tough(srd, kaito):
    k = from_character(srd, kaito)
    k.hp = k.max_hp = 99
    return k


def monster(srd, name):
    return from_monster(srd, name, combatant_id=f"{name}-1")


# --- 1. Monster damage: "plus" adds, "or … if" chooses, later sentences are riders ---------
def test_boar_charge_damage_is_a_rider(srd, kaito):
    k = tough(srd, kaito)
    a = monster_attack(srd, monster(srd, "boar"), k, "Gore", within_5ft=True, ranged=False, rng=FixedRng([15, 3]))
    assert a.damage.taken == 4 and any("20+ feet" in r for r in a.riders)


def test_swarm_of_rats_uses_lower_damage_when_bloodied(srd, kaito):
    k = tough(srd, kaito)
    rats = monster(srd, "swarm-of-rats")
    assert monster_attack(srd, rats, k, "Bites", within_5ft=True, ranged=False,
                          rng=FixedRng([15, 2, 3])).damage.taken == 5
    rats.hp = rats.max_hp // 2
    assert monster_attack(srd, rats, k, "Bites", within_5ft=True, ranged=False,
                          rng=FixedRng([15, 3])).damage.taken == 3


def test_chimera_bite_bigger_only_with_advantage(srd, kaito):
    k = tough(srd, kaito)
    chimera = monster(srd, "chimera")
    assert monster_attack(srd, chimera, k, "Bite", within_5ft=True, ranged=False,
                          rng=FixedRng([15, 2, 2])).damage.taken == 8
    add_condition(k, "prone")
    assert monster_attack(srd, chimera, k, "Bite", within_5ft=True, ranged=False,
                          rng=FixedRng([3, 15, 1, 1, 1, 1])).damage.taken == 8      # 4d6+4


def test_mimic_bite_alternative_in_the_middle(srd, kaito):
    k = tough(srd, kaito)
    mimic = monster(srd, "mimic")
    assert monster_attack(srd, mimic, k, "Bite", within_5ft=True, ranged=False,
                          rng=FixedRng([15, 2, 3])).damage.taken == 8               # 1d8+3 plus 1d8
    add_condition(k, "grappled")
    assert monster_attack(srd, mimic, k, "Bite", within_5ft=True, ranged=False,
                          rng=FixedRng([15, 4, 4, 2])).damage.taken == 13           # 2d8+3 plus 1d8


def test_stirge_attach_damage_is_a_rider(srd, kaito):
    k = tough(srd, kaito)
    a = monster_attack(srd, monster(srd, "stirge"), k, "Proboscis", within_5ft=True, ranged=False,
                       rng=FixedRng([15, 2]))
    assert a.damage.taken == 5 and any("While attached" in r and "2d4" in r for r in a.riders)


# --- 2. A knocked-out creature wakes when healed ---------------------------------------------
def test_knocked_out_wakes_on_healing(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "bludgeoning", nonlethal=True)
    heal(k, 5)
    assert (k.hp, "unconscious" in k.conditions, k.conscious) == (6, False, True)


# --- 3. Only reactions can be used out of turn -------------------------------------------------
def test_action_out_of_turn_refused(srd, kaito):
    enc = Encounter([from_character(srd, kaito), monster(srd, "goblin-warrior")], FixedRng([14, 10]))
    enc.start_turn()
    with pytest.raises(ActionError) as e:
        enc.use("action", combatant_id="goblin-warrior-1")
    assert "turn" in str(e.value)


# --- 4. A typo doesn't burn the Action ------------------------------------------------------------
def test_typo_does_not_spend_action(srd, kaito):
    enc = Encounter([from_character(srd, kaito), monster(srd, "goblin-warrior")], FixedRng([14, 10, 12, 3]))
    enc.start_turn()
    with pytest.raises(SrdLookupError):
        enc.attack(srd, "goblin-warrior-1", "Katanna", within_5ft=True, ranged=False)
    assert enc.attack(srd, "goblin-warrior-1", "Kunai", within_5ft=True, ranged=False).hit


# --- 5. Attacking ends Hide ---------------------------------------------------------------------
def test_attacking_reveals_a_hidden_attacker(srd, kaito):
    enc = Encounter([from_character(srd, kaito), monster(srd, "goblin-warrior")], FixedRng([14, 10, 13, 15, 3, 2, 4]))  # + Sneak Attack 1d6
    enc.start_turn()
    enc.hide(srd, concealed=True)
    enc.turns["Kaito"].action = True                       # e.g. Cunning Action later; isolate the rule
    a = enc.attack(srd, "goblin-warrior-1", "Kunai", within_5ft=True, ranged=False)
    k = enc.combatants["Kaito"]
    assert a.context.mode is RollMode.ADVANTAGE                      # Invisible while attacking
    assert "invisible" not in k.conditions and "Kaito" not in enc.hide_totals


# --- 6. Ranged attacks within 5 feet have Disadvantage ------------------------------------------
def test_ranged_attack_within_5ft(srd, kaito):
    k, g = from_character(srd, kaito), monster(srd, "goblin-warrior")
    ctx = attack_context(g, k, within_5ft=True, ranged=True)
    assert ctx.mode is RollMode.DISADVANTAGE and "ranged" in ctx.reasons[0]
    assert attack_context(g, k, within_5ft=False, ranged=True).mode is RollMode.NORMAL


# --- 7. Initiative is a Dexterity check: Exhaustion and Poisoned apply ---------------------------
def test_initiative_takes_exhaustion_and_poisoned(srd, kaito):
    k, g = from_character(srd, kaito), monster(srd, "goblin-warrior")
    add_condition(k, "exhaustion")
    add_condition(k, "poisoned")
    enc = Encounter([k, g], FixedRng([15, 10, 10]))
    assert enc.initiative["Kaito"] == 10 + 3 - 2                       # Disadvantage keeps 10, Exhaustion -2


# --- 8. One hit is one damage event -------------------------------------------------------------
def test_massive_damage_uses_the_whole_hit(srd, kaito):
    k = from_character(srd, kaito)                                     # 10 HP, max 10
    r = apply_hit(k, [(14, "piercing"), (7, "poison")])
    assert r.died and r.taken == 21 and r.damage_type == "piercing and poison"


def test_failure_counted_when_first_type_is_immune(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    k.immunities = frozenset({"piercing"})
    assert apply_hit(k, [(5, "piercing"), (3, "poison")]).death_failures_added == 1


# --- re-graded minors ---------------------------------------------------------------------------
def test_help_expires_at_helpers_next_turn(srd, kaito, mira):
    k, m, g = from_character(srd, kaito), from_character(srd, mira), monster(srd, "goblin-warrior")
    enc = Encounter([m, k, g], FixedRng([18, 14, 2]))
    enc.start_turn()
    enc.help_attack("goblin-warrior-1")
    for _ in range(3):
        enc.end_turn()
    enc.start_turn()                                                    # Mira's next turn
    assert enc.help_marks == {}


def test_tutorial_character_survives_exhaustion_6(srd, kaito):
    k = from_character(srd, kaito, protected=True)
    for _ in range(6):
        add_condition(k, "exhaustion")
    assert (k.dead, k.exhaustion) == (False, 5)
