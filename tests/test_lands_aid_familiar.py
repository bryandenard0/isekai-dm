from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.rules.familiar import summon_familiar
from isekai_dm.rules.features import choose_class_options, uses_left
from isekai_dm.rules.rest import long_rest
from isekai_dm.rules.spellcasting import SpellError, slots_left


def test_lands_aid_damage_and_heal(srd, hana3, ren):
    enc, hana, gobs = fight(srd, hana3, [3, 5, 7, 15, 4, 2], allies=[ren])
    enc.combatants["Ren"].hp = 1
    assert enc.lands_aid(srd, ["goblin-1", "goblin-2"], "Ren") == [
        "🌸 Goblin Warrior fails 7 vs DC 13 and takes 8 necrotic damage.",
        "🌸 Goblin Warrior saves 15 vs DC 13 and takes 4 necrotic damage.",
        "🌸 Ren regains 6 HP."]
    assert gobs[0].hp == gobs[0].max_hp - 8 and gobs[1].hp == gobs[1].max_hp - 4
    assert not enc.turns["Hana"].action and uses_left(srd, hana.character)["wild-shape"] == 1


def test_lands_aid_without_a_heal(srd, hana3):
    enc, _, _ = fight(srd, hana3, [3, 5, 7])
    assert len(enc.lands_aid(srd, ["goblin-1"], None)) == 1


def test_lands_aid_in_wild_shape(srd, hana3):
    enc, hana, _ = fight(srd, hana3, [3, 5, 7])
    enc.wild_shape(srd, "Wolf")
    enc.lands_aid(srd, ["goblin-1"], None)
    assert uses_left(srd, hana.character)["wild-shape"] == 0 and "Hana" in enc.wild_forms


@pytest.mark.parametrize("case, match", [("no-uses", "Wild Shape"), ("empty", "at least one"),
                                         ("dead-heal", "dead"), ("not-land", "Land's Aid")])
def test_lands_aid_refusals_spend_nothing(srd, hana2, hana3, ren, case, match):
    ch = {"no-uses": replace(hana3, resources_spent={"wild-shape": 2}), "not-land": hana2}.get(case, hana3)
    enc, hana, _ = fight(srd, ch, [], allies=[ren])
    if case == "dead-heal":
        enc.combatants["Ren"].dead = True
    targets = [] if case == "empty" else ["goblin-1"]
    with pytest.raises(ActionError, match=match):
        enc.lands_aid(srd, targets, "Ren" if case == "dead-heal" else None)
    assert enc.turns["Hana"].action
    assert uses_left(srd, hana.character).get("wild-shape") == uses_left(srd, ch).get("wild-shape")


def test_wild_companion(srd, hana2):
    owl = summon_familiar(srd, hana2, "Owl", pay="wild-shape")
    assert (owl.familiar, owl.familiar_source) == ("owl", "wild-companion")
    assert uses_left(srd, owl)["wild-shape"] == 1
    assert long_rest(owl).character.familiar is None
    by_slot = summon_familiar(srd, hana2, "Cat", pay="slot")
    assert by_slot.familiar == "cat" and slots_left(srd, by_slot)[1] == slots_left(srd, hana2)[1] - 1


def test_familiar_slot_pay_needs_the_spell(srd, ren, hana):
    with pytest.raises(SpellError, match="Find Familiar"):
        summon_familiar(srd, ren, "Owl", pay="slot")
    with pytest.raises(SpellError, match="Wild Shape|Wild Companion"):
        summon_familiar(srd, hana, "Owl", pay="wild-shape")


def test_pact_of_the_chain_imp(srd, akira_base):
    chain = choose_class_options(srd, akira_base, invocations=["Pact of the Chain"])
    imp = summon_familiar(srd, chain, "Imp", pay="pact")
    assert (imp.familiar, imp.familiar_source) == ("imp", "pact-of-the-chain")
    assert long_rest(imp).character.familiar == "imp"
    with pytest.raises(SpellError, match="Pact of the Chain"):
        summon_familiar(srd, akira_base, "Imp", pay="pact")


def test_bad_familiar_form(srd, hana2):
    with pytest.raises(SpellError, match="Owl"):
        summon_familiar(srd, hana2, "Wolf", pay="wild-shape")
    with pytest.raises(SpellError, match="Pay"):
        summon_familiar(srd, hana2, "Owl", pay="gold")
