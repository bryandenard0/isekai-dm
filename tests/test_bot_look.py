"""The DM's two place tools in a turn, the scenes they ask for, and /look (Plan 16b)."""
import asyncio
import random
import threading
from types import SimpleNamespace

import pytest

from isekai_dm.ai.client import ScriptedClient, text_result, tool_result
from isekai_dm.ai.painter import FakePainter, NoCredit, PainterError
from isekai_dm.ai.primer import dm_rules
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.gallery import open_gallery
from isekai_dm.bot.places import arrive
from isekai_dm.bot.store import SqliteStore
from isekai_dm.srd import load_srd

LOOK = "A walled harbor town of grey stone."
FIGHT = {"enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}], "size": [8, 8],
         "terrain": [{"kind": "wall", "squares": ["D4", "D5"]}], "party_start": ["A4", "A5"], "light": "bright",
         "surprise": "none", "reason": "A goblin leaps from the reeds."}


@pytest.fixture(scope="module")
def srd():
    return load_srd()


def scene(name="Saltmere", show=False, **more):
    return ("p1", {"name": name, "kind": "settlement", "look": LOOK, "inside": "", "from": "", "direction": "",
                   "distance": "", "nearby": [], "show": show, **more}, "set_scene")


def burned(name="Saltmere", show=False, **more):
    return ("p2", {"name": name, "what": "Raiders burned it.", "kind": "ruin", "look": "Black timbers over cold ash.",
                   "show": show, **more}, "change_place")


class Table:
    """A party of one in session, with a scripted DM and a fake painter."""

    def __init__(self, srd, folder, painter=None):
        self.now = 1000.0
        self.core = BotCore(SqliteStore(), srd, Settings(batch_seconds=0), clock=lambda: self.now, rng=random.Random(1),
                            client=ScriptedClient([]), primer="PRIMER", senpai=(), gallery=open_gallery(str(folder)),
                            painter=painter or FakePainter())
        for n, (player, name, party) in enumerate((("1", "Kaito", "Lanterns"), ("2", "Mira", "Ravens"))):
            self.core.command("7", player, "pregen", name=name)
            self.core.command("7", player, "party_create", name=party)
            self.core.thread_created("7", party, str(9 + n))
            self.start(player)
        self.core._openings.clear()

    def start(self, player="1"):
        self.core.command("7", player, "session_start")

    def turn(self, *script, text="I look around.", player="1", thread="9"):
        """One batch of chat, answered with these scripted results."""
        self.core.dm.client = self.client = ScriptedClient(list(script))
        self.now += 10
        self.core.message("7", player, thread, text)
        self.now += 60
        return self.core.tick(["7"])

    def jobs(self, replies):
        return [r.job for r in replies if r.job]

    def prompt(self, n=0):
        return self.client.requests[n].messages[0]["content"]

    def answer(self, n=1):
        return self.client.requests[n].messages[-1]["content"][0]

    def look(self, player="1"):
        return self.core.command("7", player, "look")

    def place(self, key="saltmere"):
        return self.core.store.load_place("7", key)


@pytest.fixture
def t(srd, tmp_path):
    return Table(srd, tmp_path)


SAY = text_result("Gulls wheel over the walls.")


# --- the tools in a turn -----------------------------------------------------------------------------------
def test_the_tool(t):
    t.turn(tool_result("", scene()), SAY)
    assert "set_scene" in t.prompt()                                 # no place yet: the DM is told to record one
    assert not t.answer()["is_error"] and t.place()["look"] == LOOK
    before = t.client.requests[0].system
    t.turn(SAY)
    assert "## Where they are" in t.prompt() and LOOK in t.prompt() and "set_scene" not in t.prompt()
    assert t.client.requests[0].system == before


def test_a_known_place(t):
    t.turn(tool_result("", scene()), SAY)
    t.turn(tool_result("", scene(look="Not this.")), SAY, player="2", thread="10")
    assert LOOK in t.answer()["content"] and "Not this" not in t.answer()["content"]


