"""The board's writer and what is kept of its answer (Plan 17)."""
import random

import pytest

from isekai_dm.ai.client import DMClientError, ScriptedClient, Usage, json_result
from isekai_dm.ai.quest_ai import QuestTextError, board_request, quest_rules, read_board
from isekai_dm.bot import BotError
from isekai_dm.bot import quests as qs
from isekai_dm.bot.bible import admin_add
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.store import SqliteStore

G, DAY = "g", 86400.0
WANTED = [("solo", "deadly"), ("adventure", "easy")]


class FakeClient(ScriptedClient):
    def respond(self, request):
        result = super().respond(request)
        if isinstance(result, Exception):
            raise result
        return result


def item(title="The Bell Under the Quay", **more):
    return {"title": title, "giver": "Old Wen", "place": "Saltmere", "hook": "A bell rings under the water.",
            "goal": "Silence the bell.", "secret": "Wen's brother rings it.", **more}


def full(prefix="Quest"):
    """A whole board: eight quests, and a raid."""
    return {"quests": [*(item(f"{prefix} {n}") for n in range(8)), item(f"{prefix} raid", boss_name="Old Grist")]}


def make(srd, *script, t=1_000_000.0):
    clock = type("Clock", (), {"t": t, "__call__": lambda self: self.t})()
    client = FakeClient(list(script))
    core = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1), primer="Aetheris at peace.",
                   client=client)
    return core, client, clock


def written(q):
    return json_result(q, Usage(2000, 1500), model="claude-haiku-5-5")


def look(core, player="101"):
    out = core.command(G, player, "quest_board")
    return out + core.tick([G])


# --- the request and the answer ----------------------------------------------------------------------------
def test_the_request():
    r = board_request(model="claude-haiku-5-5", primer="Aetheris at peace.", bible="# World bible\n- Old Wen",
                      wanted=WANTED, titles=["The Lost Cart"])
    system, user = r.system[0]["text"], r.messages[0]["content"]
    assert "Aetheris at peace." in system and "Old Wen" in system and quest_rules() in system
    assert "1. solo (1 player), deadly" in user and "2. adventure (2 to 4 players), easy" in user
    assert "The Lost Cart" in user and r.output_schema["additionalProperties"] is False
    assert len(quest_rules().split()) < 280


def test_read_board():
    long = item("T" * 30 + " " + "x" * 40, hook="One two three. " + "word " * 80)
    got = read_board({"quests": [item(), long]}, WANTED, [])
    assert [(q["kind"], q["difficulty"]) for q in got] == WANTED
    assert got[1]["hook"] == "One two three." and got[1]["title"] == "T" * 30
    bad = {k: v for k, v in item("A").items() if k != "goal"}
    assert [q["difficulty"] for q in read_board({"quests": [bad, item("B")]}, WANTED, [])] == ["easy"]
    assert read_board({"quests": [item("A", secret=" "), "text"]}, WANTED, []) == []
    assert len(read_board({"quests": [item(), item()]}, WANTED, [])) == 1
    assert read_board({"quests": [item()]}, WANTED, ["the bell under the quay"]) == []
    with pytest.raises(QuestTextError):
        read_board([], WANTED, [])


# --- filling the board ---------------------------------------------------------------------------------------
def test_only_when_looked_at(srd):
    core, client, _ = make(srd, written(full()))
    core.tick([G])
    assert not client.requests
    look(core)
    look(core, "102")
    assert len(client.requests) == 1 and len(core.store.quests(G)) == 9


def test_the_mix(srd):
    core, client, clock = make(srd, written(full()), written({"quests": [item("New one"), item("New two")]}))
    look(core)
    places = [(q["kind"], q["difficulty"]) for q in core.store.quests(G)]
    assert sorted(places) == sorted((k, d) for k, ds in qs.BOARD.items() for d in ds)
    for q in core.store.quests(G):
        if (q["kind"], q["difficulty"]) in (("solo", "deadly"), ("adventure", "normal")) and q["title"] != "Quest 5":
            core.store.save_quest(G, {**q, "status": "on"})
    assert not qs.needs_restock(core.store, G, clock.t + DAY - 1)
    clock.t += DAY
    look(core)
    assert "1. solo (1 player), deadly" in client.requests[1].messages[0]["content"]
    assert "3." not in client.requests[1].messages[0]["content"].split("## Already")[0]
    opened = [(q["kind"], q["difficulty"]) for q in qs.on_board(core.store, G)]
    assert sorted(opened) == sorted(places)


