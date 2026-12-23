from isekai_dm.ai.fight_ai import FIGHT_TOOL
from isekai_dm.ai.primer import dm_rules


def _strict(schema):
    if schema.get("type") == "object":
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        for sub in schema["properties"].values():
            _strict(sub)
    if schema.get("type") == "array":
        _strict(schema["items"])


def test_the_fight_tool_is_strict():
    assert FIGHT_TOOL["strict"] is True
    _strict(FIGHT_TOOL["input_schema"])


def test_the_rules_say_when_to_start_a_fight():
    rules = dm_rules()
    assert "## Fights" in rules and "call start_fight" in rules and "plays the enemies" in rules


def test_the_dm_knows_who_casts():
    from isekai_dm.bot.fights import cr_cap
    from isekai_dm.srd import load_srd
    said = FIGHT_TOOL["description"]
    fits = {"Priest Acolyte": 1, "Sprite": 1, "Dust Mephit": 2, "Dryad": 4, "Imp": 4, "Quasit": 4,
            "Cultist Fanatic": 5, "Druid": 5, "Priest": 5}
    for name, level in fits.items():
        cr = load_srd().monster(name)["challenge_rating"]
        assert name in said and level == next(n for n in range(1, 6) if cr <= cr_cap(n)), name
    for spell in ("Hold Person", "Entangle", "Sleep", "Spirit Guardians", "Command", "Bless"):
        assert spell not in said


def test_the_rules_know_the_new_words():
    from isekai_dm.ai.fight_ai import ACTION_RULES
    assert "to wake them" in ACTION_RULES and "out of vines" in ACTION_RULES and "strikes again" in ACTION_RULES
