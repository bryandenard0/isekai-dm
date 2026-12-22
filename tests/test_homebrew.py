"""The two classes that aren't in the SRD: their data, their licence and their own words (Plan 11b)."""
import json
import re
import tomllib
from importlib.resources import files
from pathlib import Path

import pytest

from isekai_dm.bot.core import CREDITS
from isekai_dm.rules.character import build_character
from isekai_dm.srd import load_srd

SRD = load_srd()
ROOT = Path(__file__).parent.parent
HOMEBREW = ROOT / "src/isekai_dm/homebrew"
DOCUMENTS = ("1022388365-The-Pugilist-Class-2024.txt", "572234506-Iaijutsu-Practioner.txt")
FILES = ("classes", "levels", "subclasses", "features", "equipment", "companions")


def records():
    return [r for name in FILES for r in json.loads((HOMEBREW / f"{name}.json").read_text(encoding="utf-8"))]


def described():
    """(where, text) for every line a player can read in the homebrew data."""
    for r in records():
        for key in ("description", "summary"):
            if key in r:
                yield r["index"], r[key]
        for choice in r.get("starting_equipment_options", []):
            yield r["index"], choice["desc"]


def skills(cls):
    return {o["item"]["index"].removeprefix("skill-") for o in cls["proficiency_choices"][0]["from"]["options"]}


def test_the_pugilist():
    p = SRD.cls("Pugilist")
    assert p["hit_die"] == 10 and [s["index"] for s in p["saving_throws"]] == ["str", "con"]
    assert p["proficiency_choices"][0]["choose"] == 2
    assert skills(p) == {"acrobatics", "athletics", "deception", "intimidation", "perception", "sleight-of-hand",
                         "stealth"}
    assert {x["index"] for x in p["proficiencies"]} >= {"simple-weapons", "improvised-weapons", "light-armor"}


def test_the_iaijutsu_practitioner():
    i = SRD.cls("Iaijutsu Practitioner")
    assert i["hit_die"] == 10 and [s["index"] for s in i["saving_throws"]] == ["dex", "cha"]
    assert i["proficiency_choices"][0]["choose"] == 3
    assert skills(i) == {"acrobatics", "animal-handling", "athletics", "history", "insight", "persuasion",
                         "perception", "sleight-of-hand", "survival"}
    trained = {x["index"] for x in i["proficiencies"]}
    assert trained >= {"iai-blades", "improvised-weapons", "light-armor", "medium-armor"}
    assert not trained & {"simple-weapons", "martial-weapons"}


@pytest.mark.parametrize("level, die, moxie, gains", [
    (1, 8, 0, ["Fisticuffs", "Iron Chin"]),
    (2, 8, 2, ["Moxie", "Bloodied But Unbowed", "Swagger Streak"]),
    (3, 8, 2, ["Heavy Hitter", "Pugilist Subclass"]),
    (4, 8, 3, ["Ability Score Improvement", "Dig Deep"]),
    (5, 10, 3, ["Extra Attack", "Haymaker"])])
def test_the_pugilist_table(level, die, moxie, gains):
    row = SRD.level("pugilist", level)
    assert row["class_specific"] == {"fist_die": die, "moxie": moxie}
    assert [f["name"] for f in row["features"]] == gains
    assert row["prof_bonus"] == (3 if level == 5 else 2)


@pytest.mark.parametrize("level, die, times, gains", [
    (1, 6, 1, ["Iai Blade", "The Draw"]),
    (2, 6, 1, ["Breathing Technique"]),
    (3, 6, 1, ["Iaijutsu Practitioner Subclass", "Weapon Refinement (comes with treasure)"]),
    (4, 6, 1, ["Ability Score Improvement"]),
    (5, 8, 2, ["Quick Hands"])])
def test_the_iaijutsu_table(level, die, times, gains):
    row = SRD.level("iaijutsu-practitioner", level)
    assert row["class_specific"] == {"blade_die": die, "draw_multiplier": times}
    assert [f["name"] for f in row["features"]] == gains


