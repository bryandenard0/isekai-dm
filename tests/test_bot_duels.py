"""Plan 14, Tasks 3 and 4: fights of their own for players, with secret plans, and friendly duels."""
import random
import sqlite3
from dataclasses import replace

import pytest

from isekai_dm.ai.client import OfflineClient, ScriptedClient
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.duels import start_duel
from isekai_dm.bot.fights import Fight, fight_of, fighting, load_fight, save_fight
from isekai_dm.bot.parties import BotError, create_party
from isekai_dm.bot.store import SqliteStore
from isekai_dm.rules.gear import MISSILES, add
from isekai_dm.rules.items import Item
from isekai_dm.srd import load_srd
from tests.test_bot_core import FIGHT, Clock, _party, _steps

SRD = load_srd()
CAST = {"u1": "Kaito", "u2": "Mira", "u3": "Rin", "u4": "Sora"}


@pytest.fixture
def core(srd):
    clock = Clock()
    c = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1), client=OfflineClient())
    c.clock_ = clock
    return c


def people(core, *players):
    for p in players:
        if core.store.character_of("g", p) is None:
            core.command("g", p, "pregen", name=CAST[p])


def duel(core, *players, lethal=False):
    """A duel that is on, as Task 4's buttons would leave it: its own thread d1, nobody in a party."""
    players = players or ("u1", "u2")
    people(core, *players)
    did = core.store.next_duel_id("g")
    doc = {"id": did, "lethal": lethal, "status": "on", "players": {p: CAST[p] for p in players}, "ready": {},
           "missed": {}, "asked_by": players[0], "reason": "", "answer": "", "thread": "d1", "channel": "c1",
           "at": core.clock()}
    core.store.save_duel("g", doc)
    return start_duel(SRD, core.store, "g", doc, core.rng, core.clock())


def public(replies):
    return [r.text for r in replies if not r.ephemeral and not r.dm]


# --- Task 3: fights outside a party, and secret plans ---------------------------------------------------------

def test_the_commands_work_in_a_duel(core):
    duel(core, "u1", "u2", "u3")
    core.store.update_character("g", "u1", lambda ch: ch)
    for player, command, args, plan in (
            ("u1", "move", {"square": "B4"}, [{"kind": "move", "square": "B4"}]),
            ("u2", "attack", {"target": "Kaito"}, None),
            ("u3", "cast", {"spell": "Magic Missile", "target": "Mira"}, None),
            ("u1", "do", {"action": "dodge"}, None)):
        assert core.command("g", player, command, **args)[-1].ephemeral
        fight = fight_of(core.store, "g", player, 0.0)
        assert fight.plans[CAST[player]]
        if plan:
            assert fight.plans[CAST[player]] == plan
    [board] = core.command("g", "u2", "board")
    assert board.ephemeral and board.image
    assert core.command("g", "u2", "ability")[0].ephemeral
    [r] = core.command("g", "u4", "move", square="B4")
    assert "don't have a character" in r.text or r.text == "You're not in a fight."


def test_the_fighters_need_no_party_and_each_is_a_side(core):
    fight = duel(core, "u1", "u2", "u3", "u4")
    assert len({c.side for c in fight.enc.combatants.values()}) == 4
    assert {str(sq) for sq in fight.enc.board.positions.values()} >= {"A4", "J5", "E8", "F1"}
    assert fight.party == fight.duel == "⚔1" and fight.kind == "duel" and fight.practice and fight.secret
    assert fight.enc.nonlethal and all(c.protected for c in fight.enc.combatants.values())


def test_no_session_needed(core):
    duel(core)
    core.tick(["g"])
    core.command("g", "u1", "do", action="dodge")
    core.command("g", "u2", "do", action="dodge")
    core.tick(["g"])
    assert load_fight(core.store, "g", "⚔1").round == 2
    core.clock_.now += 121                                    # nobody plans: time runs out
    core.tick(["g"])
    assert load_fight(core.store, "g", "⚔1").round == 3


def test_plans_are_secret(core):
    fight = duel(core)
    fight.enc.board.positions["Mira"] = fight.enc.board.square("B4")
    save_fight(core.store, "g", fight)
    said = []
    for command, args in (("move", {"square": "A6"}), ("attack", {"target": "Mira"}), ("do", {"action": "dodge"}),
                          ("attack", {"target": "the dragon"}), ("move", {"square": "Z9"})):
        replies = core.command("g", "u1", command, **args)
        said += public(replies)
        assert replies[-1].ephemeral
    assert said == ["📝 Kaito has a plan."]                      # once a round, and never what it is
    warned = core.command("g", "u1", "do", action="hide")
    assert "⚠️" in warned[-1].text and warned[-1].buttons and warned[-1].ephemeral
    [edited] = core.button("g", "u1", warned[-1].buttons[1].custom_id)
    assert edited.edit and "disengage" in edited.text


def test_the_prompt_says_how_to_plan(core):
    duel(core)
    [prompt] = [r for r in core.tick(["g"]) if r.buttons]
    assert "/plan" in prompt.text and "What you type here is only talk" in prompt.text
    assert prompt.channel == "d1" and prompt.buttons[0].custom_id == "isekai:fight:g:⚔1:more"


