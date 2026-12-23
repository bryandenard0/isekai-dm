"""Late joiners (Plan 15): a party that has had its tournament holds another for its newcomers, and the Senpai says
goodbye when the last of them graduates."""
from dataclasses import replace

import pytest
from test_bot_levelups import to_three
from test_bot_senpai import CAST, graduate, lanterns, make_core, member, party

from isekai_dm.bot.parties import create_party, invite, join, leave, set_thread
from isekai_dm.bot.prizes import owed_prize
from isekai_dm.bot.profiles import load_profile
from isekai_dm.bot.senpai import goodbye, look_after
from isekai_dm.bot.tournament import (
    TournamentError,
    champion_players,
    entrants,
    load_tournament,
    make_divisions,
    match_over,
    open_tournament,
    save_tournament,
    tournament_refusal,
)
from isekai_dm.srd import load_srd

SRD = load_srd()
HAD = "This party has had its tournament."


def level_3(store, *players):
    for p in players:
        store.save_character("g", p, to_three(store.character_of("g", p))[0])


def finish(store, won=True):
    """Lanterns' tournament, played to the end without a fight."""
    t = load_tournament(store, "g", "Lanterns")
    if not t.divisions:
        t.fmt = "team"
        make_divisions(t, [(p, store.character_of("g", p).name) for p in party(store)["members"]])
    while not t.done:
        match_over(t, won)
    save_tournament(store, "g", t)
    return t


def veterans(late=(("u3", "goro"),)):
    """Lanterns after its tournament: Kaito and Mira have graduated, and `late` have joined since."""
    store = lanterns()
    level_3(store, "u1", "u2")
    open_tournament(store, "g", "Lanterns", "the Ember Cup", "Saltmere", 1)
    finish(store)
    graduate(store, "Kaito")
    graduate(store, "Mira")
    for p, key in late:
        member(store, p, key)
        invite(store, "g", "u1", p)
        join(store, "g", p, "Lanterns")
    return store


def names(store):
    return [n for _, n in entrants(store, "g", "Lanterns")]


def test_the_first_is_everyones():
    store = lanterns()
    assert names(store) == ["Kaito", "Mira"]
    graduate(store, "Kaito")
    assert names(store) == ["Mira"]                 # a graduate from another party watches
    graduate(store, "Mira")
    assert names(store) == ["Kaito", "Mira"]        # all graduates, but this party has never had one


def test_another_for_the_newcomer():
    store = veterans(late=())
    assert names(store) == [] and tournament_refusal(store, "g", "Lanterns") == HAD
    store = veterans()
    assert "level 3" in tournament_refusal(store, "g", "Lanterns")
    level_3(store, "u3")
    assert tournament_refusal(store, "g", "Lanterns") is None
    t = open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2)
    assert t.fmt == "alone" and [d.players for d in t.divisions] == [["u3"]]
    assert tournament_refusal(store, "g", "Lanterns") == HAD               # this one is on
    with pytest.raises(TournamentError):
        open_tournament(store, "g", "Lanterns", "the Third Cup", "Saltmere", 3)
    assert {d["name"] for d in store.tournaments("g")} == {"the Ember Cup", "the Frost Cup"}


def test_a_graduates_low_level_holds_nobody_up():
    store = veterans()
    level_3(store, "u3")
    store.save_character("g", "u1", replace(store.character_of("g", "u1"), level=2))
    assert tournament_refusal(store, "g", "Lanterns") is None


def test_a_third_keeps_them_all():
    store = veterans()
    level_3(store, "u3")
    open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2)
    finish(store)
    graduate(store, "Goro")
    member(store, "u4", "sora")
    invite(store, "g", "u1", "u4")
    join(store, "g", "u4", "Lanterns")
    level_3(store, "u4")
    open_tournament(store, "g", "Lanterns", "the Sun Cup", "Saltmere", 3)
    assert {d["name"] for d in store.tournaments("g")} == {"the Ember Cup", "the Frost Cup", "the Sun Cup"}


def test_a_team_that_has_left_is_over():
    """Two newcomers enter as a team and leave: the next newcomer isn't kept waiting for them."""
    store = veterans(late=(("u3", "goro"), ("u4", "sora")))
    level_3(store, "u3", "u4")
    t = open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2)
    t.fmt = "team"
    make_divisions(t, entrants(store, "g", "Lanterns"))
    save_tournament(store, "g", t)
    leave(store, "g", "u3")
    assert tournament_refusal(store, "g", "Lanterns") == HAD
    leave(store, "g", "u4")
    member(store, "u5", "rin")
    invite(store, "g", "u1", "u5")
    join(store, "g", "u5", "Lanterns")
    level_3(store, "u5")
    assert tournament_refusal(store, "g", "Lanterns") is None


