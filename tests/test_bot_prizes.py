"""Plan 13, Task 8: a champion's rare prize, and the ones owed from before there were any."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.death import fall
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.prizes import award, owed_prize, prize_for
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.tournament import Tournament, make_divisions, match_over, save_tournament
from isekai_dm.rules import gear
from isekai_dm.rules.items import CATALOGUE, item_name, rarity, usable_by
from isekai_dm.srd import load_srd
from tests.test_bot_core import _cup, _end_match, core  # noqa: F401 - core is a fixture
from tests.test_bot_fights import SPEC, party
from tests.test_bot_fights import fight as bot_fight

SRD = load_srd()
CUP = "the Ember Cup"


def prizes(store, player):
    ch = store.character_of("g", player)
    return [i for i in gear.items_of(SRD, ch) if i.prize] if ch else []


def past(store, fmt="team", wins=4, party_name="Lanterns", name=CUP, members=(("u1", "Kaito"), ("u2", "Mira"))):
    """A finished tournament from before there were prizes: the first entry won `wins` matches of 4."""
    t = Tournament(party_name, name, "the arena at Saltmere", fmt=fmt, seed=3)
    make_divisions(t, list(members))
    while not t.done:
        match_over(t, t.round < wins and t.current == 0)
    save_tournament(store, "g", t)
    for _, who in members:
        change_profile(store, "g", who, lambda p: p.update(graduated=True))
    return t


@pytest.fixture
def old():
    store = party()
    p = store.load_party("g", "Lanterns")
    store.save_party("g", {**p, "thread": "t1"})
    return BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=None, primer="")


def test_a_champion_wins_a_rare_item(core):  # noqa: F811
    _cup(core, solo=True)
    for _ in range(3):
        _end_match(core)
    assert prizes(core.store, "u1") == []
    lines, _, requests = _end_match(core)
    [item] = prizes(core.store, "u1")
    name = item_name(SRD, item)
    assert rarity(item) == "Rare" and not item.magic.consumable
    assert any(line.startswith("🎁 Kaito's prize: ") and name in line for line in lines)
    assert name in core.store.load_entry("g", f"Hall of Champions: {CUP}")["text"] and name in str(requests[0].messages)
    assert load_profile(core.store, "g", "Kaito")["prizes"] == [CUP]
    assert owed_prize(core.store, "g", "u1") is None


def test_a_teams_win_gives_one_to_every_member(core):  # noqa: F811
    _cup(core)
    for p in ("u1", "u2"):
        core.button("g", p, "isekai:tourney:g:Lanterns:team")
    for _ in range(4):
        _end_match(core)
    assert len(prizes(core.store, "u1")) == len(prizes(core.store, "u2")) == 1


def test_every_class_has_a_prize():
    kits = {"fighter": ("mira", {}), "paladin": ("mira", {}), "monk": ("mei", {"armor": None}),
            "wizard": ("rin", {}), "sorcerer": ("rin", {}), "warlock": ("rin", {})}
    for cls in SRD.classes():
        who, kw = kits.get(cls["index"], ("mei", {}))
        ch = replace(build_pregen(SRD, who), class_index=cls["index"], **kw)
        for seed in range(200):
            item = prize_for(SRD, ch, random.Random(seed))
            assert CATALOGUE[item.key].rarity == "Rare" and not item.magic.consumable and item.prize
            assert usable_by(SRD, ch, item)
            assert item.key != "bracers-of-defense" or ch.armor is None       # they'd do nothing for this one


def test_a_past_champion_is_paid(old):
    past(old.store)
    replies = old.command("g", "u1", "session_start")
    [r] = [r for r in replies if "🏆" in r.text]
    assert r.channel == "t1" and "Kaito" in r.text and "Mira" in r.text and r.text.count(CUP) == 1
    assert len(prizes(old.store, "u1")) == len(prizes(old.store, "u2")) == 1
    assert any(e.kind == "note" and "prize" in e.text for e in old.store.read_log("g", "Lanterns"))
    old.command("g", "u1", "session_end")
    replies = old.command("g", "u1", "session_start")
    assert not any("prize" in r.text for r in replies) and len(prizes(old.store, "u1")) == 1


def test_it_finds_them_in_another_party(old):
    past(old.store)
    old.command("g", "u2", "party_leave")
    old.command("g", "u2", "party_create", name="Strays")
    old.command("g", "u2", "here")
    replies = old.command("g", "u2", "session_start")
    assert any("Mira" in r.text and CUP in r.text for r in replies)            # with no thread, in the answer
    assert len(prizes(old.store, "u2")) == 1 and prizes(old.store, "u1") == []


def test_not_owed(old):
    s = old.store
    assert owed_prize(s, "g", "u1") is None                                     # no tournament at all
    past(s, wins=3)
    assert owed_prize(s, "g", "u1") is None                                     # a runner-up
    past(s, fmt="alone")
    assert owed_prize(s, "g", "u1") == CUP and owed_prize(s, "g", "u2") is None # only Kaito won
    past(s, fmt="team")
    assert owed_prize(s, "g", "u2") == CUP
    change_profile(s, "g", "Mira", lambda p: p.update(graduated=False))
    assert owed_prize(s, "g", "u2") is None
    award(SRD, s, "g", "u1", CUP, random.Random(1))
    assert owed_prize(s, "g", "u1") is None                                     # already paid


@pytest.mark.parametrize("fmt", ["alone", "team"])
def test_a_new_character_isnt_owed_the_old_ones_prize(old, fmt):
    past(old.store, fmt=fmt)
    fall(old.store, "g", "u1", "Kaito", "a cave-in", 1, 5.0)
    old.store.save_character("g", "u1", build_pregen(SRD, "goro"))
    change_profile(old.store, "g", "Goro", lambda p: p.update(graduated=True))
    assert owed_prize(old.store, "g", "u1") is None


def test_a_prize_waits_for_the_fight(old):
    old.command("g", "u1", "session_start")
    bot_fight(old.store, SPEC)
    past(old.store)
    old.command("g", "u1", "session_end")
    replies = old.command("g", "u1", "session_start")
    assert not any("prize" in r.text for r in replies) and prizes(old.store, "u1") == []
    old.store.delete_fight("g", "Lanterns")
    old.command("g", "u1", "session_end")
    old.command("g", "u1", "session_start")
    assert len(prizes(old.store, "u1")) == 1


def test_a_crash_cant_pay_twice(old, monkeypatch):
    past(old.store)

    def crash(*a, **kw):
        raise RuntimeError("power cut")
    with monkeypatch.context() as m:
        m.setattr(old.store, "update_character", crash)
        with pytest.raises(RuntimeError):
            award(SRD, old.store, "g", "u1", CUP, random.Random(1))
    assert owed_prize(old.store, "g", "u1") is None and prizes(old.store, "u1") == []


def test_an_old_profile_loads(old):
    old.store.save_profile("g", "Kaito", {"goal": "x", "graduated": True})
    assert load_profile(old.store, "g", "Kaito")["prizes"] == []


def test_every_tournament_on_the_server(old):
    past(old.store)
    past(old.store, party_name="Ravens")
    assert {t["party"] for t in old.store.tournaments("g")} == {"Lanterns", "Ravens"}
    assert old.store.tournaments("elsewhere") == []


def test_two_champions_of_two_brackets_are_both_paid(core):  # noqa: F811
    _cup(core)
    for p in ("u1", "u2"):
        core.button("g", p, "isekai:tourney:g:Lanterns:alone")
    for _ in range(8):
        lines, _, _ = _end_match(core)
    assert len(prizes(core.store, "u1")) == len(prizes(core.store, "u2")) == 1
    assert sum(line.startswith("🎁") for line in lines) == 2


def test_a_champion_in_another_fight_is_paid_later(old):
    """That fight saves the character as it knows them, so a prize given now would be lost when it ends."""
    from isekai_dm.bot.prizes import pay_owed
    past(old.store)
    bot_fight(old.store, SPEC)
    assert pay_owed(SRD, old.store, "g", ["u1"], random.Random(1)) == [] and owed_prize(old.store, "g", "u1") == CUP
    old.store.delete_fight("g", "Lanterns")
    assert pay_owed(SRD, old.store, "g", ["u1"], random.Random(1)) and len(prizes(old.store, "u1")) == 1
