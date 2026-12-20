import random

import pytest

from isekai_dm.bot.fights import start_fight
from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.tournament import (
    DECIDED,
    ROSTER,
    Tournament,
    TournamentError,
    bracket_text,
    champions,
    load_tournament,
    make_divisions,
    match_over,
    match_spec,
    save_tournament,
    vote_format,
)
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.srd import load_srd

SRD = load_srd()
MEMBERS = [("u1", "Kaito"), ("u2", "Mira")]


def party(players=(("u1", "kaito"), ("u2", "mira"))):
    store = SqliteStore()
    rng = random.Random(1)
    for p, key in players:
        take_pregen(SRD, store, "g", p, key, rng)
        ch = store.character_of("g", p)
        for _ in range(2):
            ch, _picks = apply_level_up(SRD, ch)
        store.save_character("g", p, ch)
    create_party(store, "g", players[0][0], "Lanterns")
    for p, _ in players[1:]:
        invite(store, "g", players[0][0], p)
        join(store, "g", p, "Lanterns")
    for p, _ in players:
        here(store, "g", p, 0.0)
    return store


def tourney(fmt="alone", seed=3):
    t = Tournament("Lanterns", "the Ember Cup", "the arena at Saltmere", fmt=fmt, seed=seed)
    make_divisions(t, MEMBERS)
    return t


def at_round(rnd, fmt="team"):
    t = tourney(fmt)
    for _ in range(rnd):
        match_over(t, True)
    return t


@pytest.mark.parametrize("rnd", range(3))
def test_the_engine_can_play_every_challenger(rnd):
    t = at_round(rnd)
    store = party()
    fight = start_fight(SRD, store, "g", "Lanterns", match_spec(t), random.Random(1), 1.0, kind="tournament")
    enc = fight.enc
    foe = next(c for c in enc.combatants.values() if c.side == "enemy")
    while enc.current != foe.id:
        enc.end_turn()
    lines = enemy_turn(enc, SRD)
    assert lines and fight.enc.nonlethal
    assert ROSTER[rnd].lesson.endswith(".")


def test_brackets_have_8_seats_and_are_seeded():
    alone, team = tourney("alone"), tourney("team")
    assert [d.entry for d in alone.divisions] == ["Kaito", "Mira"] and len(team.divisions) == 1
    assert all(len(d.seats) == 8 and len(set(d.seats)) == 8 for d in alone.divisions)
    assert tourney().divisions[0].seats == tourney().divisions[0].seats
    assert team.divisions[0].seats[1] in ROSTER[0].names
    kaito, mira = alone.divisions
    assert not set(kaito.seats[1:]) & set(mira.seats[1:])              # no challenger in two brackets


def test_a_team_match_scales_with_the_party_and_stays_in_budget():
    store = party()
    spec = match_spec(tourney("team"))
    assert spec["enemies"][0] == {"monster": "Guard", "count": 2, "squares": ["J4", "J5"]}
    for rnd in range(3):
        t = at_round(rnd)
        start_fight(SRD, store, "g", "Lanterns", match_spec(t), random.Random(1), 1.0, kind="tournament")
        store.delete_fight("g", "Lanterns")
    for d in tourney("alone").divisions:
        assert len(match_spec(tourney("alone"))["party_start"]) == 1 == len(d.players)


def test_wins_meet_the_roster_in_order():
    t = tourney("team")
    met = []
    for _ in range(3):
        d = t.divisions[0]
        met.append(d.seats[d.opponent(t.round)])
        match_over(t, True)
    assert [ROSTER.index(next(c for c in ROSTER if m in c.names)) for m in met] == [0, 1, 2]
    assert t.done and champions(t) == ["Lanterns"]


def test_a_loss_knocks_the_entry_out_and_the_rest_plays_on():
    t = tourney("alone")
    lines = match_over(t, False)                     # Kaito loses round 1
    assert lines[0].startswith("💫 ") and "Kaito is out of the Ember Cup" in lines[0]
    assert t.divisions[0].out and t.divisions[0].champion not in (None, 0)
    assert t.current == 1 and t.round == 0           # Mira's round-1 match is next
    match_over(t, True)
    assert t.current == 1 and t.round == 1           # Kaito is out, so only Mira plays on


def test_other_matches_are_settled_the_same_way_for_a_seed():
    a, b = tourney("team", seed=9), tourney("team", seed=9)
    assert match_over(a, True) == match_over(b, True)


def test_the_vote():
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere")
    present = ["u1", "u2", "u3"]
    assert vote_format(t, "u1", "alone", present) is None
    assert vote_format(t, "u1", "team", present) is None       # a vote can change
    assert vote_format(t, "u2", "alone", present) is None
    assert vote_format(t, "u3", "alone", present) == "alone"
    with pytest.raises(TournamentError, match=DECIDED):
        vote_format(t, "u1", "team", present)
    tie = Tournament("Lanterns", "x", "y")
    vote_format(tie, "u1", "alone", ["u1", "u2"])
    assert vote_format(tie, "u2", "team", ["u1", "u2"]) == "team"
    with pytest.raises(TournamentError):
        vote_format(Tournament("Lanterns", "x", "y"), "u9", "team", ["u1"])


def test_bracket_text_and_storage():
    t = tourney("alone")
    text = bracket_text(t)
    assert text.startswith("🏟️ the Ember Cup, the arena at Saltmere") and "— Kaito's bracket —" in text
    assert "Round 1: Kaito vs " in text and "The final: to come" in text
    match_over(t, True)
    assert "Round 1: **Kaito** beat " in bracket_text(t)
    store = SqliteStore()
    save_tournament(store, "g", t)
    assert load_tournament(store, "g", "Lanterns") == t
