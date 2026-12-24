import random
from dataclasses import replace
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
from isekai_dm.gifts.library import find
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
    for p, name in (("u1", "Kindled Blade"), ("u2", "Paper Double"), ("u3", "Long Arm")):      # Gifts for fights
        store.save_character("g", p, replace(store.character_of("g", p), gift_id=find(name).id))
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


def _dm(srd, store, client, at=NOW + 60, **settings):
    return DM(client=client, srd=srd, store=store, settings=Settings(**settings), rules="RULES", primer="PRIMER",
              clock=lambda: at, rng=random.Random(7))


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
    assert posts[2].startswith("💡 A saving throw")
    assert posts[3] == "You catch the ledge."
    second = client.requests[1].messages
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert second[1]["content"][1]["type"] == "tool_use"
    result = second[2]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "t1" and not result["is_error"]
    assert "against DC 12" in result["content"]
    kinds = [e.kind for e in world.read_log("g", "Lanterns")[-4:]]
    assert kinds == ["dm", "roll", "tip", "dm"]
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


# --- Plan 6b: the wrap-up ---------------------------------------------------------------------
from isekai_dm.ai.client import json_result
from isekai_dm.bot.dm import LOST_PAGE_TEXT
from isekai_dm.bot.sessions import end_session, record_message

LATER = NOW + 1_000
HELPER = Usage(3_000, 600)       # 0.03 + 0.03 = 0.06 cents on Haiku 5.5: 1 cent


def _chat(store, n=3, start=NOW):
    for i in range(n):
        at = start + 10 + i
        record_message(store, "g", "Lanterns", "u1", at)
        store.append_log("g", "Lanterns", at, "chat", "u1", f"Line {i}.")
    store.append_log("g", "Lanterns", start + 20, "dm", "bot", "The Ferryman waits.")


def _wrapup_json(**kw):
    base = {"summary": "Kaito met the Ferryman at Lantern Quay.",
            "journals": [{"character": "Kaito", "journal": "Kaito crossed the river."},
                         {"character": "Mira", "journal": "Mira kept watch."}],
            "facts": [{"kind": "person", "name": "The Ferryman", "text": "Silent; likes Kaito."},
                      {"kind": "place", "name": "Lantern Quay", "text": "Fog and storehouses."}],
            "spotlight": []}
    return {**base, **kw}


def test_session_end_queues_a_wrapup(srd, world):
    _chat(world)
    end_session(world, "g", "u1", NOW + 100)
    [w] = world.wrapups("g")
    assert w["party"] == "Lanterns" and w["started"] == NOW and w["ended"] == NOW + 100
    assert w["players"] == ["u1", "u2"] and w["tries"] == 0


def test_a_wrapup_writes_summary_journals_and_facts(srd, world):
    from isekai_dm.bot.bible import record_fact
    record_fact(world, "g", "place", "Lantern Quay", "An older account.", "party:Embers", NOW)
    _chat(world)
    end_session(world, "g", "u1", NOW + 100)
    client = ScriptedClient([json_result(_wrapup_json(), HELPER)])
    posts = _dm(srd, world, client, at=LATER).wrapup("g", "Lanterns")
    assert posts == ["📖 Session summary: Kaito met the Ferryman at Lantern Quay."]
    req = client.requests[0]
    assert req.model == "claude-haiku-5-5" and req.output_schema is not None
    text = req.messages[0]["content"]
    assert "Kaito: Line 0." in text and "DM: The Ferryman waits." in text and "Lantern Quay" in text
    log = world.read_log("g", "Lanterns")
    assert [e.kind for e in log[-2:]] == ["summary", "note"]
    assert log[-2].text == "Kaito met the Ferryman at Lantern Quay."
    assert log[-1].text == "Another party's account of Lantern Quay was kept."
    assert world.load_journal("g", "Kaito") == {"text": "Kaito crossed the river.", "sessions": 1}
    assert world.load_journal("g", "Mira") == {"text": "Mira kept watch.", "sessions": 1}
    assert world.load_entry("g", "The Ferryman")["source"] == "party:Lanterns"
    assert world.load_entry("g", "Lantern Quay")["text"] == "An older account."
    assert world.wrapups("g") == []
    assert month_totals(world, "g", NOW)["ai"] == (1, 1)


def test_a_short_session_is_not_summarized(srd, world):
    _chat(world, n=2)
    end_session(world, "g", "u1", NOW + 100)
    client = ScriptedClient([])
    assert _dm(srd, world, client, at=LATER).wrapup("g", "Lanterns") == []
    assert world.read_log("g", "Lanterns")[-1].text == "Nothing to summarize: fewer than 3 messages."
    assert world.wrapups("g") == [] and client.requests == []


