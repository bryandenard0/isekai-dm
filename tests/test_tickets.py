"""Tickets (Plan 17b): who may open and close them, and that nothing a player writes in one is kept."""
import inspect
import json

import pytest
import test_bot_quests as play

from isekai_dm.bot import BotError, tickets
from isekai_dm.bot.backup import export_all
from isekai_dm.bot.store import SqliteStore

core, clock = play.core, play.clock
G, P1, P2, P3 = play.G, play.P1, play.P2, play.P3
BOSS = "900"
DAY = 86400.0


@pytest.fixture
def store():
    return SqliteStore()


def opened(store, player=P1, kind="broken", now=100.0, thread="55"):
    t = tickets.open_ticket(store, G, player, kind, now)
    return tickets.ticket_thread_created(store, G, t["id"], thread)


def test_open(store):
    t = tickets.open_ticket(store, G, P1, "broken", 100.0)
    assert (t["id"], t["player"], t["kind"], t["status"], t["opened"]) == ("1", P1, "broken", "opening", 100.0)
    t = tickets.ticket_thread_created(store, G, "1", "55")
    assert t["status"] == "open" and t["thread"] == "55" and tickets.open_tickets(store, G) == [t]
    assert tickets.ticket_thread_created(store, G, "1", "66") is None                  # it has its thread
    assert tickets.open_tickets(store, "8") == []


def test_each_kind(store):
    assert list(tickets.KINDS) == ["broken", "rules", "story", "private"]
    for i, kind in enumerate(tickets.KINDS):
        assert opened(store, str(i), kind)["kind"] == kind
    with pytest.raises(BotError):
        tickets.open_ticket(store, G, P1, "cake", 100.0)


def test_three_at_most(store):
    for i in range(tickets.MOST_OPEN):
        opened(store, thread=str(50 + i))
    with pytest.raises(BotError) as e:
        tickets.open_ticket(store, G, P1, "rules", 101.0)
    assert all(f"{i}: <#{t}>" in str(e.value) for i, t in enumerate((50, 51, 52), 1))
    assert "/ticket close number:" in str(e.value)                    # the way out if the threads are gone
    opened(store, P2)                                                  # someone else's don't count
    tickets.close_ticket(store, G, "1", P1, False, 102.0)
    assert tickets.open_ticket(store, G, P1, "rules", 103.0)["id"] == "5"             # a number is never used again


def test_the_form_sent_twice(store):
    tickets.open_ticket(store, G, P1, "broken", 100.0)
    with pytest.raises(BotError, match="being opened"):
        tickets.open_ticket(store, G, P1, "broken", 101.0)
    assert len(store.tickets(G)) == 1


def test_who_can_close(store):
    for _ in range(2):
        opened(store)
    with pytest.raises(BotError, match="Only"):
        tickets.close_ticket(store, G, "1", P2, False, 200.0)
    assert tickets.close_ticket(store, G, "1", P1, False, 200.0)["closed_by"] == P1
    t = tickets.close_ticket(store, G, "2", BOSS, True, 201.0)
    assert (t["status"], t["closed_by"], t["closed"]) == ("closed", BOSS, 201.0) and not tickets.open_tickets(store, G)


def test_close_twice(store):
    opened(store)
    first = tickets.close_ticket(store, G, "1", P1, False, 200.0)
    with pytest.raises(BotError, match="already closed"):
        tickets.close_ticket(store, G, "1", BOSS, True, 300.0)
    assert store.load_ticket(G, "1") == first


def test_a_deleted_thread_closes_its_ticket(core):
    open_one(core)
    assert core.thread_deleted(G, "9") == []
    [notice] = core.thread_deleted(G, "555")
    assert notice.admin and notice.message_id == "77" and notice.text.endswith("Closed: its thread was deleted.")
    assert tickets.open_tickets(core.store, G) == [] and core.thread_deleted(G, "555") == []


def test_the_thread_fails(store):
    tickets.open_ticket(store, G, P1, "broken", 100.0)
    tickets.ticket_abandoned(store, G, "1")
    assert store.tickets(G) == []
    opened(store)
    tickets.ticket_abandoned(store, G, "2")                             # an open one isn't dropped
    assert len(tickets.open_tickets(store, G)) == 1


def test_a_restart_while_opening(store):
    tickets.open_ticket(store, G, P1, "broken", 100.0)
    tickets.tidy(store, G, 159.0)
    assert store.tickets(G)
    assert tickets.open_ticket(store, G, P1, "broken", 161.0)["id"] == "2" and len(store.tickets(G)) == 1
    assert tickets.ticket_thread_created(store, G, "1", "55") is None