def test_plan_in_words(core):
    duel(core)
    core.dm.client = ScriptedClient([_steps({"kind": "attack", "target": "Mira"})])
    [r] = core.command("g", "u1", "plan", text="I rush Mira")
    assert r.ephemeral and "Reading your plan" in r.text
    out = core.tick(["g"])
    assert "📝 Kaito has a plan." in public(out)
    assert not any("Mira" in t for t in public(out) if t.startswith("📝"))
    assert any(r.dm == "u1" and "attack Mira" in r.text for r in out)


def test_a_plan_that_cannot_be_read_is_refused_in_private(core):
    duel(core)
    core.dm.client = ScriptedClient([_steps({"kind": "attack", "target": "the dragon"})])
    core.command("g", "u1", "plan", text="I hit the dragon")
    out = core.tick(["g"])
    assert any(r.dm == "u1" and "dragon" in r.text for r in out) and not any("dragon" in t for t in public(out))


def test_plan_offline_and_empty(core):
    duel(core)
    [r] = core.command("g", "u1", "plan", text="I rush Mira")
    assert r.ephemeral and "Use /move, /attack, /cast, /ability and /do." in r.text
    [r] = core.command("g", "u1", "plan", text="  ")
    assert r.ephemeral and "What do you do?" in r.text


def test_plan_in_a_party_fight(core):
    from isekai_dm.ai.client import Usage, text_result, tool_result
    core.dm.client = ScriptedClient([tool_result("", ("f1", FIGHT, "start_fight"), usage=Usage(10, 5)),
                                     text_result("Steel flashes.", Usage(10, 5)), _steps({"kind": "dodge"})])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    core.command("g", "u1", "plan", text="I keep my guard up")
    out = core.tick(["g"])
    assert public(out) == ["📝 Kaito has a plan."] and any(r.dm == "u1" and "dodge" in r.text for r in out)


def test_typing_is_only_talk(core):
    duel(core)
    core.dm.client = ScriptedClient([])
    assert core.message("g", "u1", "d1", "I attack Mira") == []
    core.tick(["g"])
    assert load_fight(core.store, "g", "⚔1").plans == {} and core.dm.client.requests == []


def test_practice_leaves_no_mark(core):
    from isekai_dm.bot.fights import end_fight
    people(core, "u1", "u2")
    core.store.update_character("g", "u1", lambda ch: replace(ch, current_hp=3, exhaustion=2))
    before = core.store.character_of("g", "u1")
    fight = duel(core)
    c = fight.enc.combatants["Kaito"]
    c.hp, c.exhaustion = 1, 4
    c.character = replace(c.character, resources_spent={"second-wind": 1}, pack=())
    end_fight(core.store, "g", fight)
    assert core.store.character_of("g", "u1") == before
    assert core.store.load_fight("g", "⚔1") is None


def test_the_copy_is_fresh(core):
    people(core, "u1", "u2")
    core.store.update_character("g", "u1", lambda ch: add(SRD, replace(
        ch, current_hp=3, exhaustion=3, resources_spent={"gift": 1}), Item("s1", MISSILES, spent=7)))
    c = duel(core).enc.combatants["Kaito"]
    assert c.hp == c.max_hp == c.character.max_hp and c.exhaustion == 0 and c.character.exhaustion == 0
    assert c.character.resources_spent == {}
    assert [i["key"] for i in c.character.pack if i.get("spent")] == []


def test_the_pack_during_practice(core):
    _party(core)
    duel(core)
    assert not fighting(core.store, "g", "u1")
    assert core.command("g", "u1", "item_give", item="Kunai", to="Mira")[0].text == "✅ Done."
    assert "Kunai" in core.command("g", "u2", "inventory")[0].text          # the real pack, not the practice copy's
    assert "Kunai" not in core.command("g", "u1", "inventory")[0].text


def test_a_lethal_duel_counts_as_fighting(core):
    fight = duel(core, lethal=True)
    assert fighting(core.store, "g", "u1") and not fight.practice and not fight.enc.nonlethal
    assert not any(c.protected for c in fight.enc.combatants.values())


def test_a_duel_id_is_never_used_twice(core):
    ids = [core.store.next_duel_id("g") for _ in range(3)]
    core.store.save_duel("g", {"id": ids[0]})
    core.store.delete_duel("g", ids[0])
    assert ids == ["⚔1", "⚔2", "⚔3"] and core.store.next_duel_id("g") == "⚔4"
    assert core.store.next_duel_id("h") == "⚔1" and core.store.duels("g") == []


def test_no_party_can_take_a_duels_name(core):
    people(core, "u1")
    with pytest.raises(BotError, match="can't start with ⚔"):
        create_party(core.store, "g", "u1", "⚔1")


def test_old_data_loads(core, tmp_path):
    fight = duel(core)
    doc = fight.to_doc()
    del doc["duel"], doc["practice"]
    old = Fight.from_doc({**doc, "party": "Lanterns", "kind": "adventure"})
    assert old.duel is None and not old.practice and not old.secret
    path = tmp_path / "old.db"
    SqliteStore(str(path)).close()
    with sqlite3.connect(path) as db:                       # a database from before the duels table
        db.execute("DROP TABLE duels")
    db.close()
    assert SqliteStore(str(path)).duels("g") == []
    data = export_all(core.store, 0.0)
    del data["tables"]["duels"]
    fresh = SqliteStore()
    assert import_all(fresh, data) and fresh.duels("g") == []