def test_refused(t):
    replies = t.turn(tool_result("", scene(kind="palace")), SAY)
    assert t.answer()["is_error"] and "settlement" in t.answer()["content"]
    assert [r.text for r in replies] == ["Gulls wheel over the walls."] and t.place() is None


def test_a_change(t):
    t.turn(tool_result("", scene()), SAY)
    t.turn(tool_result("", scene(name="Old Mill")), SAY, player="2", thread="10")
    t.turn(tool_result("", scene()), SAY, player="2", thread="10")
    replies = t.turn(tool_result("", burned()), text_result("Smoke."))
    assert [r.text for r in replies] == ["🗺️ Saltmere has changed: Raiders burned it.", "Smoke."]
    t.turn(SAY)
    assert "Black timbers" in t.prompt() and LOOK not in t.prompt()
    t.turn(SAY, player="2", thread="10")                              # the other party is standing in it
    assert "Black timbers" in t.prompt() and "Raiders burned it." in t.prompt()


def test_news_on_the_way_back(t):
    t.turn(tool_result("", scene()), SAY, player="2", thread="10")
    t.turn(tool_result("", scene(name="Old Mill")), SAY, player="2", thread="10")
    t.turn(tool_result("", scene()), tool_result("", burned()), SAY)
    t.turn(tool_result("", scene()), SAY, player="2", thread="10")
    assert "Raiders burned it." in t.answer()["content"]


def test_not_in_a_fight(t):
    t.turn(tool_result("", ("f1", FIGHT, "start_fight")), SAY)
    assert t.core.store.load_fight("7", "Lanterns")
    before = [x["name"] for x in t.client.requests[0].tools]
    assert "set_scene" in before and "change_place" in before
    t.core.dm.client = client = ScriptedClient([SAY])
    t.core.dm.turn("7", "Lanterns", ["Kaito: hm"])
    now = [x["name"] for x in client.requests[0].tools]
    assert "set_scene" not in now and "change_place" not in now
    assert "set_scene" not in client.requests[0].messages[0]["content"]


def test_the_schemas():
    from isekai_dm.ai.place_tool import CHANGE_TOOL, PLACE_TOOL
    from isekai_dm.bot.places import DIRECTIONS, DISTANCES, KINDS
    for tool in (PLACE_TOOL, CHANGE_TOOL):
        schema = tool["input_schema"]
        assert tool["strict"] and schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        assert schema["properties"]["kind"]["enum"] == list(KINDS)
    nearby = PLACE_TOOL["input_schema"]["properties"]["nearby"]["items"]
    assert nearby["properties"]["direction"]["enum"] == list(DIRECTIONS)
    assert nearby["properties"]["distance"]["enum"] == list(DISTANCES)
    assert nearby["additionalProperties"] is False and set(nearby["required"]) == set(nearby["properties"])


def test_the_word_cap():
    rules = dm_rules()
    assert "set_scene" in rules and "change_place" in rules and len(rules.split()) < 1200


# --- scenes ------------------------------------------------------------------------------------------------
def test_show(t):
    replies = t.turn(tool_result("", scene(show=True)), SAY)
    [job] = t.jobs(replies)
    assert replies[-1].text == "Gulls wheel over the walls." and job.thread == "9"
    [posted] = t.core.paint(job)
    assert (posted.text, posted.channel) == ("🖼️ **Saltmere**", "9") and posted.image
    assert t.turn(tool_result("", scene(show=True)), SAY)[-1].text == "Gulls wheel over the walls."      # once a session
    # another party gets it at once, unpainted again
    replies = t.turn(tool_result("", scene(show=True)), SAY, player="2", thread="10")
    assert replies[-1].text == "🖼️ **Saltmere**" and replies[-1].image and not t.jobs(replies)
    assert replies[-1].channel == "10" and len(t.core.painter.prompts) == 1


