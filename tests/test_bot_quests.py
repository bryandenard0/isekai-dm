"""The quest board (Plan 17): quests, their groups, and whose adventure a command is about."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.parties import create_party, party_of, playing_with, quest_group, title_of
from isekai_dm.bot.places import arrive
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.shops import open_shop
from isekai_dm.bot.store import SqliteStore

G = "g"
P1, P2, P3 = "101", "102", "103"


class Clock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def core(srd, clock):
    core = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(7), primer="Aetheris.")
    for p, who in ((P1, "Kaito"), (P2, "Mira"), (P3, "Sora")):
        core.command(G, p, "pregen", name=who)
        graduate(core, p)
    return core


def graduate(core, player):
    change_profile(core.store, G, core.store.character_of(G, player).name, lambda p: p.update(graduated=True))


def quest(core, kind="adventure", status="on", members=(P1,), **more):
    """A quest with these players in it, as Task 4's joining would leave it."""
    store = core.store
    n = store.next_quest_id(G)
    q = {"id": n, "title": "The Bell Under the Quay", "kind": kind, "difficulty": "normal", "giver": "Old Wen",
         "place": "Saltmere", "hook": "A bell rings under the water at night.", "goal": "Silence the bell.",
         "secret": "Wen's brother rings it.", "status": status, "by": "board", "at": core.clock(), "message": None,
         "fights": 0, "outcome": None, "owed": {}, **more}
    store.save_quest(G, q)
    if members:
        store.save_party(G, {"name": f"❖{n}", "quest": n, "title": q["title"], "leader": members[0],
                             "members": list(members), "invites": [], "thread": "quest-thread"})
    return q


def campaign(core, *players, name="Lanterns"):
    create_party(core.store, G, players[0], name)
    party = core.store.load_party(G, name)
    party["members"], party["thread"] = list(players), "party-thread"
    core.store.save_party(G, party)
    return party


def session(core, name, players):
    core.store.save_session(G, name, {"started": core.clock(), "last": core.clock(), "players": list(players),
                                      "messages": 0})


def texts(replies):
    return "\n".join(r.text for r in replies)


# --- whose adventure this is -----------------------------------------------------------------------------
def test_two_groups(core):
    campaign(core, P1, P2)
    q = quest(core, status="open", members=(P1, P3))
    s = core.store
    assert party_of(s, G, P1)["name"] == playing_with(s, G, P1)["name"] == "Lanterns"
    assert quest_group(s, G, P1)["quest"] == q["id"]
    s.save_quest(G, {**q, "status": "on"})
    assert party_of(s, G, P1)["name"] == "Lanterns" and playing_with(s, G, P1)["quest"] == q["id"]
    s.save_quest(G, {**q, "status": "ended"})
    assert playing_with(s, G, P1)["name"] == "Lanterns" and quest_group(s, G, P1) is None


def test_no_party_needed(core):
    q = quest(core)
    assert party_of(core.store, G, P1) is None
    assert playing_with(core.store, G, P1)["quest"] == q["id"]
    assert create_party(core.store, G, P1, "Lanterns")["name"] == "Lanterns"


def test_the_right_shop(core, srd):
    campaign(core, P1, P2)
    quest(core, members=(P1, P3))
    session(core, "❖1", (P1, P3))
    session(core, "Lanterns", (P2,))
    open_shop(srd, core.store, G, "❖1", {"name": "Quay Goods", "place": "Saltmere", "size": "village"},
              random.Random(1))
    assert "Quay Goods" in texts(core.command(G, P1, "shop"))
    assert "Quay Goods" not in texts(core.command(G, P2, "shop"))


def test_the_right_map(core):
    campaign(core, P1, P2)
    quest(core, members=(P1, P3))
    spot = {"kind": "settlement", "look": "Grey stone.", "inside": "", "from": "", "direction": "", "distance": "",
            "nearby": [], "show": False}
    arrive(core.store, G, "Lanterns", {**spot, "name": "Harrow"}, 1.0)
    arrive(core.store, G, "❖1", {**spot, "name": "Saltmere"}, 1.0)
    assert "Saltmere" in texts(core.command(G, P1, "map", view="text"))
    assert "Harrow" not in texts(core.command(G, P1, "map", view="text"))
    assert "Harrow" in texts(core.command(G, P2, "map", view="text"))


def test_the_right_friends(core):
    campaign(core, P1, P2)
    quest(core, members=(P1, P3))
    core.store.update_character(G, P1, lambda ch: replace(ch, copper=1000))
    given = core.command(G, P1, "item_pay", amount="2", to="Sora")
    assert given[-1].channel == "quest-thread"
    assert "isn't in your party" in texts(core.command(G, P1, "item_pay", amount="2", to="Mira"))


def test_campaign_commands(core):
    quest(core, members=(P1, P3))
    for command in ("party_roster", "here", "session_start", "session_end", "party_leave"):
        assert "not in a party" in texts(core.command(G, P1, command)), command
    assert quest_group(core.store, G, P1)["members"] == [P1, P3]


def test_the_mark(core):
    for name in ("❖12", "The ❖"):
        with pytest.raises(BotError, match="❖"):
            create_party(core.store, G, P1, name)


def test_death_and_retiring(core):
    from isekai_dm.bot.death import leave_the_world
    campaign(core, P1, P2)
    quest(core, members=(P1, P3))
    leave_the_world(core.store, G, P1, "Kaito", core.clock(), "✝ Kaito fell in battle.")
    assert party_of(core.store, G, P1) is None and quest_group(core.store, G, P1) is None
    assert core.store.load_party(G, "Lanterns")["members"] == [P2]
    assert core.store.load_party(G, "❖1")["members"] == [P3]
    assert "Kaito fell" in core.store.read_log(G, "❖1")[-1].text


def test_names_shown(core):
    quest(core)
    assert title_of(core.store.load_party(G, "❖1")) == "The Bell Under the Quay"
    assert title_of(campaign(core, P2)) == "Lanterns"


def test_a_quest_does_not_pause_like_a_session(core, clock):
    from isekai_dm.bot.sessions import check_pauses
    quest(core)
    session(core, "❖1", (P1,))
    assert check_pauses(core.store, G, clock.t + 9_999) == []


def test_ids_are_never_reused(core):
    a = quest(core, members=())
    core.store.delete_quest(G, a["id"])
    b = quest(core, members=())
    assert (a["id"], b["id"]) == ("1", "2")
    for _ in range(9):
        quest(core, members=())
    assert [q["id"] for q in core.store.quests(G)] == [str(n) for n in range(2, 12)]
    assert core.store.load_quest(G, "1") is None and core.store.quests("other") == []


def test_old_backup(core):
    quest(core)
    data = export_all(core.store, 1.0)
    again = SqliteStore()
    import_all(again, data)
    assert again.quests(G) == core.store.quests(G) and again.next_quest_id(G) == "2"
    data["tables"].pop("quests")
    old = SqliteStore()
    import_all(old, data)
    assert old.quests(G) == []
