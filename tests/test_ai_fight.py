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
