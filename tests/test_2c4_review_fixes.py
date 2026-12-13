"""Fixes from the Plan 2c-4 whole-branch review."""
import pytest
from helpers import AKIRA_3, fight

from isekai_dm.rules.familiar import summon_familiar
from isekai_dm.rules.features import choose_class_options, uses_left
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.spellcasting import SpellError, slots_left


# 1. Swapping out a pact clears what the pact gave
def test_swapping_out_pact_of_the_blade_clears_the_pact_weapon(srd, akira):
    two = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3,
                   replace_invocation=("Pact of the Blade", "Eldritch Mind"))
    assert two.pact_weapon is None and two.pact_damage is None
    enc, _, _ = fight(srd, two, [10, 5])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.attack_bonus == -1 and not a.hit          # Str 8 (-1), no proficiency without the pact


def test_swapping_out_pact_of_the_chain_dismisses_the_familiar(srd, akira_base):
    from isekai_dm.rules.spellcasting import choose_spells
    chain = choose_spells(srd, choose_class_options(srd, akira_base, invocations=["Pact of the Chain"]),
                          cantrips=["Eldritch Blast", "Chill Touch"], prepared=["Hex", "Charm Person"])
    imp = summon_familiar(srd, chain, "Imp", pay="pact")
    two = level_up(srd, imp, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3,
                   replace_invocation=("Pact of the Chain", "Eldritch Mind"))
    assert two.familiar is None and two.familiar_source is None


# 2. After a Quickened spell, no level 1+ spell the same turn
def test_no_levelled_spell_after_quickening(srd, ren3):
    enc, ren, _ = fight(srd, ren3, [15, 6])
    enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"quickened": True})
    before = slots_left(srd, ren.character)
    with pytest.raises(SpellError, match="Quickened"):
        enc.cast(srd, "Scorching Ray", targets=["goblin-2"], slot_level=2)
    assert enc.turns["Ren"].action and slots_left(srd, ren.character) == before
    assert uses_left(srd, ren.character)["sorcery-points"] == 1


# 3. A shifted Druid's checks use the Beast's Str/Dex/Con (and its skill if higher)
def test_wild_shape_checks_use_beast_scores(srd, hana3):
    enc, _, _ = fight(srd, hana3, [10])
    enc.wild_shape(srd, "Riding Horse")
    r = enc.hide(srd, concealed=True)
    assert ("Dexterity", 1) in r.parts and r.total == 11


def test_wild_shape_checks_use_beast_skill_if_higher(srd, hana3):
    enc, _, _ = fight(srd, hana3, [10])
    enc.wild_shape(srd, "Wolf")
    r = enc.hide(srd, concealed=True)
    assert r.total == 10 + 4                             # the Wolf's Stealth +4 beats Dex 15's +2