def test_no_wrapup_over_the_cap_or_offline(srd, world):
    from isekai_dm.ai.client import OfflineClient
    _chat(world)
    end_session(world, "g", "u1", NOW + 100)
    assert _dm(srd, world, OfflineClient(), at=LATER).wrapup("g", "Lanterns") == []
    assert world.read_log("g", "Lanterns")[-1].text == "No summary: the DM is not connected."
    start_session(world, "g", "u1", NOW + 200)
    _chat(world, start=NOW + 200)
    end_session(world, "g", "u1", NOW + 300)
    record_spend(world, "g", "ai", 2000, "earlier", NOW)
    assert _dm(srd, world, ScriptedClient([]), at=LATER).wrapup("g", "Lanterns") == []
    assert world.read_log("g", "Lanterns")[-1].text == "No summary: this month's AI budget is spent."


def test_failures_retry_then_give_up(srd, world):
    _chat(world)
    end_session(world, "g", "u1", NOW + 100)
    client = ScriptedClient([json_result({"summary": 3}, HELPER), json_result({}, HELPER)])
    dm = _dm(srd, world, client, at=LATER)
    assert dm.wrapup("g", "Lanterns") == [LOST_PAGE_TEXT]
    assert world.wrapups("g")[0]["tries"] == 1
    assert dm.wrapup("g", "Lanterns") == [LOST_PAGE_TEXT]
    dm.client = _Failing()
    assert dm.wrapup("g", "Lanterns") == []
    assert world.wrapups("g") == []
    assert world.read_log("g", "Lanterns")[-1].text == "The session's summary was skipped after 3 tries."
    assert month_totals(world, "g", NOW)["ai"] == (2, 2)       # the failed call spends nothing


# --- Plan 6b: previously on -------------------------------------------------------------------
def test_an_opening_after_a_summary_starts_with_previously_on(srd, world):
    world.append_log("g", "Lanterns", NOW + 1, "chat", "u1", "An old line.")
    world.append_log("g", "Lanterns", NOW + 2, "summary", "bot", "The first night: a gate.")
    world.append_log("g", "Lanterns", NOW + 3, "chat", "u1", "Between sessions.")
    world.append_log("g", "Lanterns", NOW + 4, "summary", "bot", "The second night: the Ferryman.")
    world.append_log("g", "Lanterns", NOW + 5, "session", "bot", "Session started with Kaito, Mira.")
    client = ScriptedClient([text_result("The river again.", WARM), text_result("Onward.", WARM)])
    dm = _dm(srd, world, client)
    assert dm.opening("g", "Lanterns") == ["📜 Previously on… The second night: the Ferryman.", "The river again."]
    text = client.requests[0].messages[0]["content"]
    story = text.split("## The story so far\n")[1]
    assert story.startswith("Previously: The first night: a gate.\nPreviously: The second night: the Ferryman.\n")
    assert "An old line." not in text and "Between sessions." not in text
    assert "(Session started with Kaito, Mira.)" in text and "📜" not in text
    _turn(dm, ["Kaito: Onward!"])
    later = client.requests[1].messages[0]["content"]
    assert "Previously: The second night" in later and "DM: The river again." in later


def test_a_first_session_has_no_recap(srd, world):
    client = ScriptedClient([text_result("Dawn.", WARM)])
    assert _dm(srd, world, client).opening("g", "Lanterns") == ["Dawn."]


# --- Plan 6c: tips and lessons on the DM's rolls -----------------------------------------------
from isekai_dm.bot.profiles import load_profile, set_tips

DEX_SAVE = {"character": "Kaito", "kind": "save", "ability": "dex", "skill": None, "dc": 12, "reason": "trapdoor"}
STR_SAVE = {**DEX_SAVE, "ability": "str"}
LOCKPICK = {"character": "Kaito", "kind": "check", "ability": "dex", "skill": "Sleight of Hand", "dc": 12,
            "reason": "lock"}


def _roll_turn(srd, world, call, at=NOW + 60):
    client = ScriptedClient([tool_result("", ("t1", call), usage=WARM), text_result("Done.", WARM)])
    posts = _dm(srd, world, client, at=at).turn("g", "Lanterns", ["Kaito: go"], since=at - 30)
    return posts, client


