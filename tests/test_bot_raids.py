"""Raids (Plan 18): the seat that waits, the call, the fights, and what a raid leaves behind."""
import pytest
import raidkit
from raidkit import DAY, NEWCOMER, RAIDERS, members, press, raid, raid_text, seated
from test_bot_quests import G, campaign, graduate, texts
from test_quest_play import join, opened, post, status

from isekai_dm.bot import BotError
from isekai_dm.bot import quests as qs
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.parties import party_of, playing_with, quest_group, raid_seat
from isekai_dm.bot.store import SqliteStore

core, clock = raidkit.core, raidkit.clock          # its fixtures
P1, P2, P3, P4, P5, P6, P7, P8 = RAIDERS


# --- on the board ----------------------------------------------------------------------------------------------
def wants_raid(core):
    return (qs.RAID, "hard") in qs.wanted(core.store, G, core.clock())


def test_one_raid(core, clock):
    assert len(qs.wanted(core.store, G, clock())) == 9 and wants_raid(core)
    n = raid(core)
    assert not wants_raid(core)
    with pytest.raises(BotError, match="one raid at a time"):
        raid(core, "Another")
    for state in ("starting", "on"):
        core.store.save_quest(G, {**core.store.load_quest(G, n), "status": state, "since": clock()})
        assert not wants_raid(core)
    core.store.save_quest(G, {**core.store.load_quest(G, n), "status": "ended", "outcome": "success", "at": clock()})
    clock.t += qs.RAID_REST - 1
    assert not wants_raid(core)
    clock.t += 1
    assert wants_raid(core)


def test_the_boss_kinds_take_turns(core, clock):
    kinds = []
    for i in range(6):
        kinds.append(qs.next_boss(core.store, G))
        n = raid(core, f"Raid {i}", boss=kinds[-1])
        core.store.save_quest(G, {**core.store.load_quest(G, n), "status": "ended", "at": clock()})
        clock.t += 100 * DAY                       # by then the board has forgotten the last one
        qs.expire(core.store, G, clock())
    assert kinds == [*qs.BOSS_KINDS, qs.BOSS_KINDS[0]]


def test_a_raid_needs_its_boss(core):
    for bad in ({"boss": "dragon"}, {"boss_name": " "}):
        with pytest.raises(BotError, match="boss"):
            raid(core, **bad)
    with pytest.raises(BotError, match="raid is hard"):
        qs.add_quest(core.store, G, {**raid_text(), "kind": "raid", "difficulty": "easy", "boss": "giant"}, "board",
                     core.clock())
    n = raid(core, boss_name="Grist " * 20)
    assert len(core.store.load_quest(G, n)["boss_name"]) <= 60


# --- a seat that waits -------------------------------------------------------------------------------------------
def test_a_seat_blocks_nothing(core):
    n = seated(core, 1)
    solo = post(core, "solo")
    opened(core, join(core, P1, solo))
    assert quest_group(core.store, G, P1)["quest"] == solo and raid_seat(core.store, G, P1)["quest"] == n
    assert playing_with(core.store, G, P1)["quest"] == solo
    press(core, P2, n)
    core.command(G, P1, "quest_leave")
    assert members(core, n) == [P1, P2] and members(core, solo) == []
    assert quest_group(core.store, G, P1) is None
    solo = post(core, "solo", title="The Cart")
    opened(core, join(core, P3, solo))
    press(core, P3, n)                             # and the other way round
    assert members(core, n) == [P1, P2, P3]


def test_joining_a_raid(core, aria):
    campaign(core, P1, P2)
    campaign(core, P3, P4, name="Owls")
    n = raid(core)
    asked = join(core, P1, n)
    assert asked[0].ephemeral and "die" in asked[0].text and members(core, n) == []
    assert "aren't your" in texts(press(core, P2, n, f"sure:{P1}")) or members(core, n) == []
    for p in RAIDERS:
        assert not any(r.thread for r in press(core, p, n))
    assert members(core, n) == RAIDERS and status(core, n)[0] == "open"
    assert "already" in texts(press(core, P1, n))
    core.store.save_character(G, NEWCOMER, aria)
    assert "for graduates" in texts(join(core, NEWCOMER, n))
    graduate(core, NEWCOMER)
    assert "full" in texts(press(core, NEWCOMER, n)) and members(core, n) == RAIDERS
    assert party_of(core.store, G, P1)["name"] == "Lanterns" == playing_with(core.store, G, P1)["name"]


def test_leaving_a_seat(core):
    n = seated(core, 2)
    solo = post(core, "solo")
    opened(core, join(core, P1, solo))
    out = press(core, P1, n, "leave")               # the button is for the raid, whatever else they're on
    assert members(core, n) == [P2] and members(core, solo) == [P1]
    assert out[-1].board == n and "Mira" in out[-1].text and "Kaito" not in out[-1].text
    assert "haven't joined" in texts(press(core, P1, n, "leave"))
    assert "left The Quarry King" in texts(core.command(G, P2, "quest_leave"))
    assert core.store.load_party(G, f"❖{n}") is None and status(core, n)[0] == "open"


def test_dying_gives_up_both(core):
    n = seated(core, 2)
    both = post(core)
    join(core, P1, both)
    out = core.button(G, P1, f"isekai:retire:{G}:{P1}:yes:Kaito")
    assert members(core, n) == [P2] and members(core, both) == []
    assert {r.board for r in out if r.board} == {n, both}


def test_expired(core, clock):
    n = raid(core)
    clock.t += 30 * DAY
    assert qs.expire(core.store, G, clock()) == []
    press(core, P1, n)
    clock.t += DAY
    assert qs.expire(core.store, G, clock()) == []
    press(core, P1, n, "leave")
    assert [q["id"] for q in qs.expire(core.store, G, clock())] == [n]


def test_old_board(core, clock):
    """A server from before raids: its quests and groups go on, and its board wants a raid."""
    old = post(core)
    join(core, P1, old)
    doc = export_all(core.store, clock())
    fresh = SqliteStore()
    import_all(fresh, doc)
    assert quest_group(fresh, G, P1)["quest"] == old and raid_seat(fresh, G, P1) is None
    assert (qs.RAID, "hard") in qs.wanted(fresh, G, clock()) and qs.next_boss(fresh, G) == qs.BOSS_KINDS[0]


def test_what_the_board_says(core):
    n = seated(core, 2)
    said = qs.post_text(core.store, G, core.store.load_quest(G, n))
    assert "⚔️ Raid" in said and "2 of 8" in said and "5 can start" in said and "Old Grist" in said
    assert "only if the whole raid falls" in said and "brother" not in said
