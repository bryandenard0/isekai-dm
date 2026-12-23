"""Plan 10 in the bot: adventure fights, who is protected, the death-save lines and lesson, a death's aftermath,
the fallen, and beginning again."""
import random

import pytest

from isekai_dm.bot.fights import _death_lines, last_revivify, load_fight, resolve_round, start_fight
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.sessions import here
from isekai_dm.combat.hp import apply_damage, apply_hit
from isekai_dm.rules.dice import FixedRng
from tests.test_bot_core import FIGHT, Clock, _party
from tests.test_bot_fights import SPEC, SRD, party


@pytest.fixture
def core(srd):
    from isekai_dm.bot.config import Settings
    from isekai_dm.bot.core import BotCore
    from isekai_dm.bot.store import SqliteStore
    clock = Clock()
    c = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1))
    c.clock_ = clock
    return c


def graduate(store, *names):
    for n in names:
        change_profile(store, "g", n, lambda p: p.__setitem__("graduated", True))
    return store


def adventure(store=None, grads=("Kaito",), seed=5, spec=SPEC):
    store = store or party()
    graduate(store, *grads)
    return store, start_fight(SRD, store, "g", "Lanterns", spec, random.Random(seed), 1.0)


def test_a_graduate_makes_it_an_adventure_and_only_graduates_are_unprotected():
    _store, f = adventure()
    assert f.kind == "adventure"
    assert not f.enc.combatants["Kaito"].protected and f.enc.combatants["Mira"].protected
    k, m = f.enc.combatants["Kaito"], f.enc.combatants["Mira"]
    apply_damage(k, k.hp, "slashing")
    apply_damage(m, m.hp, "slashing")
    assert not k.stable and not k.dead            # dying: Kaito rolls death saves
    assert m.stable                               # the newcomer falls, stable


def test_no_graduates_is_a_tutorial_fight_as_before():
    _store, f = adventure(grads=())
    assert f.kind == "tutorial" and all(f.enc.combatants[n].protected for n in ("Kaito", "Mira"))


def test_a_tutorial_character_cannot_die_in_an_adventure_fight():
    _store, f = adventure()
    m = f.enc.combatants["Mira"]
    apply_hit(m, [(m.hp + 3 * m.max_hp, "slashing")])            # massive damage
    assert not m.dead and m.stable
    apply_hit(m, [(50, "fire")], critical=True)                  # hit at 0 HP, a critical
    apply_hit(m, [(50, "acid"), (50, "cold")])                   # several types at once
    assert not m.dead
    from isekai_dm.combat.conditions import add_condition
    for _ in range(6):                                           # the sixth Exhaustion level
        add_condition(m, "exhaustion")
    assert not m.dead and m.exhaustion == 5
    # spells, areas and class features all deal damage through apply_hit, covered above


def test_a_tournament_match_stays_nonlethal_for_graduates():
    store = graduate(party(), "Kaito")
    f = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(5), 1.0, kind="tournament")
    assert f.kind == "tournament" and f.enc.nonlethal


def test_death_save_and_death_lines():
    _store, f = adventure()
    k = f.enc.combatants["Kaito"]
    apply_damage(k, k.hp, "slashing")
    k.death_successes, k.death_failures = 1, 2
    assert _death_lines(k, "Kaito makes a death saving throw: 7 (failure).") == [
        "💀 Kaito's death saving throw: 7, a failure (1 success, 2 failures)."]
    k.dead = True
    assert _death_lines(k, "Kaito makes a death saving throw: 7 (failure).") == [
        "💀 Kaito's death saving throw: 7, a failure.", "✝ Kaito has died."]


def test_the_round_shows_death_saves():
    _store, f = adventure()
    enc = f.enc
    k = enc.combatants["Kaito"]
    apply_damage(k, k.hp, "slashing")
    result = resolve_round(f, SRD)
    assert any(line.startswith("💀 Kaito's death saving throw: ") for line in result.lines)
    assert result.dying == ["Kaito"]


# --- the death-save lesson, through the core ------------------------------------------------------------------


def core_fight(core, *more, grads=("Kaito",)):
    """Lanterns in a session; `grads` have graduated; the DM's first turn starts a fight."""
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
    core.dm.client = ScriptedClient([tool_result("", ("f1", FIGHT, "start_fight"), usage=Usage(10, 5)),
                                     text_result("Steel flashes.", Usage(10, 5)), *more])
    _party(core)
    graduate(core.store, *grads)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    return core.tick(["g"])


