from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.spellcasting import SpellError, magical_cunning, slots_left

pytestmark = pytest.mark.usefixtures("no_feats")


def test_agonizing_blast(srd, akira3):
    enc, _, _gobs = fight(srd, akira3, [15, 6])
    o = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]).outcomes[0]
    assert o.hit and o.damage.taken == 9 and "Agonizing Blast: +3 damage." in o.notes


def test_no_agonizing_on_another_cantrip(srd, akira3):
    enc, _, _ = fight(srd, akira3, [15, 6])
    o = enc.cast(srd, "Chill Touch", targets=["goblin-1"], within_5ft=True).outcomes[0]
    assert o.damage.taken == 6 and not any("Agonizing" in n for n in o.notes)


def test_repelling_blast_note(srd, akira):
    two = level_up(srd, akira, invocations=["Repelling Blast: Eldritch Blast", "Fiendish Vigor"],
                   prepared=["Hex", "Charm Person", "Hellish Rebuke"])
    enc, _, _ = fight(srd, two, [15, 6])
    o = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]).outcomes[0]
    assert "Goblin Warrior is pushed 10 feet away." in o.notes


def test_pact_blade_uses_charisma(srd, akira3):
    enc, _, _ = fight(srd, akira3, [10, 5])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.attack_bonus == 3 + 2 and a.hit and a.damage.taken == 5 + 3


def test_pact_damage_type(srd, akira_base):
    from isekai_dm.rules.features import choose_class_options
    a = choose_class_options(srd, akira_base, invocations=["Pact of the Blade"], pact_weapon="Katana",
                             pact_damage="Radiant")
    enc, _, _ = fight(srd, a, [15, 5])
    assert enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False).damage.damage_type == "radiant"


def test_armor_of_shadows(srd, akira_base):
    from isekai_dm.rules.features import choose_class_options
    shadows = replace(choose_class_options(srd, akira_base, invocations=["Armor of Shadows"]), armor=None)
    enc, ak, _ = fight(srd, shadows, [])
    assert enc.invoke(srd, "Armor of Shadows") == "🌑 Akira's Armor of Shadows: AC 15."
    assert ak.ac == 15 and not enc.turns["Akira"].action
    enc, _, _ = fight(srd, replace(shadows, armor="leather-armor"), [])
    with pytest.raises(ActionError, match="armor"):
        enc.invoke(srd, "Armor of Shadows")


def test_fiendish_vigor(srd, akira3):
    enc, ak, _ = fight(srd, akira3, [])
    assert enc.invoke(srd, "Fiendish Vigor") == "💜 Akira's Fiendish Vigor: 12 temporary HP."
    assert ak.temp_hp == 12
    ak.temp_hp = 15
    enc.turns["Akira"].action = True
    enc.invoke(srd, "Fiendish Vigor")
    assert ak.temp_hp == 15


def test_invoke_needs_the_invocation(srd, akira3):
    enc, _, _ = fight(srd, akira3, [])
    with pytest.raises(ActionError, match="Armor of Shadows"):
        enc.invoke(srd, "Armor of Shadows")
    with pytest.raises(ActionError, match="can't be invoked|Invoke"):
        enc.invoke(srd, "Devil's Sight")
    assert enc.turns["Akira"].action


def test_eldritch_mind_concentration(srd, akira_base):
    from isekai_dm.rules.features import choose_class_options
    from isekai_dm.rules.spellcasting import choose_spells
    mind = choose_spells(srd, choose_class_options(srd, akira_base, invocations=["Eldritch Mind"]),
                         cantrips=["Eldritch Blast", "Chill Touch"], prepared=["Hex", "Charm Person"])
    enc, ak, _ = fight(srd, mind, [3, 15])
    enc.cast(srd, "Hex", targets=["goblin-1"])
    notes = enc.after_damage("Akira", apply_damage(ak, 4, "slashing"))
    assert "Akira" in enc.concentration and any("16 vs DC 10" in n for n in notes)   # 15 + Con 1


def test_magical_cunning(srd, akira3, mei1):
    used = replace(akira3, slots_expended={2: 2})
    back = magical_cunning(srd, used)
    assert slots_left(srd, back)[2] == 1 and uses_left(srd, back)["magical-cunning"] == 0
    with pytest.raises(SpellError, match="Long Rest"):
        magical_cunning(srd, back)
    with pytest.raises(SpellError, match="Magical Cunning"):
        magical_cunning(srd, replace(mei1, slots_expended={1: 1}))
    with pytest.raises(SpellError, match="expended"):
        magical_cunning(srd, akira3)


def test_dark_ones_blessing_on_a_kill(srd, akira3, barbarian3):
    enc, ak, gobs = fight(srd, akira3, [15, 6, 15, 6], allies=[barbarian3])
    gobs[0].hp = 3
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert "😈 Dark One's Blessing: Akira gains 6 temporary HP." in r.notes and ak.temp_hp == 6
    enc.turns["Akira"].action = True
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-2"])          # not a kill
    assert not any("Dark One" in n for n in r.notes)


def test_dark_ones_blessing_weapon_kill_keeps_higher(srd, akira3):
    enc, ak, gobs = fight(srd, akira3, [15, 5])
    gobs[0].hp = 2
    ak.temp_hp = 9
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert any("Dark One's Blessing" in n for n in a.notes) and ak.temp_hp == 9


def test_no_blessing_for_others_kills(srd, barbarian3, akira3):
    enc, _goro, gobs = fight(srd, barbarian3, [15, 3, 4], allies=[akira3])
    gobs[0].hp = 2
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert not any("Dark One" in n for n in a.notes) and enc.combatants["Akira"].temp_hp == 0


def test_pact_weapon_must_be_carried_at_level_up(srd, akira):
    with pytest.raises(CreationError):
        level_up(srd, akira, invocations=["Pact of the Blade", "Fiendish Vigor"], prepared=["Hex", "Charm Person",
                                                                                          "Hellish Rebuke"])