def test_expired(srd):
    core, _, clock = make(srd)
    s = core.store
    for title in ("Alone", "Waited for"):
        qs.add_quest(s, G, {**item(title), "kind": "adventure", "difficulty": "easy"}, "board", clock.t)
    s.save_party(G, {"name": "❖2", "quest": "2", "title": "Waited for", "leader": "101", "members": ["101"],
                     "invites": [], "thread": None})
    assert qs.expire(s, G, clock.t + 14 * DAY) == []
    assert [q["title"] for q in qs.expire(s, G, clock.t + 14 * DAY + 1)] == ["Alone"]
    assert [q["title"] for q in qs.on_board(s, G)] == ["Waited for"]
    qs.expire(s, G, clock.t + 200 * DAY)
    assert [q["title"] for q in s.quests(G)] == ["Waited for"]


def test_no_dm(srd):
    core, _, clock = make(srd)
    core.dm.client = type("Off", (), {"offline": True})()
    assert "No new quests" in "\n".join(r.text for r in look(core))
    assert qs.needs_restock(core.store, G, clock.t)
    core, client, clock = make(srd, written(full()))
    core.store.record_spend(G, clock.t, "ai", 2000, "dm turn Lanterns")
    assert "No new quests" in "\n".join(r.text for r in look(core)) and not client.requests


def test_a_failed_call_is_tried_again_in_an_hour(srd):
    core, client, clock = make(srd, DMClientError("down"), written(full()))
    look(core)
    look(core)
    assert len(client.requests) == 1 and core.store.quests(G) == []
    clock.t += 3600
    look(core)
    assert len(core.store.quests(G)) == 9


def test_the_writer_reads_the_bible_and_no_player(srd):
    core, client, _ = make(srd, written(full()))
    core.command(G, "101", "pregen", name="Kaito")
    admin_add(core.store, G, "9", "person", "Old Wen", "Keeps the quay at Saltmere.", 1.0)
    look(core)
    asked = str(client.requests[0].system) + str(client.requests[0].messages)
    assert "Keeps the quay" in asked and "Kaito" not in asked and "101" not in asked
    assert core.store.spend_since(G, 0)[-1].note == "quest board ❖0"


def test_nothing_leaks(srd):
    core, _, _ = make(srd, written(full()))
    seen = "\n".join(r.text for r in look(core) + look(core))
    assert "Quest 3" in seen and "brother" not in seen


def test_add_quest(srd):
    s = SqliteStore()
    with pytest.raises(BotError, match="adventure is easy, normal, hard"):
        qs.add_quest(s, G, {**item(), "kind": "adventure", "difficulty": "deadly"}, "admin:9", 1.0)
    with pytest.raises(BotError, match="needs a goal"):
        qs.add_quest(s, G, {**item(goal=""), "kind": "solo", "difficulty": "easy"}, "admin:9", 1.0)
    qs.add_quest(s, G, {**item(), "kind": "solo", "difficulty": "easy"}, "admin:9", 1.0)
    with pytest.raises(BotError, match="already a quest"):
        qs.add_quest(s, G, {**item(), "kind": "solo", "difficulty": "hard"}, "admin:9", 1.0)
    assert len(qs.wanted(s, G, 1.0)) == 9               # an admin's quest takes no place on the board


# --- raids (Plan 18) -------------------------------------------------------------------------------------------
def test_the_request_for_a_raid():
    places = [*WANTED, ("raid", "hard")]
    r = board_request(model="m", primer="Aetheris.", bible="", wanted=places, titles=[], boss="deep")
    assert "3. raid (5 to 8 players), hard, boss: a creature from the deep" in r.messages[0]["content"]
    assert "boss_name" in r.output_schema["properties"]["quests"]["items"]["required"]
    three = [item("A"), item("B"), item("C", boss_name="Old Grist")]
    got = read_board({"quests": three}, places, [], boss="deep")
    assert (got[2]["boss"], got[2]["boss_name"]) == ("deep", "Old Grist") and "boss" not in got[0]
    three[2]["boss_name"] = " "
    assert [q["kind"] for q in read_board({"quests": three}, places, [], boss="deep")] == ["solo", "adventure"]


def test_the_writer_is_asked_for_the_next_boss(srd):
    core, client, _ = make(srd, written(full()))
    look(core)
    assert "boss: a giant" in client.requests[0].messages[0]["content"]
    [raid] = [q for q in core.store.quests(G) if q["kind"] == "raid"]
    assert raid["boss"] == "giant" and raid["boss_name"] == "Old Grist"