def test_a_changed_place_is_shown_again(t):
    t.core.paint(*t.jobs(t.turn(tool_result("", scene(show=True)), SAY)))
    [job] = t.jobs(t.turn(tool_result("", burned(show=True)), SAY))
    assert "Black timbers" in job.prompt
    assert t.core.paint(job)[0].image


def test_the_last_place_of_a_turn(t):
    replies = t.turn(tool_result("", scene(show=True), ("p3", {**scene("Gull Inn")[1], "show": True}, "set_scene")), SAY)
    assert [j.name for j in t.jobs(replies)] == ["Gull Inn"]


def test_they_moved_on(t):
    [job] = t.jobs(t.turn(tool_result("", scene(show=True)), SAY))
    t.turn(tool_result("", scene(name="Old Mill")), SAY)
    assert t.core.paint(job)[0].text == "🖼️ **Saltmere**"


def test_a_failed_scene_is_quiet(t):
    class Broken:
        def paint(self, prompt, who=""):
            raise PainterError("down")
    t.core.painter = Broken()
    [job] = t.jobs(t.turn(tool_result("", scene(show=True)), SAY))
    assert t.core.paint(job) == []
    [asked] = t.jobs(t.look())
    [told] = t.core.paint(asked)
    assert told.ephemeral and "lost" in told.text


def test_a_scene_nobody_asked_for_still_tells_the_admins_the_account_is_empty(t):
    class Broke:
        def paint(self, prompt, who=""):
            raise NoCredit("x")
    t.core.painter = Broke()
    [job] = t.jobs(t.turn(tool_result("", scene(show=True)), SAY))
    [alert] = t.core.paint(job)
    assert alert.admin and alert.server == job.server and "credit" in alert.text
    [asked] = t.jobs(t.look())
    [told] = t.core.paint(asked)
    assert told.ephemeral and not told.admin and "An admin has been told" in told.text


def test_without_a_painter(t):
    t.core.painter = None
    assert not t.jobs(t.turn(tool_result("", scene(show=True)), SAY))
    [r] = t.look()
    assert LOOK in r.text and r.image is None and r.job is None


# --- /look --------------------------------------------------------------------------------------------------
def test_look(t):
    [r] = t.look()
    assert r.ephemeral and "hasn't said" in r.text and r.job is None
    t.turn(tool_result("", scene(nearby=[{"name": "Old Mill", "kind": "building", "direction": "north",
                                          "distance": "near"}])), SAY)
    [r] = t.look()
    assert r.ephemeral and LOOK in r.text and "Old Mill lies north, near." in r.text and "painting" in r.text
    [again] = t.look()
    assert again.job is None and "already" in again.text
    [posted] = t.core.paint(r.job)
    assert posted.channel == "9" and posted.image
    [r] = t.look()
    assert r.image and r.job is None and r.image_name == "place.png"
    assert not t.turn(tool_result("", scene(show=True)), SAY)[-1].image         # the thread has seen it


def test_look_with_no_scenes_left(t):
    for name in ("Saltmere", "Old Mill", "Glass Tower"):
        t.core.paint(*t.jobs(t.turn(tool_result("", scene(name=name, show=True)), SAY)))
    replies = t.turn(tool_result("", scene(name="Drowned Chapel", show=True)), SAY)
    assert not t.jobs(replies) and replies[-1].text == "Gulls wheel over the walls."
    [r] = t.look()
    assert "3 places this session" in r.text and LOOK in r.text and r.job is None


def test_look_between_sessions(t):
    t.turn(tool_result("", scene()), SAY)
    t.core.command("7", "1", "session_end")
    [r] = t.look()
    assert LOOK in r.text and r.job is None and "during a session" in r.text


def test_look_without_a_party(t):
    [r] = t.look("3")
    assert "not in a party" in r.text and r.ephemeral


def test_a_restart_gives_scenes_back(t, srd, tmp_path):
    t.turn(tool_result("", scene(show=True)), SAY)
    assert t.place()["painting"]
    again = BotCore(t.core.store, srd, Settings(), clock=lambda: t.now, client=ScriptedClient([]), senpai=(),
                    gallery=t.core.gallery, painter=FakePainter())
    again.due(["7"])
    assert t.place()["painting"] is None and t.core.store.load_session("7", "Lanterns")["scenes"] == 0


