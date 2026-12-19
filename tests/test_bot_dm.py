import random
from datetime import UTC, datetime

import pytest

from isekai_dm.ai.client import DMClientError, ScriptedClient, Usage, text_result, tool_result
from isekai_dm.bot.admin import month_totals, record_spend
from isekai_dm.bot.config import Settings
from isekai_dm.bot.dm import (
    DM,
    LOST_TEXT,
    NARRATE_NOW,
    OVER_BUDGET_TEXT,
    OVER_CAP_TEXT,
    REFUSAL_TEXT,
    trim_to_sentence,
)
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.sessions import active_session, here, start_session
from isekai_dm.bot.store import SqliteStore
from isekai_dm.srd import load_srd

NOW = datetime(2027, 1, 10, 20, tzinfo=UTC).timestamp()
WARM = Usage(2_000, 400, 0, 15_000)     # 1 cent on Sonnet 5.5


@pytest.fixture(scope="module")
def srd():
    return load_srd()


@pytest.fixture
def world(srd):
    store = SqliteStore()
    rng = random.Random(1)
    take_pregen(srd, store, "g", "u1", "kaito", rng)
    take_pregen(srd, store, "g", "u2", "mira", rng)
    take_pregen(srd, store, "g", "u3", "goro", rng)
    create_party(store, "g", "u1", "Lanterns")
    for p in ("u2", "u3"):
        invite(store, "g", "u1", p)
        join(store, "g", p, "Lanterns")
    here(store, "g", "u2", NOW)
    start_session(store, "g", "u1", NOW)
    return store


class _Failing:
    def respond(self, request):
        raise DMClientError("APIConnectionError: down")


def _dm(srd, store, client, **settings):
    return DM(client=client, srd=srd, store=store, settings=Settings(**settings), rules="RULES", primer="PRIMER",
              clock=lambda: NOW + 60, rng=random.Random(7))


def _turn(dm, lines=("Kaito: I open the trapdoor.",)):
    return dm.turn("g", "Lanterns", list(lines), since=NOW + 30)