def test_a_roll_posts_its_tip_and_teaches_the_lesson(srd, world):
    posts, client = _roll_turn(srd, world, DEX_SAVE)
    assert posts[0].startswith("🎲 Kaito · Dexterity save")
    assert posts[1].startswith("💡 A saving throw is Kaito resisting something.") and "+3" in posts[1]
    assert posts[2] == "Done."
    assert [e.kind for e in world.read_log("g", "Lanterns")[-3:]] == ["roll", "tip", "dm"]
    p = load_profile(world, "g", "Kaito")
    assert p["learned"] == ["saving-throw"] and p["tipped"] == {"save:dex": NOW}
    posts, client = _roll_turn(srd, world, DEX_SAVE, at=NOW + 120)
    assert len(posts) == 2 and posts[0].startswith("🎲") and posts[1] == "Done."   # same session: no tip
    assert "💡" not in client.requests[0].messages[0]["content"]       # tips stay out of the DM's log


def test_a_new_session_tips_again(srd, world):
    _roll_turn(srd, world, DEX_SAVE)
    end_session(world, "g", "u1", NOW + 200)
    start_session(world, "g", "u1", NOW + 300)
    posts, _ = _roll_turn(srd, world, DEX_SAVE, at=NOW + 400)
    assert posts[1].startswith("💡 A saving throw")
    assert load_profile(world, "g", "Kaito")["tipped"] == {"save:dex": NOW + 300}


def test_tips_off_still_teaches_a_new_rule_once(srd, world):
    set_tips(world, "g", "Kaito", False)
    posts, _ = _roll_turn(srd, world, DEX_SAVE)
    assert posts[1].startswith("💡 A saving throw")          # never made a save before
    posts, _ = _roll_turn(srd, world, STR_SAVE, at=NOW + 120)
    assert len(posts) == 2                                     # a save is no longer new
    posts, _ = _roll_turn(srd, world, LOCKPICK, at=NOW + 180)
    assert posts[1].startswith("💡 An ability check tests what Kaito can do. Sleight of Hand")
    assert load_profile(world, "g", "Kaito")["learned"] == ["saving-throw", "ability-check"]


def test_a_refused_roll_teaches_nothing(srd, world):
    posts, _ = _roll_turn(srd, world, {**DEX_SAVE, "character": "Nobody"})
    assert posts == ["Done."]
    assert world.load_profile("g", "Kaito") is None


# --- Plan 6c: spotlight -------------------------------------------------------------------------
def _spot(p):
    return (p["spotlight_sessions"], p["spotlights"])


def test_wrapups_count_spotlight_sessions(srd, world):
    _chat(world)
    end_session(world, "g", "u1", NOW + 100)
    _dm(srd, world, ScriptedClient([json_result(_wrapup_json(spotlight=["kaito"]), HELPER)]), at=LATER) \
        .wrapup("g", "Lanterns")
    assert _spot(load_profile(world, "g", "Kaito")) == (0, 1)
    assert _spot(load_profile(world, "g", "Mira")) == (1, 0)
    assert _spot(load_profile(world, "g", "Goro")) == (0, 0)          # away: didn't play
    start_session(world, "g", "u1", NOW + 200)
    _chat(world, start=NOW + 200)
    end_session(world, "g", "u1", NOW + 300)
    _dm(srd, world, ScriptedClient([json_result(_wrapup_json(), HELPER)]), at=LATER).wrapup("g", "Lanterns")
    assert _spot(load_profile(world, "g", "Kaito")) == (1, 1)
    assert _spot(load_profile(world, "g", "Mira")) == (2, 0)


def test_a_skipped_wrapup_counts_nothing(srd, world):
    _chat(world, n=2)
    end_session(world, "g", "u1", NOW + 100)
    _dm(srd, world, ScriptedClient([]), at=LATER).wrapup("g", "Lanterns")
    assert world.load_profile("g", "Kaito") is None


def test_the_turn_carries_threads_and_nudges(srd, world):
    from isekai_dm.bot.profiles import change_profile
    client = ScriptedClient([text_result("one", WARM), text_result("two", WARM)])
    dm = _dm(srd, world, client)
    _turn(dm)
    text = client.requests[0].messages[0]["content"]
    assert "  Goal: Become someone people tell stories about." in text
    assert "  Unfinished: She left her old crew one short." in text
    assert "Goro: " in text and "  Goal: Build something here that lasts." in text
    assert "## Spotlight\nKaito hasn't had a story moment of their own yet." in text     # Goro is away
    assert "## Lessons still to learn\nKaito hasn't made an ability check yet." in text
    change_profile(world, "g", "Kaito", lambda p: p.update(spotlights=1, learned=["ability-check", "saving-throw"]))
    _turn(dm, ["Mira: hi"])
    text = client.requests[1].messages[0]["content"]
    assert "## Spotlight\nMira hasn't had" in text and "## Lessons still to learn\nMira hasn't made" in text
    assert client.requests[0].system == client.requests[1].system


