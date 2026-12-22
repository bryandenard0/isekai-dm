import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.dice import FixedRng, RollMode

pytestmark = pytest.mark.usefixtures("no_feats")


def pair(srd, kaito):
    return from_character(srd, kaito), from_monster(srd, "goblin-warrior", combatant_id="goblin-1")


def test_initiative_order_and_tiebreak(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([g, k], FixedRng([15, 14]))                                # 17 vs 17
    assert enc.order == ["Kaito", "goblin-1"] and enc.round == 1 and enc.current == "Kaito"


def test_surprised_rolls_with_disadvantage(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([k, g], FixedRng([14, 5, 15]), surprised={"Kaito"})
    assert enc.initiative == {"Kaito": 8, "goblin-1": 17} and enc.order[0] == "goblin-1"


def test_invisible_rolls_initiative_with_advantage(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "invisible")
    enc = Encounter([k, g], FixedRng([3, 16, 10]))
    assert enc.initiative["Kaito"] == 19


def test_second_action_refused(srd, kaito):
    enc = Encounter(list(pair(srd, kaito)), FixedRng([14, 10]))
    enc.start_turn()
    enc.use("action")
    with pytest.raises(ActionError) as e:
        enc.use("action")
    assert "already used your action" in str(e.value)


def test_reaction_once_per_round(srd, kaito):
    enc = Encounter(list(pair(srd, kaito)), FixedRng([14, 10]))
    enc.start_turn()
    enc.use("reaction", combatant_id="goblin-1")
    with pytest.raises(ActionError):
        enc.use("reaction", combatant_id="goblin-1")
    enc.end_turn()
    enc.start_turn()                                                           # goblin's turn: reaction back
    enc.use("reaction", combatant_id="goblin-1")


def test_incapacitated_cannot_act(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([k, g], FixedRng([14, 10]))
    enc.start_turn()
    add_condition(k, "stunned")
    with pytest.raises(ActionError):
        enc.dodge()


def test_dash_doubles_movement_and_exhaustion_slows(srd, kaito):
    k, g = pair(srd, kaito)
    add_condition(k, "exhaustion")
    add_condition(k, "exhaustion")
    enc = Encounter([k, g], FixedRng([14, 10]))
    enc.start_turn()
    enc.dash()
    assert enc.turns["Kaito"].movement == 40


def test_dodge_lasts_until_next_turn(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([k, g], FixedRng([14, 10, 12, 5]))
    enc.start_turn()
    enc.dodge()
    enc.end_turn()
    enc.start_turn()
    a = enc.attack(srd, "Kaito", "Scimitar", within_5ft=True, ranged=False)
    assert a.context.mode is RollMode.DISADVANTAGE


def test_help_grants_advantage_once(srd, kaito, mira):
    k, g = pair(srd, kaito)
    m = from_character(srd, mira)
    enc = Encounter([m, k, g], FixedRng([18, 14, 2, 10, 12, 3, 4]))          # Mira 19, Kaito 17, goblin 4; Sneak 1d6=4
    enc.start_turn()
    enc.help_attack("goblin-1")
    enc.end_turn()
    enc.start_turn()
    first = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert first.context.mode is RollMode.ADVANTAGE and first.hit and enc.help_marks == {}


def test_hide_needs_concealment_then_search(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([k, g], FixedRng([14, 10, 13, 13]))
    enc.start_turn()
    with pytest.raises(ActionError):
        enc.hide(srd, concealed=False)
    assert enc.hide(srd, concealed=True).total == 18 and "invisible" in k.conditions
    enc.end_turn()
    enc.start_turn()
    assert enc.search(srd, "Kaito").success is False                          # 13 - 1 = 12 < 18
    assert "invisible" in k.conditions


def test_death_save_at_turn_start(srd, kaito):
    k, g = pair(srd, kaito)
    apply_damage(k, 10, "slashing")                                            # Incapacitated: initiative disadvantage
    enc = Encounter([k, g], FixedRng([14, 14, 10, 12]))
    assert any("death saving throw" in n for n in enc.start_turn())
    assert k.death_successes == 1


def test_protected_makes_no_death_save(srd, kaito):
    k, g = pair(srd, kaito)
    k.protected = True
    apply_damage(k, 10, "slashing")
    enc = Encounter([k, g], FixedRng([14, 14, 10]))
    assert not any("death saving throw" in n for n in enc.start_turn())


def test_dead_are_skipped_and_fight_ends(srd, kaito):
    k, g = pair(srd, kaito)
    enc = Encounter([k, g], FixedRng([14, 10]))
    apply_damage(g, 99, "slashing")
    assert enc.end_turn() == "Kaito" and enc.round == 2 and enc.is_over() == "party"


def test_unknown_combatant_id(srd, kaito):
    enc = Encounter(list(pair(srd, kaito)), FixedRng([14, 10]))
    enc.start_turn()
    with pytest.raises(ActionError):
        enc.help_attack("goblin-9")