def test_the_old_champion_is_still_owed():
    store = veterans()
    level_3(store, "u3")
    assert champion_players(load_tournament(store, "g", "Lanterns"))
    assert owed_prize(store, "g", "u1") == "the Ember Cup"
    open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2)
    assert owed_prize(store, "g", "u1") == "the Ember Cup"


def in_session(store):
    """The bot, with everyone here and the second tournament open."""
    set_thread(store, "g", "Lanterns", "t1")
    core = make_core(store)
    for p in party(store)["members"][1:]:
        core.command("g", p, "here")
    core.command("g", "u1", "session_start")
    open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2)
    return core, core._tournament_step("g", "Lanterns", "t1")


def test_graduates_watch():
    store = veterans(late=(("u3", "goro"), ("u4", "sora")))
    level_3(store, "u3", "u4")
    core, _ = in_session(store)
    press = "isekai:tourney:g:Lanterns:team"
    [r] = core.button("g", "u1", press)
    assert r.ephemeral and "watch" in r.text
    assert load_tournament(store, "g", "Lanterns").votes == {}
    core.button("g", "u3", press)
    out = core.button("g", "u4", press)                    # two of two, though four are here
    assert any("Decided" in r.text for r in out)
    assert store.load_fight("g", "Lanterns")["fighters"] == {"u3": "Goro", "u4": "Sora"}


def test_the_end_of_the_second():
    store = veterans()
    level_3(store, "u3")
    core, out = in_session(store)
    assert any("Goro" in r.text for r in out)              # their match starts: nobody else is waited for
    title = party(store)["senpai"]["name"] + "-senpai"
    store.delete_fight("g", "Lanterns")
    before = {p: load_profile(store, "g", n)["prizes"] for p, n in (("u1", "Kaito"), ("u2", "Mira"))}
    t = finish(store)
    lines, note = core._tournament_over("g", t, 20.0)
    text = "\n".join(lines)
    assert "🎓 Goro has finished" in text and "🎓 Kaito" not in text and "🎓 Mira" not in text
    assert {p: load_profile(store, "g", n)["prizes"] for p, n in (("u1", "Kaito"), ("u2", "Mira"))} == before
    assert text.count(title) == 1 and title in note
    assert "senpai" not in party(store)


def test_goodbye():
    store = lanterns()
    look_after(store, "g", "Lanterns", CAST)
    who = party(store)["senpai"]["name"]
    graduate(store, "Kaito")
    assert goodbye(store, "g", "Lanterns", CAST, 5.0) == ([], "")       # Mira still needs them
    assert party(store)["senpai"]["name"] == who
    graduate(store, "Mira")
    lines, note = goodbye(store, "g", "Lanterns", CAST, 5.0)
    assert len(lines) == 1 and f"{who}-senpai" in lines[0] and f"{who}-senpai" in note
    entry = store.load_entry("g", f"{who}-senpai")
    assert entry["kind"] == "person" and "Lanterns" in entry["text"]
    assert goodbye(store, "g", "Lanterns", CAST, 6.0) == ([], "")
    one = tuple(s for s in CAST if s.name == who)                       # free for another party
    ch = member(store, "u9", "rin")
    create_party(store, "g", "u9", "Foxes")
    assert ch and look_after(store, "g", "Foxes", one)
    assert party(store, "Foxes")["senpai"]["name"] == who
    graduate(store, ch.name)
    assert goodbye(store, "g", "Foxes", one, 7.0)[0]                    # already in the bible: no error


def test_goodbye_with_a_long_or_missing_story():
    long = tuple(replace(s, personality="very " * 200) for s in CAST)
    for cast in (long, ()):
        store = lanterns()
        look_after(store, "g", "Lanterns", CAST)
        graduate(store, "Kaito")
        graduate(store, "Mira")
        lines, _ = goodbye(store, "g", "Lanterns", cast, 5.0)
        assert lines and len(store.entries("g")) == 1


def test_no_goodbye_without_a_senpai():
    store = lanterns()
    graduate(store, "Kaito")
    graduate(store, "Mira")
    assert goodbye(store, "g", "Lanterns", CAST, 5.0) == ([], "")
    assert store.entries("g") == []


def test_every_tournament_has_its_own_name():
    """The Hall of Champions keeps one entry for each name, so a second Ember Cup's champion would be left out."""
    store = veterans()
    level_3(store, "u3")
    with pytest.raises(TournamentError, match="new name"):
        open_tournament(store, "g", "Lanterns", "The  ember cup", "Saltmere", 2)
    assert load_tournament(store, "g", "Lanterns").name == "the Ember Cup"
    assert open_tournament(store, "g", "Lanterns", "the Frost Cup", "Saltmere", 2).name == "the Frost Cup"
