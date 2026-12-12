import pytest

from isekai_dm.rules.character import build_character
from isekai_dm.srd import load_srd


@pytest.fixture
def srd():
    return load_srd()


@pytest.fixture
def kaito(srd):
    return build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Katana", "Kunai"),
    )


@pytest.fixture
def mira(srd):
    return build_character(
        srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )


@pytest.fixture
def rin(srd):
    return build_character(
        srd, name="Rin", class_name="Wizard", species_name="Elf", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
        background_increase={"int": 2, "con": 1}, class_skills=["Investigation", "Medicine"],
    )


@pytest.fixture
def sora(srd):
    return build_character(
        srd, name="Sora", class_name="Cleric", species_name="Human", background_name="Acolyte",
        scores={"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12},
        background_increase={"wis": 2, "cha": 1}, class_skills=["Medicine", "Persuasion"],
        armor="chain-shirt", shield=True,
    )