def _drop(core, name):
    from isekai_dm.bot.fights import load_fight, save_fight
    f = load_fight(core.store, "g", "Lanterns")
    c = f.enc.combatants[name]
    apply_damage(c, c.hp, "slashing")
    save_fight(core.store, "g", f)
    return f


def test_the_death_save_lesson_comes_once_to_the_graduate(core):
    from isekai_dm.ai.client import Usage, text_result
    core_fight(core, text_result("Kaito falls.", Usage(10, 5)), text_result("Still down.", Usage(10, 5)))
    f = _drop(core, "Kaito")
    assert f.kind == "adventure"
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    tips = [r for r in out if r.dm == "u1" and "death saving throw" in r.text.lower()]
    assert len(tips) == 1 and tips[0].text.startswith("💀 Kaito is dying.")
    assert "death-saves" in load_profile(core.store, "g", "Kaito")["learned"]
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    assert not [r for r in out if r.dm == "u1" and "death saving throw" in r.text.lower()]


# --- settling the dying when a fight ends (Task 4) -------------------------------------------------------------
def _over(f, *, enemies_dead=True):
    for c in f.enc.combatants.values():
        if c.side == "enemy" and enemies_dead:
            c.dead, c.hp = True, 0


def test_a_win_with_spare_the_dying_settles_after_one_save():
    from isekai_dm.bot.fights import settle_dying
    store = party(players=(("u1", "kaito"), ("u3", "sora")))
    _store, f = adventure(store)
    k = f.enc.combatants["Kaito"]
    apply_damage(k, k.hp, "slashing")
    _over(f)
    f.enc.rng = FixedRng([8])
    lines = settle_dying(f)
    assert k.stable and not k.dead
    assert lines == ["💀 Kaito's death saving throw: 8, a failure (0 successes, 1 failure).",
                     "🩹 Sora casts Spare the Dying: Kaito is stable."]


def test_a_win_without_it_has_the_best_medic_tend_each_round():
    from isekai_dm.bot.fights import settle_dying
    _store, f = adventure()
    k = f.enc.combatants["Kaito"]
    apply_damage(k, k.hp, "slashing")
    _over(f)
    f.enc.rng = FixedRng([8, 15])
    lines = settle_dying(f)
    assert k.stable
    assert lines == ["💀 Kaito's death saving throw: 8, a failure (0 successes, 1 failure).",
                     "🩹 Mira tends Kaito: Medicine 16 against DC 10, a success. Kaito is stable."]


def test_the_whole_party_down_settles_alone():
    from isekai_dm.bot.fights import settle_dying
    _store, f = adventure(grads=("Kaito", "Mira"))
    for n in ("Kaito", "Mira"):
        c = f.enc.combatants[n]
        apply_damage(c, c.hp, "slashing")
    assert f.enc.is_over() == "enemy"
    lines = settle_dying(f)
    assert all(f.enc.combatants[n].stable or f.enc.combatants[n].dead for n in ("Kaito", "Mira"))
    assert not any("tends" in line or "Spare the Dying" in line for line in lines)


def test_the_round_settles_the_dying_when_the_fight_ends():
    _store, f = adventure(grads=("Kaito", "Mira"))
    for n in ("Kaito", "Mira"):
        c = f.enc.combatants[n]
        apply_damage(c, c.hp, "slashing")
    result = resolve_round(f, SRD)
    assert result.over == "enemy"
    assert all(f.enc.combatants[n].stable or f.enc.combatants[n].dead for n in ("Kaito", "Mira"))


# --- a death and its aftermath (Task 5) --------------------------------------------------------------------
def _kill_in_fight(core, *names):
    """The stored fight: `names` die outright and every enemy falls, so the next round ends it."""
    from isekai_dm.bot.fights import load_fight, save_fight
    f = load_fight(core.store, "g", "Lanterns")
    for n in names:
        c = f.enc.combatants[n]
        apply_damage(c, c.hp + c.max_hp, "slashing")
        c.died_round = f.enc.round
    for c in f.enc.combatants.values():
        if c.side == "enemy":
            c.dead, c.hp = True, 0
    save_fight(core.store, "g", f)
    return f