def test_closed_ones_are_forgotten(core, clock):
    opened(core.store, now=clock.t)
    opened(core.store, now=clock.t)
    tickets.close_ticket(core.store, G, "1", P1, False, clock.t)
    core.due([G])
    clock.t += 89 * DAY
    core.due([G])
    assert len(core.store.tickets(G)) == 2
    clock.t += 2 * DAY
    core.due([G])
    assert [t["id"] for t in core.store.tickets(G)] == ["2"]            # an open one stays


# --- through the core ----------------------------------------------------------------------------
def open_one(core, player=P1, kind="broken", thread="555", notice="77"):
    [r] = core.ticket_sent(G, player, kind)
    posts = core.ticket_thread_created(G, r.ticket, thread)
    core.ticket_noticed(G, r.ticket, notice)
    return r, posts


def test_opening_asks_for_the_words_first(core):
    [form] = core.command(G, P1, "ticket_open", kind="rules")
    assert form.form == "rules" and core.store.tickets(G) == []
    assert core.button(G, P1, f"isekai:ticket:{G}:open:rules") == [form]
    assert "another server" in core.button(G, P1, "isekai:ticket:8:open:rules")[0].text
    r, posts = open_one(core)
    assert r.private_thread == "🎫 Ticket 1 · Something's broken" and r.for_player == P1
    in_thread, notice = posts
    assert in_thread.channel == "555" and f"<@{P1}>" in in_thread.text
    assert [b.custom_id for b in in_thread.buttons] == [f"isekai:ticket:{G}:close:1"]
    assert notice.admin and notice.ticket == "1" and notice.text == f"🎫 Ticket 1 from <@{P1}>: Something's broken. <#555>"
    for i in range(2):
        open_one(core, thread=str(i))
    [no] = core.command(G, P1, "ticket_open", kind="rules")             # told before they write it, not after
    assert no.form is None and no.ephemeral and "<#555>" in no.text


def test_closing(core):
    open_one(core)
    [no] = core.button(G, P2, f"isekai:ticket:{G}:close:1")
    assert no.ephemeral and "Only" in no.text
    edit, said, lock, notice = core.button(G, P1, f"isekai:ticket:{G}:close:1")
    assert edit.edit and not edit.buttons and said.text == f"🔒 <@{P1}> closed this ticket." and not said.ephemeral
    assert notice.admin and notice.message_id == "77" and notice.text.startswith("✅ Ticket 1") and lock.lock == "555"
    assert "Only" in core.button(G, P2, f"isekai:ticket:{G}:close:1")[0].text
    _edit, said, lock, notice = core.button(G, P1, f"isekai:ticket:{G}:close:1")      # again: what failed is retried
    assert "already closed" in said.text and said.ephemeral and lock.lock == "555" and not lock.text and notice.admin


def test_closing_by_command(core):
    open_one(core)
    open_one(core, P2, thread="556", notice="78")
    said, lock, _notice = core.command(G, P1, "ticket_close", thread="555")
    assert not said.ephemeral and lock.lock == "555" and not lock.text
    assert "in the ticket's thread" in core.command(G, P1, "ticket_close", thread="9")[0].text
    said, lock, _notice = core.command(G, BOSS, "ticket_close", thread="9", number=2, admin=True)     # its thread is gone, say
    assert said.ephemeral and lock.lock == "556" and lock.text == f"🔒 <@{BOSS}> closed this ticket."
    assert "no ticket 9" in core.command(G, BOSS, "ticket_close", thread="9", number=9, admin=True)[0].text


def test_the_admins_list(core, clock):
    assert "Only members" in core.command(G, P1, "admin_tickets")[0].text
    assert "No open tickets" in core.command(G, BOSS, "admin_tickets", is_admin=True)[0].text
    open_one(core, P2, "story", thread="1")
    clock.t += 60
    open_one(core, P1, "private", thread="2")
    [said] = core.command(G, BOSS, "admin_tickets", is_admin=True)
    assert said.ephemeral and said.text.index("<#1>") < said.text.index("<#2>") and f"<@{P2}>" in said.text


def test_the_dm_never_reads_it(core, clock):
    core.command(G, P1, "party_create", name="Lanterns")
    core.thread_created(G, "Lanterns", "444")
    open_one(core)
    before = json.dumps(export_all(core.store, 0.0)["tables"])
    assert core.message(G, P1, "555", "The goblin king ate my sword") == []
    clock.t += 60
    turns, _ = core.due([G])
    assert not [t for t in turns if t.lines] and json.dumps(export_all(core.store, 0.0)["tables"]) == before


def test_nothing_is_kept(core):
    """The core is never given the words, so no row, backup, log or prompt can hold them."""
    for f in (tickets.open_ticket, tickets.ticket_thread_created, core.ticket_sent, core.ticket_thread_created):
        assert not {"text", "words", "what"} & set(inspect.signature(f).parameters)
    open_one(core)
    [row] = core.store.tickets(G)
    assert set(row) == {"id", "player", "kind", "status", "thread", "notice", "opened", "closed", "closed_by"}
