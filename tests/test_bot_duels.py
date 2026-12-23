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


# --- Task 4: friendly duels -------------------------------------------------------------------------------------

def challenge(core, *others, by="u1"):
    people(core, by, *others)
    return core.command("g", by, "duel_challenge", player=others[0], **{f"player{i}": p for i, p in
                                                                       enumerate(others[1:], 2)})


def press(core, player, what, did="⚔1"):
    return core.button("g", player, f"isekai:duel:g:{did}:{what}")


def begin(core, *others):
    """A friendly duel, accepted by everyone and begun in thread d1; the opening posts."""
    challenge(core, *others)
    for p in others:
        replies = press(core, p, "accept")
    [made] = [r for r in replies if r.thread]
    return core.duel_thread_created("g", made.duel, "d1") + core.tick(["g"])


def fell(core, name, did="⚔1"):
    fight = load_fight(core.store, "g", did)
    c = fight.enc.combatants[name]
    c.hp, c.knocked_out = 1, True
    c.conditions.add("unconscious")
    save_fight(core.store, "g", fight)


def play(core, **do):
    """One round in which everyone who can acts out `do` (player=action), Dodging by default."""
    fight = load_fight(core.store, "g", "⚔1")
    for p, name in fight.fighters.items():
        if fight.enc.combatants[name].conscious:
            core.command("g", p, "do", action=do.get(p, "dodge"))
    return core.tick(["g"])


def record(core, player):
    from isekai_dm.bot.profiles import load_profile
    return load_profile(core.store, "g", CAST[player])["duels"]


def test_a_challenge(core):
    [r] = challenge(core, "u2", "u3")
    assert not r.ephemeral and "Kaito (level 1 Rogue)" in r.text and "Rin (level 1 Wizard)" in r.text
    assert "<@u2>" in r.text and "<@u3>" in r.text and "Nothing is at stake" in r.text
    assert [b.label for b in r.buttons] == ["Accept", "Decline"]
    [half] = press(core, "u2", "accept")
    assert half.edit and "✅ Mira" in half.text and half.buttons and core.store.fights("g") == []
    [r] = press(core, "u3", "accept")
    assert r.edit and not r.buttons and r.duel == "⚔1" and r.thread == "⚔️ Kaito, Mira and Rin"
    posts = core.duel_thread_created("g", "⚔1", "d1")
    assert "<@u1>" in posts[0].text and all(p.channel == "d1" for p in posts)
    assert load_fight(core.store, "g", "⚔1").thread == "d1"


def test_a_decline_ends_it(core):
    challenge(core, "u2", "u3")
    [r] = press(core, "u3", "decline")
    assert r.edit and "Rin declines" in r.text and not r.buttons and core.store.duels("g") == []
    [r] = press(core, "u2", "accept")
    assert r.edit and "over" in r.text and core.store.fights("g") == []


def test_only_the_challenged_can_press(core):
    challenge(core, "u2")
    people(core, "u4")
    for who in ("u4", "u1"):
        assert press(core, who, "accept")[0].ephemeral
    assert core.button("h", "u2", "isekai:duel:g:⚔1:accept")[0].ephemeral
    assert core.button("g", "u2", "isekai:duel:g:⚔1:finish")[0].ephemeral
    assert core.store.load_duel("g", "⚔1")["status"] == "asked"


def test_who_can_be_challenged(core):
    people(core, "u1", "u2", "u3")
    for others, why in ((("u1",), "yourself"), (("u2", "u2"), "twice"), (("bot",), "has no character")):
        [r] = core.command("g", "u1", "duel_challenge", player=others[0],
                           **({"player2": others[1]} if len(others) > 1 else {}))
        assert r.ephemeral and why in r.text, r.text
    challenge(core, "u2")
    [r] = challenge(core, "u2", by="u3")
    assert r.ephemeral and "Mira already has a duel" in r.text
    [r] = challenge(core, "u3")
    assert r.ephemeral and "You already have a duel" in r.text


def test_nobody_in_a_fight_is_challenged(core):
    from isekai_dm.bot.fights import start_fight
    from tests.test_bot_fights import SPEC
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "here")
    start_fight(SRD, core.store, "g", "Lanterns", SPEC, random.Random(5), core.clock())
    [r] = challenge(core, "u2", by="u3")
    assert r.ephemeral and "Mira is in a fight" in r.text


