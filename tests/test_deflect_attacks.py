import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.monk import deflect_hook
from isekai_dm.rules.features import uses_left


def lin_attacked(srd, ch, after):
    enc, lin, gobs = fight(srd, ch, after)
    enc.end_turn()                                   # goblin-1's turn
    return enc, lin, gobs


def test_deflect_to_zero_and_redirect(srd, lin3):
    enc, lin, gobs = lin_attacked(srd, lin3, [18, 5, 4, 5, 3, 4])   # hit 7; deflect 4+2+3=9; save 5+2; 3+4+2
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 0 and lin.hp == lin.max_hp and not enc.turns["Lin"].reaction
    assert gobs[1].hp == 1 and uses_left(srd, lin.character)["focus"] == 2
    assert "🛡️ Lin deflects 7 damage." in a.notes
    assert "🛡️ Lin redirects the blow: Goblin Warrior saves 7 vs DC 13 and takes 9 slashing damage." in a.notes


def test_redirect_dodged(srd, lin3):
    enc, _, gobs = lin_attacked(srd, lin3, [18, 5, 4, 15])
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert "🛡️ Lin redirects the blow: Goblin Warrior saves 17 vs DC 13 and dodges it." in a.notes
    assert gobs[1].hp == 10


def test_partial_deflect(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [18, 5, 1])                 # 7 - (1+2+3) = 1
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 1 and uses_left(srd, lin.character)["focus"] == 3
    assert "Lin can't redirect: the damage wasn't reduced to 0." in a.notes


def test_deflect_without_redirect(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [18, 5, 4])
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    assert a.damage.taken == 0 and uses_left(srd, lin.character)["focus"] == 3


def test_miss_keeps_the_reaction(srd, lin3):
    enc, _, _ = lin_attacked(srd, lin3, [3])
    enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    assert enc.turns["Lin"].reaction


def test_fire_damage_cant_be_deflected(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [])
    hook = deflect_hook(enc, srd, lin, redirect_to=None, melee=True)
    assert hook([(7, "fire")]) == ([(7, "fire")], [])
    assert enc.turns["Lin"].reaction


def test_deflect_needs_reaction_and_ability_to_act(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [])
    enc.turns["Lin"].reaction = False
    with pytest.raises(ActionError, match="reaction"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    enc, lin, _ = lin_attacked(srd, lin3, [])
    add_condition(lin, "stunned")
    with pytest.raises(ActionError):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    assert enc.turns["goblin-1"].action                               # nothing spent


def test_deflect_needs_the_feature(srd, lin):
    enc, _, _ = lin_attacked(srd, lin, [])
    with pytest.raises(ActionError, match="Deflect Attacks"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)


def test_unknown_redirect_target(srd, lin3):
    enc, _, _ = lin_attacked(srd, lin3, [])
    with pytest.raises(ActionError):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="nobody")
    assert enc.turns["goblin-1"].action
