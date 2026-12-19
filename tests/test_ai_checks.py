import random

import pytest

from isekai_dm.ai.checks import CHECK_TOOL, resolve_check
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.rules.resolve import ability_check, saving_throw
from isekai_dm.srd import load_srd


@pytest.fixture(scope="module")
def srd():
    return load_srd()


@pytest.fixture(scope="module")
def party(srd):
    kaito, mira = build_pregen(srd, "kaito"), build_pregen(srd, "mira")
    return {"kaito": (kaito, True), "mira": (mira, False)}


def _call(**kw):
    base = {"character": "Kaito", "kind": "save", "ability": "dex", "skill": None, "dc": 12, "reason": "trapdoor"}
    return {**base, **kw}


def test_tool_schema_is_strict():
    assert CHECK_TOOL["name"] == "request_check" and CHECK_TOOL["strict"] is True
    schema = CHECK_TOOL["input_schema"]
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])
    assert schema["properties"]["skill"]["type"] == ["string", "null"]
    assert schema["properties"]["ability"]["enum"] == ["str", "dex", "con", "int", "wis", "cha"]


def test_a_save_rolls_like_the_engine(srd, party):
    out = resolve_check(srd, party, _call(), random.Random(7))
    expected = saving_throw(party["kaito"][0], "dex", dc=12, rng=random.Random(7))
    assert not out.is_error
    d20 = expected.roll.total
    verdict = "Success!" if expected.success else "Failure."
    assert out.line == f"🎲 Kaito · Dexterity save: {d20} + {expected.bonus} = {expected.total} vs DC 12. {verdict}"
    word = "success" if expected.success else "failure"
    assert out.result == f"Kaito rolled {expected.total} against DC 12 on a Dexterity save: {word}."


def test_a_skill_check_uses_the_skill(srd, party):
    out = resolve_check(srd, party, _call(kind="check", skill="Stealth", dc=15), random.Random(3))
    expected = ability_check(srd, party["kaito"][0], "dex", dc=15, rng=random.Random(3), skill="Stealth")
    assert out.line.startswith("🎲 Kaito · Stealth (Dexterity) check: ")
    assert f"= {expected.total} vs DC 15." in out.line


def test_names_match_case_insensitively(srd, party):
    assert not resolve_check(srd, party, _call(character=" kAITO "), random.Random(1)).is_error


@pytest.mark.parametrize(("call", "reason"), [
    (_call(character="Goro"), "Goro is not in this party"),
    (_call(character="Mira"), "Mira is away"),
    (_call(dc=4), "DC must be between 5 and 30"),
    (_call(dc=31), "DC must be between 5 and 30"),
    (_call(kind="check", skill="Sneakery"), "No skill named 'Sneakery'"),
    (_call(kind="check", skill="Athletics"), "Athletics uses Strength, not Dexterity"),
    (_call(kind="save", skill="Stealth"), "A saving throw has no skill"),
    (_call(ability="luck"), "'luck' is not an ability"),
    (_call(kind="attack"), "kind must be check or save"),
])
def test_refusals_roll_nothing(srd, party, call, reason):
    rng = random.Random(5)
    state = rng.getstate()
    out = resolve_check(srd, party, call, rng)
    assert out.is_error and out.line is None and reason in out.result
    assert rng.getstate() == state


def test_missing_fields_are_refused(srd, party):
    out = resolve_check(srd, party, {"character": "Kaito"}, random.Random(1))
    assert out.is_error and "missing" in out.result