def test_a_challenge_lapses(core):
    challenge(core, "u2")
    core.clock_.now += 601
    core.tick(["g"])
    [r] = press(core, "u2", "accept")
    assert r.edit and "over" in r.text and not r.buttons
    assert not challenge(core, "u2")[0].ephemeral                       # both are free again


def test_a_late_press_before_the_tick_is_refused_too(core):
    challenge(core, "u2")
    core.clock_.now += 601
    assert "over" in press(core, "u2", "accept")[0].text and core.store.duels("g") == []


def test_accepting_twice_at_once(core):
    from concurrent.futures import ThreadPoolExecutor
    challenge(core, "u2")
    with ThreadPoolExecutor(20) as pool:
        got = list(pool.map(lambda _: press(core, "u2", "accept"), range(20)))
    assert sum(1 for replies in got for r in replies if r.thread) == 1
    first = core.duel_thread_created("g", "⚔1", "d1")
    assert first and core.duel_thread_created("g", "⚔1", "d2") == []
    assert len(core.store.fights("g")) == 1


def test_a_thread_that_cannot_be_made(core):
    challenge(core, "u2")
    press(core, "u2", "accept")
    [r] = core.duel_abandoned("g", "⚔1")
    assert "called off" in r.text and core.store.duels("g") == []


def test_a_crash_before_the_thread_frees_both(core):
    challenge(core, "u2")
    press(core, "u2", "accept")
    core.clock_.now += 120
    core.tick(["g"])
    assert core.store.duels("g") == []


def test_the_last_one_standing(core):
    begin(core, "u2", "u3")
    fell(core, "Mira")
    play(core)
    assert load_fight(core.store, "g", "⚔1") is not None
    fell(core, "Rin")
    out = play(core)
    text = "\n".join(public(out))
    assert "🏁 Kaito wins the duel" in text and "Kaito: 1 duel won, 0 lost." in text and "Mira: 0 duels won, 1 lost." in text
    assert "📚 Kaito learned" in text and out[-1].archive
    assert core.store.duels("g") == [] and core.store.fights("g") == []
    assert "Duels: 1 won, 0 lost" in core.command("g", "u1", "status")[0].text
    assert "Duels:" not in "".join(r.text for r in (core.command("g", "u4", "pregen", name="Sora"),
                                                    core.command("g", "u4", "status"))[1])


def test_yielding(core):
    begin(core, "u2", "u3")
    [r] = core.command("g", "u3", "duel_yield")
    assert r.ephemeral
    out = core.tick(["g"])
    assert any("🏳️ Rin yields" in t for t in public(out)) and record(core, "u3") == {"won": 0, "lost": 1}
    assert set(load_fight(core.store, "g", "⚔1").fighters) == {"u1", "u2"}
    assert core.command("g", "u3", "move", square="B4")[0].text == "You're not in a fight."
    assert not core.command("g", "u3", "duel_yield")[0].text.startswith("🏳️")
    core.command("g", "u2", "duel_yield")
    assert "Kaito wins the duel" in "\n".join(public(core.tick(["g"])))
    assert record(core, "u1") == {"won": 1, "lost": 0} and record(core, "u2") == {"won": 0, "lost": 1}


def test_two_missed_rounds(core):
    begin(core, "u2")
    for i in range(2):
        core.command("g", "u1", "do", action="dodge")
        core.clock_.now += 121
        out = core.tick(["g"])
        assert any("Mira hesitates" in t for t in public(out))
        if i == 0:
            assert core.store.load_duel("g", "⚔1")["missed"]["u2"] == 1
    text = "\n".join(public(out))
    assert "Mira has missed two rounds" in text and "Kaito wins the duel" in text


def test_a_plan_resets_the_count(core):
    begin(core, "u2")
    core.command("g", "u1", "do", action="dodge")
    core.clock_.now += 121
    core.tick(["g"])
    play(core)
    assert core.store.load_duel("g", "⚔1")["missed"].get("u2", 0) == 0
    core.command("g", "u1", "do", action="dodge")
    core.clock_.now += 121
    core.tick(["g"])
    assert core.store.load_duel("g", "⚔1") is not None


def test_both_go_quiet(core):
    begin(core, "u2")
    for _ in range(3):
        core.clock_.now += 121
        out = core.tick(["g"])
        if core.store.duels("g") == []:
            break
    assert "nobody wins" in "\n".join(public(out)) and record(core, "u1") == record(core, "u2") == {"won": 0, "lost": 0}


