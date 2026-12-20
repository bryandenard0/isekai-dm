from isekai_dm.ai.void_ai import goddess_rules, question_request


def test_question_request():
    r = question_request(model="claude-haiku-5-5", step_text="Pick a class.", question="What's a Bard?")
    assert r.model == "claude-haiku-5-5" and r.max_tokens == 400 and r.effort == "low" and not r.tools
    assert r.output_schema is None
    text = r.messages[0]["content"]
    assert "Pick a class." in text and "What's a Bard?" in text
    assert "Explain the 2024 rules only as the step text and the SRD say; if you are unsure, say so." in \
        r.system[0]["text"]


def test_rules_carry_the_content_lines():
    rules = goddess_rules()
    assert "Romance can be implied, never explicit." in rules and "No real people." in rules


def test_draft_schema_is_strict():
    from isekai_dm.ai.void_ai import DRAFT_SCHEMA
    assert DRAFT_SCHEMA["additionalProperties"] is False
    assert DRAFT_SCHEMA["required"] == ["backstory", "goal", "unfinished"]


def test_draft_request_carries_the_answers_and_origin():
    from isekai_dm.ai.void_ai import DRAFT_SCHEMA, draft_request
    r = draft_request(model="claude-haiku-5-5", answers=["A clerk.", "A truck.", "My brother."], cls="Rogue",
                      background="Criminal", species="Human")
    text = r.messages[0]["content"]
    assert "A Human Rogue with the Criminal background." in text
    assert all(a in text for a in ("A clerk.", "A truck.", "My brother."))
    assert r.output_schema == DRAFT_SCHEMA and r.max_tokens == 1000 and r.effort == "low"
    assert "Romance can be implied, never explicit." in r.system[0]["text"]


def test_validate_draft_trims_to_the_limits():
    import pytest

    from isekai_dm.ai.void_ai import DraftError, offline_draft, validate_draft
    long = "One sentence here. " * 30
    d = validate_draft({"backstory": long, "goal": "Find him.", "unfinished": "A call. " * 20})
    assert len(d["backstory"].split()) <= 80 and d["backstory"].endswith(".")
    assert len(d["unfinished"].split()) <= 25 and d["goal"] == "Find him."
    with pytest.raises(DraftError):
        validate_draft({"backstory": "x", "goal": ""})
    # Each answer keeps its own place: old life and death make the backstory, the longing is the goal.
    assert offline_draft(["A clerk.", "A truck.", "My brother."]) == {
        "backstory": "A clerk. Death: A truck.", "goal": "My brother.", "unfinished": ""}
    assert offline_draft(["Graphic Designer", "Car Accident", "To find love"]) == {
        "backstory": "Graphic Designer. Death: Car Accident.", "goal": "To find love", "unfinished": ""}
