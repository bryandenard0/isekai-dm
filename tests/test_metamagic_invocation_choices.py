import pytest
from helpers import AKIRA_3, AKIRA_4, REN_4, REN_6

from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.invocations import has_invocation, invocation_names
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.spellcasting import always_prepared


def test_metamagic_choice(srd, ren, ren2, ren3):
    assert ren2.metamagic == ("quickened", "transmuted") and ren3.metamagic == ren2.metamagic
    for picks, match in [(["Quickened Spell"], "2"), (["Quickened Spell", "Quickened Spell"], "twice"),
                         (["Quickened Spell", "Hasty Spell"], "Metamagic")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, ren, metamagic=picks, prepared=REN_4)
    with pytest.raises(CreationError, match="Metamagic"):
        level_up(srd, ren, prepared=REN_4)
    swapped = level_up(srd, ren2, subclass="Draconic Sorcery", prepared=REN_6,
                       replace_metamagic=("Transmuted Spell", "Careful Spell"))
    assert swapped.metamagic == ("quickened", "careful")
    for swap, match in [(("Twinned Spell", "Careful Spell"), "doesn't know"),
                        (("Transmuted Spell", "Quickened Spell"), "already")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, ren2, subclass="Draconic Sorcery", prepared=REN_6, replace_metamagic=swap)


def test_invocation_choices(srd, akira, akira3):
    assert akira.invocations == ("pact-of-the-blade",) and akira.pact_weapon == "Katana"
    assert set(akira3.invocations) == {"pact-of-the-blade", "agonizing-blast:eldritch-blast", "fiendish-vigor"}
    assert invocation_names(akira3) == ["Pact of the Blade", "Agonizing Blast (Eldritch Blast)", "Fiendish Vigor"]
    assert has_invocation(akira3, "agonizing-blast", "eldritch-blast")
    assert not has_invocation(akira3, "agonizing-blast", "chill-touch") and has_invocation(akira3, "fiendish-vigor")


@pytest.mark.parametrize("kwargs, match", [
    ({"invocations": ["Devil's Sight"]}, "level 2"),
    ({"invocations": ["Pact of the Blade"], "pact_weapon": "Nodachi"}, "carr"),
    ({"invocations": ["Pact of the Blade"]}, "pact weapon"),
    ({"invocations": ["Pact of the Blade"], "pact_weapon": "Katana", "pact_damage": "fire"}, "Necrotic"),
    ({"invocations": ["Pact of the Tome"], "tome_cantrips": ["Light"], "tome_rituals": ["Detect Magic"]},
     "3 cantrips"),
    ({"invocations": ["Pact of the Tome"], "tome_cantrips": ["Light", "Guidance", "Fire Bolt"],
      "tome_rituals": ["Detect Magic", "Magic Missile"]}, "Ritual"),
    ({"invocations": ["Lessons of the First Ones"]}, "Invocation"),
    ({"invocations": []}, "1 Eldritch Invocation"),
    ({"invocations": ["Armor of Shadows"], "pact_weapon": "Katana"}, "Pact of the Blade"),
])
def test_invocation_prerequisites_at_1(srd, akira_base, kwargs, match):
    with pytest.raises(CreationError, match=match):
        choose_class_options(srd, akira_base, **kwargs)


def test_invocation_prerequisites(srd, akira):
    for picks, match in [(["Agonizing Blast: Light", "Fiendish Vigor"], "Light"),
                         (["Agonizing Blast: Fire Bolt", "Fiendish Vigor"], "know"),
                         (["Agonizing Blast", "Fiendish Vigor"], "cantrip"),
                         (["Repelling Blast: Chill Touch", "Pact of the Blade"], "already"),
                         (["Fiendish Vigor"], "2"),
                         (["Fiendish Vigor", "Fiendish Vigor"], "already|twice")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, akira, invocations=picks, prepared=AKIRA_3)
    both = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Agonizing Blast: Chill Touch"],
                    prepared=AKIRA_3)
    assert len(both.invocations) == 3


def test_invocation_swap(srd, akira3, akira):
    two = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3)
    swapped = level_up(srd, two, subclass="Fiend Patron", prepared=AKIRA_4,
                       replace_invocation=("Fiendish Vigor", "Devil's Sight"))
    assert "devils-sight" in swapped.invocations and "fiendish-vigor" not in swapped.invocations
    with pytest.raises(CreationError, match="doesn't have"):
        level_up(srd, two, subclass="Fiend Patron", prepared=AKIRA_4, replace_invocation=("Eldritch Mind", "Devil's Sight"))


def test_tome_spells(srd, akira_base):
    t = choose_class_options(srd, akira_base, invocations=["Pact of the Tome"],
                             tome_cantrips=["Light", "Guidance", "Sacred Flame"],
                             tome_rituals=["Detect Magic", "Find Familiar"])
    assert {"light", "guidance", "sacred-flame", "detect-magic", "find-familiar"} == set(t.tome_spells)
    assert {"light", "detect-magic", "find-familiar"} <= set(always_prepared(srd, t))


def test_metamagic_and_invocations_only_for_their_class(srd, hana, akira):
    with pytest.raises(CreationError, match="Metamagic"):
        level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3,
                 metamagic=["Quickened Spell", "Careful Spell"])