# --- in Discord -------------------------------------------------------------------------------------------
def test_the_story_goes_on(t):
    """A painting asked for by a DM turn holds up neither the tick nor the next turn."""
    from isekai_dm.bot import discord_app
    release, started, fake = threading.Event(), threading.Event(), FakePainter()

    class Slow:
        def paint(self, prompt, who=""):
            started.set()
            assert release.wait(10)
            self.thread = threading.current_thread().name
            return fake.paint(prompt, who)
    t.core.painter = slow = Slow()
    sent = []

    class Channel:
        async def send(self, content, view=None, file=None):
            sent.append((content, file is not None))
    client = SimpleNamespace(core=t.core, get_channel=lambda cid: Channel())

    async def chat(*script):
        t.core.dm.client = ScriptedClient(list(script))
        t.now += 10
        t.core.message("7", "1", "9", "I look around.")
        t.now += 60
        await asyncio.wait_for(discord_app.tick_once(client, ["7"]), 5)

    async def main():
        await chat(tool_result("", scene(show=True)), SAY)
        await asyncio.to_thread(started.wait, 5)
        await chat(text_result("The bell tolls."))
        assert sent == [("Gulls wheel over the walls.", False), ("The bell tolls.", False)]
        release.set()
        while discord_app.PAINTINGS:
            await asyncio.sleep(0.01)
    asyncio.run(main())
    assert sent[-1] == ("🖼️ **Saltmere**", True) and slow.thread.startswith("artist")


def test_a_lost_post_still_paints(t):
    """The scene was counted, so it's painted and kept even if the DM's own post couldn't be sent."""
    from isekai_dm.bot import discord_app
    replies = t.turn(tool_result("", scene(show=True)), SAY)

    class Gone:
        async def send(self, content, view=None, file=None):
            raise RuntimeError("no such thread")
    client = SimpleNamespace(core=t.core, get_channel=lambda cid: Gone())

    async def main():
        with pytest.raises(RuntimeError):
            await discord_app.post_replies(client, replies)
        while discord_app.PAINTINGS:
            await asyncio.sleep(0.01)
    asyncio.run(main())
    assert t.place()["picture"]


def test_arrivals_from_elsewhere_dont_matter(t):
    arrive(t.core.store, "7", "Ravens", {"name": "Glass Tower", "kind": "building", "look": "Glass."}, 1.0)
    t.turn(SAY)
    assert "Glass Tower" not in t.prompt()


# --- /admin place -------------------------------------------------------------------------------------------
def admin(t, command, **args):
    return t.core.command("7", "1", f"admin_place_{command}", is_admin=True, **args)


def files(t):
    return sorted(p.stem for p in t.core.gallery._files._path.rglob("*.png"))


def painted(t):
    t.core.paint(*t.jobs(t.turn(tool_result("", scene(show=True)), SAY)))


def test_edit(t):
    painted(t)
    [r] = admin(t, "edit", name="the town of saltmere", look="White towers over a green bay.")
    assert r.ephemeral and "Saltmere" in r.text
    t.turn(SAY)
    assert "White towers" in t.prompt() and LOOK not in t.prompt() and t.place()["picture"]
    [r] = admin(t, "edit", name="Saltmere", look="word " * 41)
    assert "40 words" in r.text and "White towers" in t.place()["look"]


def test_repaint(t):
    painted(t)
    first = t.place()["picture"]
    [r] = admin(t, "repaint", name="Saltmere")
    assert r.ephemeral and r.job and t.place()["picture"] == first
    [shown] = t.core.paint(r.job)
    assert shown.ephemeral and shown.image and files(t) == [r.job.id]
    assert t.core.store.load_session("7", "Lanterns")["scenes"] == 1              # none of the party's three
    t.core.painter = None
    assert "artist" in admin(t, "repaint", name="Saltmere")[0].text


