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
