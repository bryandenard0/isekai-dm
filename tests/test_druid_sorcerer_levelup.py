from dataclasses import replace

import pytest
from helpers import HANA_5, HANA_6, HANA_FORMS, REN_6

from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import choose_class_options, max_uses, spend, uses_left
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.resolve import ability_check
from isekai_dm.rules.rest import short_rest
from isekai_dm.rules.spellcasting import always_prepared

NEEDS_METAMAGIC = pytest.mark.xfail(strict=True, reason="metamagic keyword arrives in Task 2")


def test_primal_order(srd, hana, hana_base):
    assert hana.order == "magician" and len(hana.cantrips) == 3
    parts = ability_check(srd, hana, "int", skill="Nature", dc=10, rng=FixedRng([10])).parts
    assert ("Magician", 3) in parts
    assert ("Magician", 3) not in ability_check(srd, hana, "int", skill="History", dc=10, rng=FixedRng([10])).parts
    warden = choose_class_options(srd, hana_base, order="Warden")
    assert "martial-weapons" in warden.weapon_proficiencies
    with pytest.raises(CreationError, match="Primal Order"):
        choose_class_options(srd, hana_base, order="Protector")


def test_wild_forms_at_druid_2(srd, hana, hana2):
    assert hana2.wild_forms == ("wolf", "rat", "riding-horse", "spider")
    for forms, match in [(["Wolf", "Rat", "Spider"], "4"), (["Wolf", "Rat", "Spider", "Wolf"], "twice"),
                         (["Wolf", "Rat", "Spider", "Owl"], "Fly"), (["Wolf", "Rat", "Spider", "Brown Bear"], "Challenge"),
                         (["Wolf", "Rat", "Spider", "Goblin Warrior"], "Beast"),
                         (["Wolf", "Rat", "Spider", "Wolff"], "Wolff")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, hana, wild_forms=forms, prepared=HANA_5)
    with pytest.raises(CreationError, match="Wild Shape"):
        level_up(srd, hana, prepared=HANA_5)


def test_wild_forms_only_for_druid_2(srd, hana2, mei1):
    with pytest.raises(CreationError, match="Wild Shape"):
        level_up(srd, hana2, subclass="Circle of the Land", land="arid", prepared=HANA_6, wild_forms=HANA_FORMS)


def test_circle_of_the_land(srd, hana2, hana3):
    assert hana3.land == "arid"
    assert {"blur", "burning-hands", "fire-bolt"} <= set(always_prepared(srd, hana3))
    assert "fire-bolt" not in always_prepared(srd, hana2)
    for land in (None, "swamp"):
        with pytest.raises(CreationError, match="land"):
            level_up(srd, hana2, subclass="Circle of the Land", land=land, prepared=HANA_6)


@NEEDS_METAMAGIC
def test_land_only_for_the_circle(srd, ren2):
    with pytest.raises(CreationError, match="land"):
        level_up(srd, ren2, subclass="Draconic Sorcery", land="arid", prepared=REN_6)


@NEEDS_METAMAGIC
def test_draconic_resilience(srd, ren2, ren3):
    assert ren3.max_hp == ren2.max_hp + 5 + 3 and ren3.current_hp == ren3.max_hp
    assert armor_class(srd, ren3) == 10 + 2 + 3
    assert armor_class(srd, replace(ren3, shield=True)) == 10 + 2 + 3 + 2
    assert {"alter-self", "chromatic-orb", "command", "dragons-breath"} <= set(always_prepared(srd, ren3))


def test_new_resources(srd, hana, hana3, ren):
    assert "wild-shape" not in max_uses(srd, hana) and max_uses(srd, hana3)["wild-shape"] == 2
    assert max_uses(srd, ren) == {"innate-sorcery": 2}
    spent = spend(srd, spend(srd, hana3, "wild-shape"), "wild-shape")
    assert uses_left(srd, short_rest(srd, spent, dice=0, rng=FixedRng([])).character)["wild-shape"] == 1


@NEEDS_METAMAGIC
def test_sorcery_points(srd, ren2, ren3):
    assert max_uses(srd, ren2)["sorcery-points"] == 2 and max_uses(srd, ren3)["sorcery-points"] == 3


def test_old_save_loads_without_new_fields(srd, mira, hana3):
    data = mira.to_dict()
    for key in ("wild_forms", "land", "metamagic", "invocations", "pact_weapon", "pact_damage", "tome_spells",
                "familiar", "familiar_source", "created_slots"):
        data.pop(key, None)
    assert Character.from_dict(data) == mira
    assert Character.from_dict(hana3.to_dict()) == hana3
    assert Character.from_dict(replace(hana3, created_slots={1: 1}).to_dict()).created_slots == {1: 1}