def test_a_plain_turn_posts_logs_and_spends(srd, world):
    client = ScriptedClient([text_result("Stale air rises from below.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert posts == ["Stale air rises from below."]
    assert world.read_log("g", "Lanterns")[-1].text == "Stale air rises from below."
    assert world.read_log("g", "Lanterns")[-1].kind == "dm"
    assert month_totals(world, "g", NOW)["ai"] == (1, 1)
    assert active_session(world, "g", "Lanterns")["tokens"] == WARM.total
    text = client.requests[0].messages[0]["content"]
    assert "Kaito: Rogue 1" in text and "Goro: " in text and "(away: not in this session)" in text
    assert "Kaito: I open the trapdoor." in text and "(Session started with" in text


def test_a_check_is_rolled_before_the_narration(srd, world):
    call = {"character": "Kaito", "kind": "save", "ability": "dex", "skill": None, "dc": 12, "reason": "trapdoor"}
    client = ScriptedClient([tool_result("The hinges shriek!", ("t1", call), usage=WARM),
                             text_result("You catch the ledge.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert posts[0] == "The hinges shriek!"
    assert posts[1].startswith("🎲 Kaito · Dexterity save: ") and "vs DC 12." in posts[1]
    assert posts[2] == "You catch the ledge."
    second = client.requests[1].messages
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert second[1]["content"][1]["type"] == "tool_use"
    result = second[2]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "t1" and not result["is_error"]
    assert "against DC 12" in result["content"]
    kinds = [e.kind for e in world.read_log("g", "Lanterns")[-3:]]
    assert kinds == ["dm", "roll", "dm"]
    assert month_totals(world, "g", NOW)["ai"] == (2, 2)


def test_two_checks_in_one_message_answer_in_one_user_turn(srd, world):
    a = {"character": "Kaito", "kind": "check", "ability": "dex", "skill": "Stealth", "dc": 12, "reason": "sneak"}
    b = {"character": "Mira", "kind": "check", "ability": "dex", "skill": "Stealth", "dc": 12, "reason": "sneak"}
    client = ScriptedClient([tool_result("", ("t1", a), ("t2", b), usage=WARM), text_result("Shadows.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert len([p for p in posts if p.startswith("🎲")]) == 2
    results = client.requests[1].messages[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]


def test_a_refused_check_goes_back_as_an_error(srd, world):
    bad = {"character": "Goro", "kind": "save", "ability": "dex", "skill": None, "dc": 12, "reason": "x"}
    client = ScriptedClient([tool_result("", ("t1", bad), usage=WARM), text_result("Goro is elsewhere.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert posts == ["Goro is elsewhere."]
    assert client.requests[1].messages[2]["content"][0]["is_error"] is True


def test_the_fifth_round_is_told_to_narrate(srd, world):
    call = {"character": "Kaito", "kind": "save", "ability": "dex", "skill": None, "dc": 12, "reason": "again"}
    script = [tool_result("", (f"t{i}", call), usage=WARM) for i in range(5)] + [text_result("Enough.", WARM)]
    client = ScriptedClient(script)
    posts = _turn(_dm(srd, world, client))
    assert len([p for p in posts if p.startswith("🎲")]) == 4 and posts[-1] == "Enough."
    last = client.requests[5].messages[-1]["content"][0]
    assert last["is_error"] and last["content"] == NARRATE_NOW


def test_over_the_monthly_cap_no_call(srd, world):
    record_spend(world, "g", "ai", 2000, "earlier", NOW)
    client = ScriptedClient([])
    assert _turn(_dm(srd, world, client)) == [OVER_CAP_TEXT]
    assert client.requests == [] and month_totals(world, "g", NOW)["ai"] == (2000, 1)


def test_over_the_session_budget_no_call(srd, world):
    client = ScriptedClient([text_result("one", WARM)])
    dm = _dm(srd, world, client, session_token_budget=WARM.total)
    assert _turn(dm) == ["one"]
    assert _turn(dm) == [OVER_BUDGET_TEXT] and len(client.requests) == 1


def test_stop_reasons(srd, world):
    client = ScriptedClient([text_result("The door opens. A voice calls out and", WARM, stop_reason="max_tokens"),
                             text_result("", WARM, stop_reason="refusal")])
    dm = _dm(srd, world, client)
    assert _turn(dm) == ["The door opens."]
    assert _turn(dm) == [REFUSAL_TEXT]


def test_a_client_error_spends_nothing(srd, world):
    assert _turn(_dm(srd, world, _Failing())) == [LOST_TEXT]
    assert month_totals(world, "g", NOW)["ai"] == (0, 0)


def test_no_session_no_turn(srd, world):
    world.delete_session("g", "Lanterns")
    client = ScriptedClient([])
    assert _turn(_dm(srd, world, client)) == []


def test_opening_turn(srd, world):
    client = ScriptedClient([text_result("Dawn over the harbor.", WARM)])
    assert _dm(srd, world, client).opening("g", "Lanterns") == ["Dawn over the harbor."]
    text = client.requests[0].messages[0]["content"]
    assert "Open the session with a scene" in text and "## New messages" not in text


def test_trim_to_sentence():
    assert trim_to_sentence("One. Two! Three and") == "One. Two!"
    assert trim_to_sentence("No stop at all") == "No stop at all…"
    assert trim_to_sentence("“Wait,” she says. Then") == "“Wait,” she says."


def test_the_dm_reads_the_world_bible(srd, world):
    from isekai_dm.bot.bible import record_fact
    record_fact(world, "g", "person", "The Ferryman", "Takes coins, never words.", "party:Embers", NOW)
    client = ScriptedClient([text_result("one", WARM), text_result("two", WARM)])
    dm = _dm(srd, world, client)
    _turn(dm)
    _turn(dm, ["Mira: hello"])
    first, second = client.requests
    assert "- The Ferryman: Takes coins, never words." in first.system[2]["text"]
    assert first.system == second.system                       # unchanged bible, unchanged cached blocks


def test_dm_rules_mention_the_bible():
    from isekai_dm.ai.primer import dm_rules
    assert "world bible" in dm_rules()
