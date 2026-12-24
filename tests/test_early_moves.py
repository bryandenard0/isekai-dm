"""Messages sent while the DM is still setting up a fight count as moves, and the DM is told when a fight is on."""
from test_bot_core import FIGHT, _fight, _party, _steps, core  # noqa: F401

from isekai_dm.ai.client import OfflineClient, ScriptedClient, Usage, text_result, tool_result
from isekai_dm.bot.fights import fight_note, load_fight, set_plan

ON = "## A fight is on"


class Typing(ScriptedClient):
    """The players in `said` post while the first reply is being written."""
    core = said = None

    def respond(self, request):
        said, self.said = self.said, None
        for player, text in said or ():
            self.core.message("g", player, "t9", text)
        return super().respond(request)


def _early(core, said, *more):  # noqa: F811
    """A story turn starts a fight while `said` is posted; then their batch comes due. Its replies."""
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.dm.client = OfflineClient()
    core.tick(["g"])
    core.dm.client = client = Typing([tool_result("", ("f1", FIGHT, "start_fight"), usage=Usage(10, 5)),
                                      text_result("Steel flashes.", Usage(10, 5)), *more])
    core.message("g", "u1", "t9", "We walk on.")
    client.core, client.said = core, said
    core.clock_.now += 30
    assert core.tick(["g"])[-1].text.startswith("Round 1.")
    core.clock_.now += 30
    return core.tick(["g"])


def test_a_message_sent_while_the_fight_is_set_up_is_a_move(core):  # noqa: F811
    [r] = _early(core, [("u2", "I dodge behind the reeds!")], _steps({"kind": "dodge"}))
    assert r.text == "📝 Mira: dodge." and r.channel == "t9"
    assert load_fight(core.store, "g", "Lanterns").plans == {"Mira": [{"kind": "dodge"}]}
    assert core.dm.client.requests[-1].output_schema is not None       # read as a plan, not answered as story


def test_everyone_who_wrote_early_gets_their_move_and_one_call_each(core):  # noqa: F811
    out = _early(core, [("u1", "I draw my katana"), ("u2", "I dodge"), ("u1", "and dash at it!")],
                 _steps({"kind": "dash"}), _steps({"kind": "dodge"}))
    assert [r.text for r in out] == ["📝 Kaito: dash.", "📝 Mira: dodge."]
    kaito, mira = (r.messages[0]["content"] for r in core.dm.client.requests[-2:])
    assert "I draw my katana\nand dash at it!" in kaito and "I dodge" not in kaito
    assert "I dodge" in mira


def test_early_talk_that_is_no_move_is_left_alone(core):  # noqa: F811
    assert _early(core, [("u2", "What a lovely road.")], _steps()) == []
    assert load_fight(core.store, "g", "Lanterns").plans == {}


def test_early_table_talk_costs_no_call(core):  # noqa: F811
    assert _early(core, [("u2", "(brb, pizza)")]) == []
    assert len(core.dm.client.requests) == 2


def test_an_early_move_that_cant_be_done_says_why(core):  # noqa: F811
    [r] = _early(core, [("u2", "I hit the dragon")], _steps({"kind": "attack", "target": "the dragon"}))
    assert r.text == "There's no the dragon on the board."


def test_an_early_message_never_replaces_a_plan_made_since(core):  # noqa: F811
    _fight(core, _steps({"kind": "dash"}))
    set_plan(core.store, "g", load_fight(core.store, "g", "Lanterns"), "u2", [{"kind": "dodge"}])
    core.batcher.add("t9", "Mira", "I dash!", core.clock_.now, player="u2")
    core._where["t9"] = ("g", "Lanterns")
    core.clock_.now += 30
    assert core.tick(["g"]) == []
    assert load_fight(core.store, "g", "Lanterns").plans == {"Mira": [{"kind": "dodge"}]}


def test_without_a_fight_the_messages_are_still_story(core):  # noqa: F811
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.dm.client = client = ScriptedClient([text_result("Dawn.", Usage(1, 1)), text_result("A road.", Usage(1, 1))])
    core.tick(["g"])
    core.message("g", "u2", "t9", "We walk on.")
    core.clock_.now += 30
    assert core.tick(["g"])[0].text == "A road."
    assert "Mira: We walk on." in client.requests[-1].messages[0]["content"]
    assert ON not in client.requests[-1].messages[0]["content"]


def test_the_dm_is_told_a_fight_is_on(core):  # noqa: F811
    _fight(core)
    core.command("g", "u1", "session_end")
    core.store.delete_wrapup("g", "Lanterns")
    core.dm.client = client = ScriptedClient([text_result("The goblin circles.", Usage(10, 5))])
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    told = client.requests[-1].messages[0]["content"]
    note = told[told.index(ON):told.index("Open the session with a scene")]
    assert "round 1" in note and "Goblin Warrior 1" in note
    assert "never say the fight is over" in note


def test_the_note_lists_only_the_foes_still_up(core):  # noqa: F811
    _fight(core)
    fight = load_fight(core.store, "g", "Lanterns")
    assert "Goblin Warrior 1" in fight_note(fight) and "Kaito" not in fight_note(fight)
    fight.enc.combatants["goblin-warrior-1"].dead = True
    assert "Goblin Warrior 1" not in fight_note(fight)
