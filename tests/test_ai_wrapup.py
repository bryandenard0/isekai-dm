import pytest

from isekai_dm.ai.wrapup import (
    FACT_KINDS,
    MAX_FACTS,
    WRAPUP_SCHEMA,
    WrapupError,
    validate,
    wrapup_request,
    wrapup_rules,
)
from isekai_dm.bot.bible import KINDS


def _walk(schema):
    yield schema
    for sub in schema.get("properties", {}).values():
        yield from _walk(sub)
    if "items" in schema:
        yield from _walk(schema["items"])


def test_schema_is_strict():
    for node in _walk(WRAPUP_SCHEMA):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert sorted(node["required"]) == sorted(node["properties"])
    kind = WRAPUP_SCHEMA["properties"]["facts"]["items"]["properties"]["kind"]
    assert kind["enum"] == list(FACT_KINDS) and FACT_KINDS == KINDS


def test_request_shape():
    req = wrapup_request(model="claude-haiku-5-5", log=["Kaito: I open it.", "DM: Fog."], players=["Kaito", "Mira"],
                         journals={"Kaito": "Kaito arrived in the rain."}, existing=["The Ferryman"])
    assert (req.model, req.effort, req.max_tokens, req.tools) == ("claude-haiku-5-5", "low", 3000, [])
    assert req.output_schema == WRAPUP_SCHEMA
    text = req.messages[0]["content"]
    for needle in ("Kaito: I open it.", "DM: Fog.", "Kaito arrived in the rain.", "Mira: (no journal yet)",
                   "The Ferryman"):
        assert needle in text
    assert req.system[0]["text"] == wrapup_rules()


def test_rules_carry_the_content_line():
    rules = wrapup_rules()
    assert "Romance can be implied, never explicit." in rules and "120 words" in rules


def _raw(**kw):
    base = {"summary": "The party found the storehouse.",
            "journals": [{"character": "kaito", "journal": "Kaito fell through a floor and lived."}],
            "facts": [{"kind": "place", "name": "Lantern Quay", "text": "Foggy storehouses."}],
            "spotlight": []}
    return {**base, **kw}


def test_validate_keeps_good_output():
    w = validate(_raw(), ["Kaito", "Mira"])
    assert w.summary == "The party found the storehouse."
    assert w.journals == {"Kaito": "Kaito fell through a floor and lived."}
    assert w.facts == [("place", "Lantern Quay", "Foggy storehouses.")]


def test_validate_trims_and_filters():
    long = "One sentence here. " * 40          # 120 words, then more
    raw = _raw(summary=long + "Tail without end",
               journals=[{"character": "Goro", "journal": "Not here."},
                         {"character": "Mira", "journal": "word " * 300}],
               facts=[{"kind": "monster", "name": "X", "text": "y"},
                      {"kind": "person", "name": "N" * 61, "text": "too long a name"},
                      {"kind": "event", "name": "  ", "text": "no name"}]
               + [{"kind": "event", "name": f"E{i}", "text": "Happened."} for i in range(10)])
    w = validate(raw, ["Kaito", "Mira"])
    assert len(w.summary.split()) <= 120 and w.summary.endswith("here.")
    assert list(w.journals) == ["Mira"] and len(w.journals["Mira"].split()) <= 250
    assert [f[1] for f in w.facts] == [f"E{i}" for i in range(MAX_FACTS)]


@pytest.mark.parametrize("raw", [None, [], {"summary": "x"}, _raw(summary=3), _raw(journals="x"), _raw(facts=[3]),
                                 _raw(journals=[{"character": "Kaito"}])])
def test_validate_rejects_bad_shapes(raw):
    with pytest.raises(WrapupError):
        validate(raw, ["Kaito"])


def test_spotlight_is_in_the_schema_and_validated():
    assert WRAPUP_SCHEMA["properties"]["spotlight"] == {"type": "array", "items": {"type": "string"}}
    assert "spotlight" in WRAPUP_SCHEMA["required"]
    w = validate(_raw(spotlight=["kaito", "Goro", "KAITO", "Mira"]), ["Kaito", "Mira"])
    assert w.spotlight == ["Kaito", "Mira"]
    assert validate(_raw(), ["Kaito"]).spotlight == []
    with pytest.raises(WrapupError):
        validate(_raw(spotlight="Kaito"), ["Kaito"])
    assert "spotlight" in wrapup_rules()