def test_a_death_and_its_aftermath(core):
    from isekai_dm.ai.client import Usage, text_result
    from isekai_dm.bot.bible import find_entry
    core_fight(core, text_result("The goblin falls.", Usage(10, 5)), text_result("Kaito is gone.", Usage(10, 5)))
    gift = core.store.character_of("g", "u1").gift_id
    _kill_in_fight(core, "Kaito")
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    assert core.store.character_of("g", "u1") is None
    assert "u1" not in core.store.load_party("g", "Lanterns")["members"]
    assert any(e.text == "✝ Kaito fell in battle." for e in core.store.read_log("g", "Lanterns"))
    assert gift is None or core.store.load_pool("g").is_free(gift)
    died = load_profile(core.store, "g", "Kaito (fallen)")["died"]
    assert died["reason"] == "A goblin leaps from the reeds." and died["round"] >= 1
    assert find_entry(core.store, "g", "The Fall of Kaito")["kind"] == "event"
    [note] = [r for r in out if r.dm == "u1" and r.text.startswith("✝")]
    assert note.text == ("✝ Kaito has died. Their story stays in /journal Kaito (fallen). When you're ready, "
                         "/reincarnate.")
    core.clock_.now += 60
    core.tick(["g"])                                       # the aftermath turn
    request = core.dm.client.requests[-1]
    sent = " ".join(str(m["content"]) for m in request.messages)
    assert "Kaito has died" in sent and "Give the death its weight" in sent and "Don't undo it" in sent


def test_two_deaths_make_two_events_and_the_last_one_out_disbands_the_party(core):
    from isekai_dm.ai.client import Usage, text_result
    from isekai_dm.bot.bible import find_entry
    core_fight(core, text_result("Ruin.", Usage(10, 5)), grads=("Kaito", "Mira"))
    _kill_in_fight(core, "Kaito", "Mira")
    out = core.tick(["g"])
    assert find_entry(core.store, "g", "The Fall of Kaito") and find_entry(core.store, "g", "The Fall of Mira")
    assert core.store.load_party("g", "Lanterns") is None
    assert any(r.text == "🕯️ No one of Lanterns is left. Their names are in the world's history." for r in out)
    n = len(core.dm.client.requests)
    core.clock_.now += 60
    core.tick(["g"])
    assert len(core.dm.client.requests) == n                 # no party left to narrate to


def test_one_aftermath_names_everyone_who_died(core):
    _party(core)
    change_profile(core.store, "g", "Kaito", lambda p: p.update(goal="Find my sister"))
    note = core._death_note("g", ["Kaito", "Mira"])
    assert note.startswith("Kaito and Mira have died.") and "goal: Find my sister" in note
    assert "Give the death its weight" in note and "Don't undo it" in note


def test_retire_still_works_the_same(core):
    from isekai_dm.bot.void import retire
    _party(core)
    text = retire(core.store, "g", "u1", "Kaito", 5.0)
    assert text == "🕯️ Kaito has retired. Use /reincarnate when you're ready."
    assert core.store.character_of("g", "u1") is None
    assert any(e.text == "🕯️ Kaito retired from adventuring." for e in core.store.read_log("g", "Lanterns"))
    assert load_profile(core.store, "g", "Kaito (retired)")["retired"] is True


# --- the fallen stay readable (Task 6) ------------------------------------------------------------------------
def _fallen_kaito(core):
    from isekai_dm.bot.death import fall
    _party(core)
    core.store.save_journal("g", "Kaito", {"text": "Kaito found the shrine.", "sessions": 1})
    fall(core.store, "g", "u1", "Kaito", "A goblin leaps from the reeds.", 2, 10.0)


def test_journal_of_the_fallen(core):
    _fallen_kaito(core)
    [r] = core.command("g", "u2", "journal", name="Kaito")
    assert r.text.rstrip("`\n").endswith("✝ Fell in battle: A goblin leaps from the reeds.")


def test_status_after_death(core):
    _fallen_kaito(core)
    out = core.command("g", "u1", "status")
    assert out[0].text == ("✝ Kaito has fallen. Read their story with /journal Kaito (fallen), or begin again "
                           "with /reincarnate.")
    card = out[1].text
    assert "STATUS · Kaito (fallen) ✝" in card
    from isekai_dm.present.status import WIDTH
    assert all(len(line) <= WIDTH + 1 for line in card.strip("`\n").splitlines())


def test_a_new_kaito_starts_fresh_and_the_fallen_stays_readable(core):
    from isekai_dm.bot.pregens import take_pregen
    _fallen_kaito(core)
    graduate(core.store, "Kaito (fallen)")
    take_pregen(core.srd, core.store, "g", "u4", "kaito", random.Random(1))
    assert not load_profile(core.store, "g", "Kaito").get("graduated")
    [r] = core.command("g", "u2", "journal", name="Kaito (fallen)")
    assert "✝ Fell in battle" in r.text and "Kaito found the shrine." in r.text


