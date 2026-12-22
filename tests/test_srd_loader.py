import pytest

from isekai_dm.srd import SrdLookupError, load_srd

HIT_DICE = {"barbarian": 12, "bard": 8, "cleric": 8, "druid": 8, "fighter": 10, "monk": 8,
            "paladin": 10, "ranger": 10, "rogue": 8, "sorcerer": 6, "warlock": 8, "wizard": 6}


def test_all_twelve_classes_with_hit_dice():
    srd = load_srd()
    assert {c["index"]: c["hit_die"] for c in srd.classes() if c.get("source") != "homebrew"} == HIT_DICE


def test_fourteen_classes_in_all():
    assert {c["index"] for c in load_srd().classes()} == {*HIT_DICE, "pugilist", "iaijutsu-practitioner"}


def test_rogue_saves_and_skill_choice():
    rogue = load_srd().cls("rogue")
    assert [s["index"] for s in rogue["saving_throws"]] == ["dex", "int"]
    assert rogue["proficiency_choices"][0]["choose"] == 4


def test_four_backgrounds_with_abilities():
    srd = load_srd()
    assert [a["index"] for a in srd.background("criminal")["ability_scores"]] == ["dex", "con", "int"]
    assert {srd.background(b)["index"] for b in ["Acolyte", "Criminal", "Sage", "Soldier"]} == {
        "acolyte", "criminal", "sage", "soldier"}


def test_species_speed():
    assert load_srd().species("Goliath")["speed"] == 35


def test_lookup_ignores_case_and_spaces():
    srd = load_srd()
    assert srd.cls("  Rogue ")["index"] == "rogue"
    assert srd.skill("Sleight of Hand")["index"] == "sleight-of-hand"


def test_unknown_name_suggests_closest():
    with pytest.raises(SrdLookupError) as e:
        load_srd().cls("rouge")
    assert "rogue" in str(e.value)


def test_level_table():
    assert load_srd().level("rogue", 1)["class_specific"]["sneak_attack"] == {"dice_count": 1, "dice_value": 6}
