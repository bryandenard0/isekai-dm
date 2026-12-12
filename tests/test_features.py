import json
from dataclasses import replace

import pytest

from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import (
    FIGHTING_STYLES,
    choose_class_options,
    feature_indexes,
    has_feature,
    mastery_count,
    mastery_of,
)


def test_fixtures_build(goro, aria, fen, lin):
    assert (goro.max_hp, aria.class_index, fen.class_index, lin.class_index) == (14, "paladin", "ranger", "monk")


def test_level_1_choices(srd, kaito):
    k = choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "shortbow"])
    assert k.expertise == frozenset({"stealth", "perception"}) and k.weapon_masteries == ("dagger", "shortbow")


def test_fighter_needs_style_and_three_masteries(srd, mira):
    with pytest.raises(CreationError, match="fighting style"):
        choose_class_options(srd, mira, weapon_masteries=["Katana", "greatsword", "longbow"])
    with pytest.raises(CreationError, match="3 weapon masteries"):
        choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana"])
    m = choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana", "greatsword", "longbow"])
    assert m.fighting_style == "defense" and FIGHTING_STYLES == (
        "archery", "defense", "great-weapon-fighting", "two-weapon-fighting")


def test_wrong_choices(srd, kaito, goro):
    with pytest.raises(CreationError, match="Athletics"):
        choose_class_options(srd, kaito, expertise=["Athletics", "Stealth"], weapon_masteries=["Kunai", "shortbow"])
    with pytest.raises(CreationError, match="fighting style"):
        choose_class_options(srd, goro, fighting_style="defense", weapon_masteries=["Nodachi", "Handaxe"])
    with pytest.raises(CreationError, match="proficient"):
        choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Nodachi", "Kunai"])
    with pytest.raises(CreationError, match="2 skills"):
        choose_class_options(srd, kaito, expertise=["Stealth"], weapon_masteries=["Kunai", "shortbow"])
    with pytest.raises(CreationError, match="twice"):
        choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "dagger"])
    with pytest.raises(CreationError, match="isn't a fighting style"):
        choose_class_options(srd, replace(goro, class_index="fighter"), fighting_style="Dueling",
                             weapon_masteries=["Nodachi", "Handaxe", "longbow"])


def test_monk_has_no_level_1_choices(srd, lin):
    assert choose_class_options(srd, lin) == lin
    with pytest.raises(CreationError, match="weapon masteries"):
        choose_class_options(srd, lin, weapon_masteries=["quarterstaff"])


def test_mastery_counts(srd, goro, mira, kaito, aria, fen, lin):
    assert [mastery_count(srd, c) for c in (goro, mira, kaito, aria, fen, lin)] == [2, 3, 2, 2, 2, 0]


def test_mastery_of_reskin(srd):
    assert (mastery_of(srd, "Katana"), mastery_of(srd, "Nodachi"), mastery_of(srd, "kunai")) == ("sap", "graze", "nick")


def test_feature_indexes_follow_level(srd, kaito):
    assert "rogue-sneak-attack" in feature_indexes(srd, kaito)
    assert "rogue-cunning-action" not in feature_indexes(srd, kaito)
    k3 = replace(kaito, level=3, subclass="thief")
    assert "thief-fast-hands" in feature_indexes(srd, k3) and has_feature(srd, k3, "rogue-steady-aim")


def test_round_trip_and_old_saves(srd, kaito):
    k = replace(choose_class_options(srd, kaito, expertise=["Stealth", "Perception"],
                                     weapon_masteries=["Kunai", "shortbow"]),
                level=3, subclass="thief", resources_spent={"rage": 1})
    assert Character.from_dict(json.loads(json.dumps(k.to_dict()))) == k
    old = kaito.to_dict()
    for key in ("subclass", "fighting_style", "expertise", "weapon_masteries", "hunters_prey", "resources_spent"):
        old.pop(key)
    assert Character.from_dict(old) == kaito