def test_a_sibling_claim_on_a_fallen_graduates_name_is_a_newcomer():
    from isekai_dm.bot.death import fall
    store = graduate(party(), "Kaito")
    fall(store, "g", "u1", "Kaito", "A goblin leaps.", 2, 5.0)
    store.save_character("g", "u5", build_pregen(SRD, "kaito"))      # as an approved sibling claim does
    p = store.load_party("g", "Lanterns")
    p["members"].append("u5")
    store.save_party("g", p)
    here(store, "g", "u5", 0.0)
    f = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(5), 1.0)
    assert f.kind == "tutorial" and f.enc.combatants["Kaito"].protected


def test_tournament_fighters_are_protected_even_when_graduated():
    store = graduate(party(), "Kaito")
    f = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(5), 1.0, kind="tournament")
    assert f.enc.combatants["Kaito"].protected


def test_a_newcomer_in_an_adventure_never_dies_round_after_round():
    """Every damage path the engine takes in play, through whole rounds: Rin at 0 HP among hard-hitting foes."""
    from isekai_dm.combat.hp import apply_hit
    store = graduate(party(players=(("u1", "kaito"), ("u2", "rin"))), "Kaito")
    f = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(9), 1.0)
    rin = f.enc.combatants["Rin"]
    assert f.kind == "adventure" and rin.protected
    apply_damage(rin, rin.hp, "slashing")
    for crit in (False, True):
        apply_hit(rin, [(4, "piercing")], critical=crit)                  # an attack, a critical
    apply_damage(rin, rin.max_hp * 3, "fire")                           # a spell big enough to kill outright
    for _ in range(8):
        f.plans = {n: [] for n in f.fighters.values()}
        resolve_round(f, SRD)
        assert not rin.dead and rin.death_failures == 0 and not f.enc.dying(rin)


# --- Plan 13: the last chance -------------------------------------------------------------------------------------
def _with_cleric(core, *, scroll=False, diamond=False, ago=2):
    """Kaito has died `ago` rounds before the party wins; Mira is a level 5 Cleric with Revivify prepared."""
    from dataclasses import replace

    from isekai_dm.rules import gear
    from isekai_dm.rules.items import Item
    core_fight(core)
    f = load_fight(core.store, "g", "Lanterns")
    k, m = f.enc.combatants["Kaito"], f.enc.combatants["Mira"]
    ch = replace(build_pregen(SRD, "sora"), name="Mira", level=5, prepared_spells=("revivify",))
    if scroll:
        ch = gear.add(SRD, ch, Item("", "spell-scroll", spell="revivify"))
    if diamond:
        ch = gear.add(SRD, ch, Item("", "diamond"))
    m.character = ch
    f.enc.round = 1 + ago
    k.hp, k.dead, k.died_round = 0, True, 1
    _over(f)
    return f, k, m


def _held(m):
    from isekai_dm.rules import gear
    return [i.key for i in gear.items_of(SRD, m.character) if i.key in ("diamond", "spell-scroll")]


def test_the_last_chance(core):
    f, k, m = _with_cleric(core, scroll=True, diamond=True)
    [line] = last_revivify(f, SRD)
    assert (k.dead, k.hp) == (False, 1) and _held(m) == ["diamond"]
    assert "Mira" in line and "Kaito" in line and "Spell Scroll" in line
    assert last_revivify(f, SRD) == []


def test_the_last_chance_with_a_diamond_reaches_the_thread(core):
    f, _, m = _with_cleric(core, diamond=True)
    said = "\n".join(r.text for r in core._fight_over("g", f, "party"))
    assert "Diamond" in said and "level 3 slot" in said and "has died" not in said
    assert core.store.character_of("g", "u1").current_hp == 1 and _held(m) == []


@pytest.mark.parametrize("why", ["late", "no diamond", "no slot", "helper down", "lost"])
def test_when_the_death_stands(core, why):
    f, k, m = _with_cleric(core, diamond=why != "no diamond", ago=11 if why == "late" else 10)
    if why == "no slot":
        from dataclasses import replace
        m.character = replace(m.character, slots_expended={3: 2})
    if why == "helper down":
        m.hp = 0
    if why == "lost":
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.dead, c.hp = False, 5
        m.hp, m.knocked_out = 0, True
    assert last_revivify(f, SRD) == [] and k.dead