def test_twenty_rounds(core):
    begin(core, "u2")
    for n in range(1, 21):
        assert load_fight(core.store, "g", "⚔1").round == n
        out = play(core)
    assert "nobody wins" in "\n".join(public(out)) and record(core, "u1") == {"won": 0, "lost": 0}


def test_the_party_needs_you(core):
    from isekai_dm.bot.fights import start_fight
    from tests.test_bot_fights import SPEC
    _party(core)
    begin(core, "u3")
    core.command("g", "u1", "here")
    core.command("g", "u2", "here")
    start_fight(SRD, core.store, "g", "Lanterns", SPEC, random.Random(5), core.clock())
    out = core.tick(["g"])
    assert "The duel is called off: Kaito's party is in a fight." in "\n".join(public(out))
    assert core.store.duels("g") == [] and record(core, "u1") == {"won": 0, "lost": 0}
    assert fight_of(core.store, "g", "u1", 0.0).party == "Lanterns"


def test_a_duelist_retires_or_leaves(core):
    _party(core)
    begin(core, "u2")
    core.command("g", "u2", "party_leave")
    core.tick(["g"])
    assert load_fight(core.store, "g", "⚔1") is not None
    core.button("g", "u2", "isekai:retire:g:u2:yes:Mira")
    out = core.tick(["g"])
    assert "Kaito wins the duel" in "\n".join(public(out))


def test_no_narration(core):
    core.dm.client = ScriptedClient([])
    begin(core, "u2")
    play(core)
    fell(core, "Mira")
    play(core)
    assert core.dm.client.requests == [] and core.store.duels("g") == []


def test_a_yield_while_the_round_plays(core):
    """The round is being played on the worker: the duel ends once, after it."""
    begin(core, "u2")
    core._rounds.add(("g", "⚔1"))
    core.command("g", "u2", "duel_yield")
    core.tick(["g"])
    assert load_fight(core.store, "g", "⚔1") is not None
    core._rounds.clear()
    assert "Kaito wins the duel" in "\n".join(public(core.tick(["g"])))


def test_a_restart_in_the_middle(core):
    begin(core, "u2")
    again = BotCore(core.store, SRD, Settings(), clock=core.clock_, rng=random.Random(2), client=OfflineClient())
    again.clock_ = core.clock_
    assert "Round" not in "".join(public(again.tick(["g"])))           # the prompt isn't posted twice
    play(again)
    assert load_fight(core.store, "g", "⚔1").round == 2


def test_an_old_profile_has_no_duels(core):
    people(core, "u1")
    core.store.update_profile("g", "Kaito", lambda p: p.pop("duels", None), default={})
    assert record(core, "u1") == {"won": 0, "lost": 0}


def test_taking_back_a_challenge(core):
    challenge(core, "u2", "u3")
    assert core.command("g", "u1", "duel_yield")[0].text == "The challenge is off."
    assert "over" in press(core, "u2", "accept")[0].text and core.store.duels("g") == []


def test_a_duelist_gone_before_the_answer(core):
    challenge(core, "u2")
    core.button("g", "u1", "isekai:retire:g:u1:yes:Kaito")
    assert "over" in press(core, "u2", "accept")[0].text and core.store.fights("g") == []


def test_one_who_leaves_lets_go(core):
    """A grapple and a hound don't outlast the duelist they belong to."""
    begin(core, "u2", "u3")
    fight = load_fight(core.store, "g", "⚔1")
    fight.enc.combatants["Rin"].grappling = "Mira"
    fight.enc.combatants["Mira"].conditions.add("grappled")
    fight.enc.leave("Rin")
    assert "grappled" not in fight.enc.combatants["Mira"].conditions and "Rin" not in fight.enc.board.positions


def test_the_duels_log_stays_out_of_every_party(core):
    begin(core, "u2")
    play(core)
    assert core.store.read_log("g", "⚔1") == []


def test_a_target_who_has_yielded(core, caplog):
    begin(core, "u2", "u3")
    core.command("g", "u3", "cast", spell="Magic Missile", target="Mira")
    core.command("g", "u1", "do", action="dodge")
    core.command("g", "u2", "do", action="dodge")
    core.command("g", "u2", "duel_yield")
    text = "\n".join(public(core.tick(["g"])))
    assert "Mira has left the fight" in text and "went wrong" not in text and "KeyError" not in caplog.text
