import json

from isekai_dm.ai.prompt import (
    MemberView,
    build_request,
    log_lines,
    party_lines,
    turn_text,
)
from isekai_dm.bot.store import LogEntry

TOOLS = [{"name": "request_check", "description": "Ask for a check.", "input_schema": {"type": "object"}}]


def _request(log, batch, opening=False):
    return build_request(model="claude-sonnet-5-5", max_tokens=1500, effort="low", rules="RULES", primer="PRIMER",
                         tools=TOOLS, party=["Kaito: Rogue 1, HP 10/10"], log=log, batch=batch, opening=opening)


def _prefix(req):
    return json.dumps({"tools": req.tools, "system": req.system}, sort_keys=True)


def test_order_tools_rules_then_cached_primer_then_one_user_turn():
    req = _request([], ["Kaito: I open the door."])
    assert req.tools == TOOLS
    assert req.system[0] == {"type": "text", "text": "RULES"}
    assert req.system[1]["text"].endswith("PRIMER") and req.system[1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in req.system[0]
    assert [m["role"] for m in req.messages] == ["user"]
    assert (req.model, req.max_tokens, req.effort) == ("claude-sonnet-5-5", 1500, "low")


def test_the_cached_prefix_is_byte_identical_across_turns():
    a = _request(["DM: The gate creaks."], ["Kaito: I listen."])
    b = _request(["DM: Rain.", "Mira: Hello?"], ["Mira: I wave.", "Kaito: Quiet!"], opening=False)
    assert _prefix(a) == _prefix(b)
    assert a.messages != b.messages


def test_no_clock_or_ids_in_the_prompt():
    text = json.dumps(_request(["DM: x"], ["Kaito: y"]).__dict__)
    for word in ("2026", "2027", "UTC", "<@", "session_id"):
        assert word not in text


def test_turn_text_sections():
    text = turn_text(["Kaito: Rogue 1, HP 10/10"], ["DM: The gate creaks."], ["Kaito: I listen."])
    assert text.index("## The party") < text.index("## The story so far") < text.index("## New messages")
    assert "Answer the new messages." in text
    assert "(nothing yet: this is the first scene)" in turn_text(["Kaito"], [], ["Kaito: hi"])


def test_opening_turn_asks_for_a_scene():
    text = turn_text(["Kaito: Rogue 1, HP 10/10"], [], [], opening=True)
    assert "## New messages" not in text and "Open the session with a scene" in text


def test_party_lines_mark_who_is_away():
    lines = party_lines([MemberView("Kaito", "Rogue", 1, 10, 10, True), MemberView("Mira", "Cleric", 1, 7, 11, False)])
    assert lines == ["Kaito: Rogue 1, HP 10/10", "Mira: Cleric 1, HP 7/11 (away: not in this session)"]


def test_log_lines_last_n_oldest_first():
    names = {"u1": "Kaito"}
    entries = [LogEntry(1, "session", "bot", "Session started with Kaito."), LogEntry(2, "chat", "u1", "Hi"),
               LogEntry(3, "dm", "bot", "The gate creaks."), LogEntry(4, "roll", "bot", "🎲 Kaito · Dexterity save"),
               LogEntry(5, "chat", "u9", "who?")]
    assert log_lines(entries, names, 40) == ["(Session started with Kaito.)", "Kaito: Hi", "DM: The gate creaks.",
                                             "🎲 Kaito · Dexterity save", "u9: who?"]
    assert log_lines(entries, names, 2) == ["🎲 Kaito · Dexterity save", "u9: who?"]


def test_the_bible_is_a_third_cached_block():
    req = build_request(model="m", max_tokens=1, effort="low", rules="RULES", primer="PRIMER", tools=TOOLS,
                        party=[], log=[], batch=[], bible="# World bible\n\n- Aya: Guide.")
    assert len(req.system) == 3
    assert req.system[2] == {"type": "text", "text": "# World bible\n\n- Aya: Guide.",
                             "cache_control": {"type": "ephemeral"}}
    assert "cache_control" in req.system[1]
    assert len(_request([], ["Kaito: hi"]).system) == 2          # no bible yet: no third block


def test_threads_and_nudges_in_the_turn():
    kaito = MemberView("Kaito", "Rogue", 1, 10, 10, True, ("A clerk.", "Be remembered.", ""))
    lines = party_lines([kaito])
    assert lines == ["Kaito: Rogue 1, HP 10/10", "  Old life: A clerk.", "  Goal: Be remembered."]
    text = turn_text(lines, ["DM: Fog."], ["Kaito: hi"], spotlight="SPOT", lesson="LESSON")
    assert text.index("## The party") < text.index("## Spotlight\nSPOT") < \
        text.index("## Lessons still to learn\nLESSON") < text.index("## The story so far")
    plain = turn_text(lines, [], ["Kaito: hi"])
    assert "## Spotlight" not in plain and "## Lessons" not in plain
