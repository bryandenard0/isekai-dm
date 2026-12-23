"""Plan 14, Task 7: the tournament where the whole party shares one bracket, and friends can meet."""
import random

import pytest

from isekai_dm.ai.client import OfflineClient
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import load_fight, save_fight
from isekai_dm.bot.prizes import owed_prize
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.tournament import (
    FORMAT_NAMES,
    VOTE_TEXT,
    Tournament,
    bracket_text,
    champion_players,
    champions,
    graduates,
    hall_entry,
    load_tournament,
    make_divisions,
    match_over,
    match_spec,
    next_match,
    round_name,
    rounds,
    save_tournament,
    vote_format,
)
from isekai_dm.rules.gear import items_of
from tests.test_bot_core import Clock
from tests.test_bot_tournament import SRD, party

HEROES = [(f"u{i}", f"Hero {i}") for i in range(1, 9)]


def rivals(n=2, seed=3):
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere", fmt="rivals", seed=seed)
    make_divisions(t, HEROES[:n])
    return t


def test_seats():
    t = rivals(8)
    [d] = t.divisions
    assert [d.seats.index(name) for _, name in HEROES] == [0, 8, 4, 12, 2, 10, 6, 14]
    assert d.entries == {str(d.seats.index(name)): p for p, name in HEROES}
    assert len(set(d.seats)) == 16
    assert all(sum(name.startswith("Hero") for name in d.seats[i:i + 2]) == 1 for i in range(0, 16, 2))
    pair = rivals(2).divisions[0]
    assert {pair.seats.index(n) // 8 for _, n in HEROES[:2]} == {0, 1}            # two halves: only the final


@pytest.mark.parametrize("n", range(2, 9))
def test_every_match_is_played(n):
    for seed in range(200):
        t, rng, seen = rivals(n, seed), random.Random(seed), []
        while not t.done:
            m = next_match(t)
            d = t.divisions[0]
            assert (t.round, m.seats) not in seen and 1 <= len(m.players) <= 2
            assert all(d.entries.get(str(s)) in (*m.players, None) for s in m.seats)
            seen.append((t.round, m.seats))
            if len(m.players) == 2:
                match_over(t, winner=rng.choice(m.seats))
            else:
                match_over(t, rng.random() < 0.6)
        [d] = t.divisions
        assert [len(w) for w in d.winners] == [8, 4, 2, 1] and d.champion is not None
        for rnd in range(4):                          # nobody's match was settled behind their back
            alive = d.alive(rnd)
            theirs = [(alive[i], alive[i + 1]) for i in range(0, len(alive), 2)
                      if {str(alive[i]), str(alive[i + 1])} & d.entries.keys()]
            assert [s for r, s in seen if r == rnd] == theirs
        assert len(champion_players(t)) == (str(d.champion) in d.entries) and len(graduates(t)) == n


def test_challengers():
    t = rivals()
    met = []
    while True:
        m = next_match(t)
        if len(m.players) == 2:
            break
        spec = match_spec(t)
        [foe] = spec["enemies"]
        them = next(t.divisions[0].seats[s] for s in m.seats if str(s) not in t.divisions[0].entries)
        me = next(name for p, name in HEROES if p == m.players[0])
        assert foe["count"] == 1 and spec["reason"].endswith(f": {me} against {them}.")
        met.append((t.round, foe["monster"]))
        match_over(t, True)
    assert met == [(0, "Guard")] * 2 + [(1, "Scout")] * 2 + [(2, "Dryad")] * 2
    assert round_name(t.round, rounds(t.divisions[0])) == "The final"


def test_the_bracket_shows_a_round_half_played():
    t = rivals()
    match_over(t, True)
    text = bracket_text(t)
    assert "**Hero 1** beat" in text and "Hero 2 vs" in text
    assert t.round == 0 and Tournament.from_doc(t.to_doc()) == t


def test_the_vote():
    assert list(FORMAT_NAMES.values()) == ["As a team", "Each of us alone", "Against each other"]
    assert "one champion" in VOTE_TEXT
    t = Tournament("Lanterns", "x", "y")
    assert vote_format(t, "u1", "rivals", ["u1", "u2"]) is None
    assert vote_format(t, "u2", "rivals", ["u1", "u2"]) == "rivals"
    t = Tournament("Lanterns", "x", "y")
    for p, f in (("u1", "rivals"), ("u2", "alone"), ("u3", "team")):
        got = vote_format(t, p, f, ["u1", "u2", "u3"])
    assert got == "team"


@pytest.mark.parametrize("fmt", ["team", "alone"])
def test_old_tournaments(fmt):
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere", fmt=fmt, seed=3)
    make_divisions(t, HEROES[:2])
    match_over(t, True)
    doc = t.to_doc()
    del doc["draws"]
    for d in doc["divisions"]:
        del d["entries"], d["results"], d["names"]
    old = Tournament.from_doc(doc)
    old.divisions[0].names = t.divisions[0].names
    assert old == t
    while not old.done:
        match_over(old, True)
    assert champion_players(old) == ["u1", "u2"]
    assert champions(old) == (["Lanterns"] if fmt == "team" else ["Hero 1", "Hero 2"])


# --- in the thread ----------------------------------------------------------------------------------------------

@pytest.fixture
def core():
    store = party()
    c = BotCore(store, SRD, Settings(), clock=Clock(), rng=random.Random(1), client=OfflineClient())
    c.thread_created("g", "Lanterns", "t9")
    return c


def final(core, here=("u1", "u2")):
    """The Ember Cup, with Kaito and Mira in the final."""
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere", fmt="rivals", seed=3, announced=True, revealed=True)
    make_divisions(t, [("u1", "Kaito"), ("u2", "Mira")])
    while len(next_match(t).players) == 1:
        match_over(t, True)
    save_tournament(core.store, "g", t)
    for p in ("u1", "u2"):
        core.command("g", p, "here")
    core.command("g", "u1", "session_start")
    core.store.update_session("g", "Lanterns", lambda s: s.__setitem__("players", list(here)))
    core.clock.now += 1
    return core._tournament_step("g", "Lanterns", "t9") + core._round_prompt("g", "Lanterns", "t9")


def fell(core, *names):
    fight = load_fight(core.store, "g", "Lanterns")
    for n in names:
        c = fight.enc.combatants[n]
        c.hp, c.knocked_out = 1, True
        c.conditions.add("unconscious")
    save_fight(core.store, "g", fight)


def round_of(core):
    out = ticks(core)
    for p in ("u1", "u2"):
        core.command("g", p, "do", action="dodge")
    return out + core.tick(["g"])


def ticks(core):
    core._openings.clear()
    return core.tick(["g"])


def test_friends_meet(core):
    out = final(core)
    fight = load_fight(core.store, "g", "Lanterns")
    assert "The final of the Ember Cup: Kaito against Mira." in out[0].text and out[0].channel == "t9"
    assert fight.practice and fight.secret and fight.kind == "tournament" and fight.duel is None
    assert {c.side for c in fight.enc.combatants.values()} == {"Kaito", "Mira"}
    assert core.command("g", "u1", "move", square="B4")[-1].ephemeral
    core.message("g", "u1", "t9", "I attack Mira")
    assert core._plans == []                                                         # only talk
    before = core.store.character_of("g", "u2")
    fell(core, "Mira")
    text = "\n".join(r.text for r in round_of(core))
    assert "🏆 Kaito beat Mira" in text
    assert core.store.character_of("g", "u2").current_hp == before.current_hp


def test_one_friend_is_away(core):
    out = final(core, here=("u1",))
    assert core.store.load_fight("g", "Lanterns") is None
    assert "waits" in out[0].text and "Mira" in out[0].text


def test_a_draw_is_played_again_once(core):
    final(core)
    fell(core, "Kaito", "Mira")
    out = ticks(core)      # nobody can act: the round plays at once
    assert "fight it again" in "\n".join(r.text for r in out)
    fight = load_fight(core.store, "g", "Lanterns")
    assert fight is not None and fight.round == 1 and not load_tournament(core.store, "g", "Lanterns").done
    fell(core, "Kaito", "Mira")
    text = "\n".join(r.text for r in ticks(core))
    assert "🎲" in text and " beat " in text and load_tournament(core.store, "g", "Lanterns").done


def test_losing_to_a_friend(core):
    final(core)
    fell(core, "Mira")
    round_of(core)
    assert core.store.load_entry("g", "Kaito") is None and core.store.load_entry("g", "Mira") is None
    notes = [e.text for e in core.store.read_log("g", "Lanterns") if e.kind == "note"]
    assert "a friend's win" in notes[-1] and "rival" not in notes[-1]


def test_the_prize(core):
    final(core)
    fell(core, "Mira")
    text = "\n".join(r.text for r in round_of(core))
    assert text.count("🎁") == 1 and "Kaito's prize" in text and "Hall of Champions" in text
    for name in ("Kaito", "Mira"):
        assert f"🎓 {name}" in text and load_profile(core.store, "g", name)["graduated"]
    assert [i for i in items_of(SRD, core.store.character_of("g", "u1")) if i.prize]
    assert not [i for i in items_of(SRD, core.store.character_of("g", "u2")) if i.prize]
    assert owed_prize(core.store, "g", "u1") is None and owed_prize(core.store, "g", "u2") is None
    change_profile(core.store, "g", "Kaito", lambda p: p.update(prizes=[]))
    assert owed_prize(core.store, "g", "u1") == "the Ember Cup" and owed_prize(core.store, "g", "u2") is None


def test_no_prize_when_a_challenger_wins():
    t = rivals()
    while not t.done:
        match_over(t, False)
    assert champion_players(t) == [] and hall_entry(t) is None and len(graduates(t)) == 2


def test_a_friend_who_left_forfeits(core):
    final(core, here=("u1",))
    core.command("g", "u2", "party_leave")
    text = "\n".join(r.text for r in core._tournament_step("g", "Lanterns", "t9"))
    t = load_tournament(core.store, "g", "Lanterns")
    assert "Mira is gone" in text and t.done and champions(t) == ["Kaito"] and "🎁 Kaito's prize" in text


def test_a_friend_who_leaves_mid_match(core):
    final(core)
    core.command("g", "u2", "party_leave")
    core._openings.clear()
    core.tick(["g"])
    core.command("g", "u1", "do", action="dodge")
    core.clock.now += 121
    text = "\n".join(r.text for r in core.tick(["g"]))
    assert "🏆 Kaito beat Mira" in text and load_tournament(core.store, "g", "Lanterns").done


def test_a_match_cannot_last_for_ever(core):
    final(core)
    for _ in range(20):
        out = round_of(core)
    assert "fight it again" in "\n".join(r.text for r in out)


def test_a_new_character_doesnt_graduate_for_the_old_one(core):
    final(core)
    for fmt in ("rivals", "alone", "team"):
        t = Tournament("Lanterns", f"the {fmt} Cup", "Saltmere", fmt=fmt, seed=3)
        make_divisions(t, [("u1", "Kaito"), ("u2", "Mira")])
        assert graduates(t) == []
        while not t.done:
            match_over(t, True) if len(next_match(t).players) == 1 or fmt == "team" else match_over(t, winner=0)
        assert graduates(Tournament.from_doc(t.to_doc())) == [("u1", "Kaito"), ("u2", "Mira")]


def _swap_mira_for_rin(core):
    from isekai_dm.bot.void import retire
    retire(core.store, "g", "u2", "Mira", 1.0)
    core.command("g", "u2", "pregen", name="Rin")
    assert core.store.character_of("g", "u2").name == "Rin"


def test_the_newcomer_stays_a_newcomer(core):
    final(core, here=("u1",))
    _swap_mira_for_rin(core)
    text = "\n".join(r.text for r in core._tournament_step("g", "Lanterns", "t9"))
    assert "Mira is gone" in text and "🎓 Kaito" in text and "🎓 Rin" not in text
    assert not load_profile(core.store, "g", "Rin").get("graduated")


def test_an_old_team_tournament_only_graduates_level_3(core):
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere", fmt="team", seed=3)
    make_divisions(t, [("u1", "Kaito"), ("u2", "Mira")])
    t.divisions[0].names = {}                                               # saved before names were kept
    _swap_mira_for_rin(core)
    while not t.done:
        match_over(t, True)
    lines, _ = core._tournament_over("g", t, 0.0)
    assert "🎓 Kaito has finished the tutorial." in lines and not any("Rin" in x for x in lines)