SPEC = {"enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}], "size": [8, 8],
        "terrain": [{"kind": "wall", "squares": ["D4", "D5"]}], "party_start": ["A4", "A5"], "light": "bright",
        "surprise": "none", "reason": "A goblin leaps from the reeds."}


def test_the_dm_starts_a_fight(srd, world):
    client = ScriptedClient([tool_result("", ("f1", SPEC, "start_fight"), usage=WARM),
                             text_result("Steel flashes in the reeds.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert posts[0].startswith("⚔️ A fight! A goblin leaps from the reeds.\nInitiative:\n1. ")
    assert "```" not in posts[0] and posts[-1] == "Steel flashes in the reeds."
    fight = world.load_fight("g", "Lanterns")
    assert set(fight["fighters"]) == {"u1", "u2"}         # the session's players, not Goro
    tools = [t["name"] for t in client.requests[0].tools]
    assert tools == ["request_check", "start_fight", "open_shop", "set_scene", "change_place", "rest", "milestone"]
    answer = client.requests[1].messages[-1]["content"][0]
    assert answer["is_error"] is False and "The fight has started" in answer["content"]


def test_a_bad_layout_goes_back_to_the_dm(srd, world):
    bad = {**SPEC, "enemies": [{"monster": "Beholder", "count": 1, "squares": ["F3"]}]}
    client = ScriptedClient([tool_result("", ("f1", bad, "start_fight"), usage=WARM),
                             tool_result("", ("f2", SPEC, "start_fight"), usage=WARM),
                             text_result("Steel flashes.", WARM)])
    posts = _turn(_dm(srd, world, client))
    answer = client.requests[-1].messages[2]["content"][0]       # the answer to the first call
    assert answer["is_error"] is True and "No monster named 'Beholder'" in answer["content"]
    assert posts[0].startswith("⚔️ A fight!") and world.load_fight("g", "Lanterns") is not None


def test_no_fight_tool_while_a_fight_is_on(srd, world):
    _turn(_dm(srd, world, ScriptedClient([tool_result("", ("f1", SPEC, "start_fight"), usage=WARM),
                                          text_result("Go.", WARM)])))
    client = ScriptedClient([text_result("The goblin snarls.", WARM)])
    _dm(srd, world, client).opening("g", "Lanterns")
    assert [t["name"] for t in client.requests[0].tools] == ["request_check"]


# --- rests ---

def test_the_dm_calls_a_rest(srd, world):
    from dataclasses import replace
    ch = world.character_of("g", "u1")
    world.save_character("g", "u1", replace(ch, current_hp=1))
    client = ScriptedClient([tool_result("", ("r1", {"kind": "long", "reason": "An inn."}, "rest"), usage=WARM),
                             tool_result("", ("r2", {"kind": "long", "reason": "Again."}, "rest"), usage=WARM),
                             text_result("Morning light.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert posts == ["🌙 Long Rest: everyone is back to full strength.", "Morning light."]
    first, second = (m["content"][0] for m in client.requests[-1].messages if m["role"] == "user" and isinstance(m["content"], list))
    assert first["is_error"] is False and second["is_error"] is True and "one Long Rest" in second["content"]
    assert world.character_of("g", "u1").current_hp == ch.max_hp


# --- milestones ----------------------------------------------------------------------------------------------------

def test_a_milestone_levels_everyone_and_sends_status_updates(srd, world):
    client = ScriptedClient([tool_result("", ("m1", {"reason": "The shrine is safe."}, "milestone"), usage=WARM),
                             text_result("Something settles in each of you.", WARM)])
    dm = _dm(srd, world, client)
    posts = _turn(dm)
    assert posts[:3] == ["⬆️ Kaito reaches level 2.", "⬆️ Mira reaches level 2.", "⬆️ Goro reaches level 2."]
    assert posts[-1] == "Something settles in each of you."
    assert all(world.character_of("g", p).level == 2 for p in ("u1", "u2", "u3"))   # Goro is absent, still levels
    ups = dm.take_levels()
    assert [u.player for u in ups] == ["u1", "u2", "u3"] and ups[0].update.startswith("⬆️ Level 2 Rogue")
    assert [(u.before.level, u.after.level) for u in ups] == [(1, 2)] * 3 and dm.take_levels() == []
    answer = client.requests[1].messages[-1]["content"][0]
    assert answer["is_error"] is False and "Kaito reached level 2" in answer["content"]
    assert active_session(world, "g", "Lanterns")["milestone"] is True


def test_one_milestone_a_session(srd, world):
    client = ScriptedClient([tool_result("", ("m1", {"reason": "a"}, "milestone"), usage=WARM),
                             text_result("Done.", WARM), text_result("Later.", WARM)])
    dm = _dm(srd, world, client)
    _turn(dm)
    _turn(dm)
    assert "milestone" not in [t["name"] for t in client.requests[-1].tools]


def test_no_milestone_in_a_fight_or_at_level_3(srd, world):
    from isekai_dm.bot.levelups import MILESTONE_CAP, MILESTONE_FIGHT, milestone_refusal
    world.save_fight("g", "Lanterns", {"format": 0})
    assert milestone_refusal(world, "g", "Lanterns") == MILESTONE_FIGHT
    world.delete_fight("g", "Lanterns")
    from dataclasses import replace
    for p in ("u1", "u2", "u3"):
        world.save_character("g", p, replace(world.character_of("g", p), level=3))
    assert milestone_refusal(world, "g", "Lanterns") == MILESTONE_CAP


def test_the_tournament_tool_only_at_level_3(srd, world):
    from isekai_dm.bot.levelups import apply_level_up
    client = ScriptedClient([text_result("A.", WARM), text_result("B.", WARM), text_result("C.", WARM)])
    dm = _dm(srd, world, client)
    _turn(dm)
    assert "start_tournament" not in [t["name"] for t in client.requests[-1].tools]
    for p in ("u1", "u2", "u3"):
        ch = world.character_of("g", p)
        while ch.level < 3:
            ch, _ = apply_level_up(srd, ch)
        world.save_character("g", p, ch)
    _turn(dm)
    assert "start_tournament" in [t["name"] for t in client.requests[-1].tools]
    world.save_tournament("g", "Lanterns", {"party": "Lanterns", "name": "the Ember Cup", "place": "Saltmere"})
    _turn(dm)
    assert "start_tournament" not in [t["name"] for t in client.requests[-1].tools]


def test_an_awakened_gift_is_posted_and_named_to_the_dm(srd, world):
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.gifts.library import gift
    ch, _ = apply_level_up(srd, world.character_of("g", "u1"))
    world.save_character("g", "u1", ch)
    client = ScriptedClient([tool_result("", ("m1", {"reason": "a"}, "milestone"), usage=WARM),
                             text_result("It burns.", WARM)])
    posts = _turn(_dm(srd, world, client))
    assert "🌀 Kaito's Gift awakens." in posts and "🌀 Mira's Gift awakens." not in posts
    assert gift(ch.gift_id).name in client.requests[1].messages[-1]["content"][0]["content"]


# --- Swagger Streak in the story (Plan 11b) -------------------------------------------------------------------
BLUFF = {"character": "Rocco", "kind": "check", "ability": "cha", "skill": None, "dc": 22, "reason": "bluff"}


def _bluffs(srd, world, ch, *between, rounds=1):
    """One DM turn that asks Rocco for `rounds` bluffs he fails by a little. Returns (posts, Rocco as stored)."""
    world.save_character("g", "u9", world.character_of("g", "u1"))         # Kaito leaves, Rocco takes the seat
    world.save_character("g", "u1", ch)
    calls = [tool_result("", (f"c{i}", BLUFF), usage=WARM) for i in range(rounds)]
    dm = _dm(srd, world, ScriptedClient([*between, *calls, text_result("So be it.", WARM)]))
    dm.rng = type("Tens", (), {"randint": lambda self, a, b: b if b == 8 else 15})()
    return "\n".join(_turn(dm)), world.character_of("g", "u1")


def test_swagger_streak_is_paid_for_in_the_story(srd, world, rocco):
    text, after = _bluffs(srd, world, rocco(2), rounds=3)
    assert text.count("😎") == 2 and after.resources_spent == {"moxie": 2}     # and the third has none left


def test_swagger_streak_can_be_switched_off(srd, world, rocco):
    from isekai_dm.bot.profiles import change_profile
    change_profile(world, "g", "Rocco", lambda p: p["reactions_off"].append("swagger-streak"))
    text, after = _bluffs(srd, world, rocco(2))
    assert "Swagger" not in text and after.resources_spent == {}


def test_a_check_after_a_rest_sees_the_rest(srd, world, rocco):
    from dataclasses import replace
    tired = replace(rocco(2), resources_spent={"moxie": 2})
    rest = tool_result("", ("r1", {"kind": "short"}, "rest"), usage=WARM)
    text, after = _bluffs(srd, world, tired, rest)
    assert "Swagger Streak" in text and after.resources_spent == {"moxie": 1}
