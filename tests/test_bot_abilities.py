"""Class abilities, Gifts and reactions in Discord fights (Plan 10b)."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot.fights import FightError, add_step, check_steps, plan_text, resolve_round, set_plan, start_fight
from isekai_dm.bot.parties import create_party
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.gifts.library import find
from isekai_dm.rules.features import uses_left
from isekai_dm.srd import load_srd

SRD = load_srd()


def spec(*squares, monster="Goblin Warrior", start=("A4",)):
    return {"enemies": [{"monster": monster, "count": len(squares), "squares": list(squares)}], "size": [8, 8],
            "terrain": {}, "party_start": list(start), "light": "bright", "surprise": "none", "reason": "Goblins!"}


def fight_with(ch, *squares, seed=5, monster="Goblin Warrior", tough=True, **profile):
    """A one-player fight: the character goes first; the enemies have plenty of HP unless `tough` is off."""
    from isekai_dm.bot.profiles import change_profile
    store = SqliteStore()
    store.save_character("g", "u1", ch)
    create_party(store, "g", "u1", "Lanterns")
    here(store, "g", "u1", 0.0)
    if profile:
        change_profile(store, "g", ch.name, lambda p: p.update(profile))
    f = start_fight(SRD, store, "g", "Lanterns", spec(*(squares or ("B4",)), monster=monster), random.Random(seed), 1.0)
    first(f, ch.name)
    if tough:
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.hp = c.max_hp = 90
    return store, f, f.enc.combatants[ch.name]


def first(f, name):
    f.enc.order = [name, *(i for i in f.enc.order if i != name)]
    f.enc._index, f.enc.current = 0, name


def ability(name, **kw):
    return {"kind": "ability", "name": name, **kw}


def attack(target="Goblin Warrior 1", **kw):
    return {"kind": "attack", "target": target, **kw}


def play(f, *steps, ac=None):
    if ac is not None:
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.ac = ac
    f.plans[f.fighters["u1"]] = check_steps(f, "u1", list(steps))
    return "\n".join(resolve_round(f, SRD).lines)


# --- Task 2: abilities that wait for a hit, or change what follows ---------------------------------------
def test_attack_then_smite(paladin3):
    _, f, me = fight_with(paladin3)
    text = play(f, attack(), ability("divine-smite"), ac=1)
    assert "Aria smites Goblin Warrior 1" in text and uses_left(SRD, me.character)["paladins-smite"] == 0
    _, f, me = fight_with(paladin3)
    text = play(f, attack(), ability("divine-smite"), ac=60)
    if "critical" not in text.lower():
        assert "Aria's Divine Smite needed a hit, so nothing was spent." in text
        assert uses_left(SRD, me.character)["paladins-smite"] == 1


def test_reckless_and_sacred_weapon_change_the_attack(barbarian3, paladin3):
    _, f, me = fight_with(barbarian3)
    text = play(f, ability("reckless-attack"), attack())
    assert "attacks recklessly" in text and f.used["Goro"] == ["reckless-attack"]
    _, f, me = fight_with(paladin3)
    assert "glows with sacred light" in play(f, ability("sacred-weapon"), attack())
    assert uses_left(SRD, me.character)["channel-divinity"] == 1


def test_a_refused_change_leaves_the_attack(paladin3):
    _, f, me = fight_with(replace(paladin3, weapons=("longbow",)), "D4")
    text = play(f, ability("sacred-weapon"), attack())
    assert "⛔ Aria can't use Sacred Weapon" in text and "Aria attacks Goblin Warrior 1 with" in text
    assert uses_left(SRD, me.character)["channel-divinity"] == 2


def test_metamagic_changes_the_next_spell(ren2):
    _, f, me = fight_with(ren2, "D4")
    text = play(f, ability("quickened"), {"kind": "cast", "spell": "Fire Bolt", "target": "Goblin Warrior 1"},
                {"kind": "dodge"})
    assert "Quickened Spell" in text and "takes the Dodge action" in text
    assert uses_left(SRD, me.character)["sorcery-points"] == 0


@pytest.mark.parametrize(("steps", "says"), [
    ([ability("quickened"), attack()], "Quickened Spell changes a spell"),
    ([ability("quickened")], "Quickened Spell changes a spell"),
    ([ability("transmuted"), attack()], "Which one"),
])
def test_a_change_with_nothing_to_change_is_refused_at_once(ren2, steps, says):
    _, f, _ = fight_with(replace(ren2, weapons=("dagger",)))
    with pytest.raises(FightError, match=says):
        check_steps(f, "u1", steps)


def test_on_hit_needs_an_attack_first(paladin3):
    _, f, _ = fight_with(paladin3)
    with pytest.raises(FightError, match="needs a hit: add an attack first"):
        check_steps(f, "u1", [ability("divine-smite"), attack()])


def test_a_command_puts_a_change_before_the_attack(barbarian3):
    store, f, _ = fight_with(barbarian3)
    add_step(store, "g", f, "u1", attack())
    steps = add_step(store, "g", f, "u1", ability("reckless attack"))
    assert [s["kind"] for s in steps] == ["ability", "attack"]
    assert plan_text(f, steps) == "Reckless Attack, then attack Goblin Warrior 1 with the Nodachi"


def test_off_hand_and_cleave_follow_the_attack(rogue1, barbarian3):
    _, f, _ = fight_with(replace(rogue1, weapons=("Kunai", "shortsword")))
    text = play(f, attack(), ability("off-hand-attack"))
    assert text.count("Kaito attacks Goblin Warrior 1") == 2
    axe = replace(barbarian3, weapons=("greataxe",), weapon_masteries=("greataxe",))
    _, f, _ = fight_with(axe, "B4", "B5")
    text = play(f, attack(), ability("cleave", target="Goblin Warrior 2"), ac=1)
    assert "Goro attacks Goblin Warrior 2" in text


def test_an_illegal_spell_is_a_refusal_not_a_crash(ren2):
    _, f, _ = fight_with(ren2, "H8")
    f.enc.combatants["Ren"].character = replace(ren2, slots_expended={1: 9})
    text = play(f, {"kind": "cast", "spell": "Magic Missile", "target": "Goblin Warrior 1"})
    assert "⛔ Ren can't cast Magic Missile" in text


# --- Task 3: Gifts -----------------------------------------------------------------------------------------
def test_a_gift_after_a_hit_with_its_price(fighter1):
    ch = replace(fighter1, gift_id=find("Ember Veins").id)
    store, f, me = fight_with(ch)
    text = play(f, attack(), ability("gift"), ac=1)
    assert "🌀 Ember Veins: +" in text and "Drawback" in text and f.used["Mira"] == ["gift"]
    from isekai_dm.bot.fights import end_fight
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").resources_spent == me.character.resources_spent != {}


def _gift_with(when):
    from isekai_dm.gifts.library import load_library
    from isekai_dm.gifts.parts import TRIGGERS
    return next(g for g in load_library().gifts if TRIGGERS[g.trigger].when == when)


def test_a_bonus_action_gift_and_the_ones_that_fire_alone(fighter1):
    _, f, _ = fight_with(replace(fighter1, gift_id=_gift_with("bonus").id))
    assert "🌀" in play(f, ability("gift"))
    for when, says in (("hurt", "is a reaction"), ("zero", "fires by itself")):
        _, f, _ = fight_with(replace(fighter1, gift_id=_gift_with(when).id))
        with pytest.raises(FightError, match=says):
            check_steps(f, "u1", [ability("gift")])


def test_old_plans_still_load(fighter1):
    from isekai_dm.bot.fights import load_fight, save_fight
    store, f, _ = fight_with(fighter1)
    set_plan(store, "g", f, "u1", check_steps(f, "u1", [attack()]))
    doc = store.load_fight("g", "Lanterns")
    for key in ("used", "hinted", "ready_at"):
        doc.pop(key, None)
    store.save_fight("g", "Lanterns", doc)
    again = load_fight(store, "g", "Lanterns")
    assert again.plans == f.plans and again.used == {}
    save_fight(store, "g", again)