def test_undo_from_discord(t):
    painted(t)
    first = t.place()["picture"]
    t.core.paint(*t.jobs(t.turn(tool_result("", burned(show=True)), SAY)))
    [r] = admin(t, "undo", name="Saltmere")
    assert r.ephemeral and LOOK in r.text and t.place()["picture"] == first and files(t) == [first]
    assert "hasn't changed" in admin(t, "undo", name="Saltmere")[0].text


def test_remove(t):
    painted(t)
    t.core.paint(*t.jobs(t.turn(tool_result("", burned(show=True)), SAY)))
    t.turn(tool_result("", scene("Gull Inn", inside="Saltmere"),
                       ("p4", {**scene("Old Mill")[1], "from": "Saltmere", "direction": "north", "distance": "near"},
                        "set_scene")), SAY)
    t.turn(tool_result("", scene()), SAY)
    assert len(files(t)) == 2
    [r] = admin(t, "remove", name="Saltmere")
    assert r.ephemeral and "Saltmere" in r.text and files(t) == [] and t.place() is None
    travels = t.core.store.load_travels("7", "Lanterns")
    assert travels["here"] is None and set(travels["known"]) == {"gull inn", "old mill"} and "saltmere" not in travels["seen"]
    assert t.place("gull inn")["inside"] is None and t.place("old mill")["links"] == []
    assert t.core.store.load_entry("7", "What became of Saltmere") is None
    assert t.core.command("7", "1", "map")[0].image
    t.turn(SAY)
    assert "set_scene" in t.prompt()


def test_admins_only(t):
    painted(t)
    for command, args in (("edit", {"look": "x"}), ("repaint", {}), ("undo", {}), ("remove", {})):
        [r] = t.core.command("7", "1", f"admin_place_{command}", name="Saltmere", **args)
        assert r.ephemeral and r.job is None
    assert t.place()["look"] == LOOK


def test_close_names(t):
    painted(t)
    assert "Did you mean Saltmere?" in admin(t, "remove", name="Saltmeer")[0].text and t.place()
    assert "no place called Zzz" in admin(t, "undo", name="Zzz")[0].text


def test_an_inn_in_a_burned_town(t):
    """The DM is told until it says what became of the inn."""
    t.turn(tool_result("", scene()), SAY)
    t.turn(tool_result("", scene("Gull Inn", inside="Saltmere")), SAY)
    t.turn(tool_result("", burned()), SAY)
    t.turn(SAY)
    assert "call change_place for Gull Inn" in t.prompt()
    t.turn(tool_result("", scene("Gull Inn")), SAY)
    assert "Raiders burned it." in t.answer()["content"] and "change_place" in t.answer()["content"]
    assert "change_place" not in t.look()[0].text and "Raiders burned it." in t.look()[0].text
    t.turn(tool_result("", burned("Gull Inn")), SAY)
    t.turn(SAY)
    assert "call change_place" not in t.prompt()


def test_replies_fit_discord(t):
    painted(t)
    long = "x" * 3000
    for command, args in (("undo", {"name": long}), ("edit", {"name": "Saltmere", "look": " ".join(["w" * 60] * 39)})):
        assert all(len(r.text) <= 2000 for r in admin(t, command, **args))
    assert all(len(r.text) <= 2000 for r in t.core.command("7", "1", "map", place=long))


def test_a_map_of_what_is_deep_inside(t):
    """The party heard of the vault, but not of the keep it's in."""
    store = t.core.store
    for call in (scene("Keep", inside="Saltmere"), scene("Vault", inside="Keep")):
        assert not arrive(store, "7", "Ravens", call[1], 1.0).error
    t.turn(tool_result("", scene("Saltmere")), SAY)
    store.update_travels("7", "Lanterns", lambda x: x["known"].update(vault="heard"))
    assert t.core.map_choices("7", "1", "") == ["Saltmere"]
    assert "Vault" in t.core.command("7", "1", "map", place="Saltmere", view="text")[0].text
