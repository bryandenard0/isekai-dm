"""Plan 10 in the bot: adventure fights, who is protected, the death-save lines and lesson, a death's aftermath,
the fallen, and beginning again."""
import random

import pytest

from isekai_dm.bot.fights import _death_lines, resolve_round, start_fight
from isekai_dm.bot.profiles import change_profile, load_profile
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