def test_the_subclasses():
    mine = {c: [s["name"] for s in SRD.subclasses() if s["class"]["index"] == c]
            for c in ("pugilist", "iaijutsu-practitioner")}
    assert mine == {"pugilist": ["Sweet Science", "Squared Circle", "Street Saint", "Piss and Vinegar",
                                 "Hand of Dread", "Dog and Hound"],
                    "iaijutsu-practitioner": ["School of Resilience", "School of Patience", "School of Persistence",
                                              "School of Silence"]}


def test_every_feature_listed_has_a_record():
    for row in SRD.levels():
        if row.get("source") == "homebrew":
            for f in row["features"]:
                assert SRD.feature(f["index"])["description"], f["index"]


def test_only_a_practitioner_is_trained_with_the_iai_blade(fighter1):
    from isekai_dm.rules.resolve import _is_proficient
    blade = SRD.equipment("Iai Blade")
    assert blade["damage"]["damage_dice"] == "1d6" and [p["index"] for p in blade["properties"]] == ["finesse"]
    assert not _is_proficient(fighter1, blade)
    me = build_character(SRD, name="Kaede", class_name="Iaijutsu Practitioner", species_name="Human",
                         background_name="Criminal", scores={"str": 8, "dex": 15, "con": 13, "int": 10, "wis": 12, "cha": 14},
                         background_increase={"dex": 2, "con": 1}, class_skills=["Acrobatics", "Insight", "Persuasion"],
                         armor="leather-armor", weapons=("Iai Blade",))
    assert _is_proficient(me, blade) and _is_proficient(me, SRD.equipment("Improvised Weapon"))
    assert not _is_proficient(me, SRD.equipment("longsword"))
    assert "iai-blades" not in {p["index"] for p in SRD.cls("rogue")["proficiencies"]}


def test_homebrew_is_marked_and_the_srd_is_untouched():
    data = ROOT / "src/isekai_dm/srd/data"
    for table, name in ((SRD._levels, "Levels"), (SRD._subclasses, "Subclasses"), (SRD._features, "Features")):
        theirs = json.loads((data / f"5e-SRD-{name}.json").read_text(encoding="utf-8"))
        assert [r for r in table.records if r.get("source") != "homebrew"] == theirs
    assert all(r["source"] == "homebrew" for r in records())
    assert "homebrew" not in "".join(p.read_text(encoding="utf-8") for p in data.glob("*.json"))


def test_descriptions_are_short():
    lines = list(described())
    assert len(lines) > 30
    assert not [(i, len(t)) for i, t in lines if len(t) > 200]


def words(text):
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"[-\s]+", " ", text.lower())).split()


def shared_run(text, source, length=8):
    """The first run of `length` words that `text` and `source` share."""
    mine, theirs = words(text), f" {' '.join(words(source))} "
    runs = (" ".join(mine[i:i + length]) for i in range(len(mine) - length + 1))
    return next((run for run in runs if f" {run} " in theirs), None)


@pytest.mark.parametrize("document", DOCUMENTS)
def test_no_description_is_copied(document):
    """Local only: the documents are never committed, so on CI there is nothing to compare with."""
    path = ROOT / document
    if not path.exists():
        pytest.skip("the source document isn't here")
    source = path.read_text(encoding="utf-8", errors="replace")
    assert shared_run(" ".join(words(source)[200:212]), source)       # the check can find a copy
    assert not [(i, run) for i, t in described() if (run := shared_run(t, source))]


def test_the_licence_ships_with_the_package():
    text = (files("isekai_dm") / "homebrew" / "OGL-1.0a.txt").read_text(encoding="utf-8")
    assert "OPEN GAME LICENSE Version 1.0a" in text and "15. COPYRIGHT NOTICE" in text
    assert "Copyright 2014 Sterling Vermin Adventuring Co." in text
    source = (files("isekai_dm") / "homebrew" / "SOURCE.md").read_text(encoding="utf-8")
    assert "StevTheRenegade" in source and "Quel" in source and "Open Game Content" in source
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/isekai_dm"]


def test_credits_name_both_sources():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for text in (CREDITS, readme):
        for name in ("Sterling Vermin Adventuring Co.", "Open Game License", "StevTheRenegade", "Quel"):
            assert name in text, name
    assert len(CREDITS) < 2000


def test_credits_links_open_no_previews():
    import re
    assert re.findall(r"https?://", CREDITS) and not re.findall(r"(?<!<)https?://", CREDITS)   # <link>: no preview
