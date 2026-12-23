"""Plan 14, Task 2: in a party's fight nobody can turn on an ally. Duels are where friends fight."""
from dataclasses import replace

import pytest

from isekai_dm.bot.fights import FightError, check_steps, resolve_round
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import ABILITY_NAMES
from isekai_dm.combat.board import Square
from isekai_dm.rules.gear import MISSILES, add
from isekai_dm.rules.items import SCROLL, Item
from isekai_dm.srd import load_srd
from tests.test_bot_fights import fight

SRD = load_srd()
ALLY = "Mira is your ally. To fight a friend, use /duel."


def on(f, who, **places):
    f.enc.board.positions[who] = f.enc.board.square(places["at"])


def learn(f, name, *spells):
    c = f.enc.combatants[name]
    c.character = replace(c.character, prepared_spells=(*c.character.prepared_spells, *spells))


def refused(f, player, *steps):
    with pytest.raises(FightError) as e:
        check_steps(f, player, list(steps))
    return str(e.value)


@pytest.mark.parametrize("step", [
    {"kind": "attack", "target": "Mira"},
    {"kind": "grapple", "target": "Mira"},
    {"kind": "shove", "target": "Mira", "option": "prone"},
])
def test_no_attacks_on_allies(step):
    _, f = fight()
    assert refused(f, "u1", step) == ALLY


def test_no_harmful_spells_on_allies():
    _, f = fight()
    caster = f.enc.combatants["Mira"]
    learn(f, "Mira", "guiding-bolt", "hold-person", "magic-missile", "hex", "bane")
    before = caster.character
    for spell in ("Guiding Bolt", "Hold Person", "Magic Missile", "Hex", "Bane"):
        assert refused(f, "u2", {"kind": "cast", "spell": spell, "target": "Kaito"}) == ALLY.replace("Mira", "Kaito")
    assert caster.character is before


def test_no_scroll_on_an_ally():
    _, f = fight()
    mira = f.enc.combatants["Mira"]
    mira.character = add(SRD, replace(mira.character, class_index="cleric"), Item("s1", SCROLL, spell="guiding-bolt"))
    said = refused(f, "u2", {"kind": "use", "item": "scroll of guiding bolt", "target": "Kaito"})
    assert said == ALLY.replace("Mira", "Kaito")


def test_no_wand_on_an_ally():
    _, f = fight()
    mira = f.enc.combatants["Mira"]
    mira.character = add(SRD, mira.character, Item("s1", MISSILES))
    step = {"kind": "use", "item": "wand of magic missiles"}
    assert refused(f, "u2", {**step, "target": "Kaito"}) == ALLY.replace("Mira", "Kaito")
    assert check_steps(f, "u2", [{**step, "target": "Goblin Warrior 1"}])
    mira.character = add(SRD, mira.character, Item("s1", "potion-of-healing"))
    assert check_steps(f, "u2", [{"kind": "use", "item": "potion of healing", "target": "Kaito"}])


def test_a_step_checked_again_when_it_is_played():
    """A plan saved before this rule can't slip through: the engine side refuses too, and nothing is spent."""
    _, f = fight()
    f.plans = {"Kaito": [{"kind": "attack", "target": "Mira", "weapon": f.enc.combatants["Kaito"].character.weapons[0]}],
               "Mira": [{"kind": "dodge"}]}
    hp = f.enc.combatants["Mira"].hp
    for foe in ("goblin-warrior-1", "goblin-warrior-2"):
        f.enc.combatants[foe].conditions.add("incapacitated")
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Mira is your ally" in text and f.enc.combatants["Mira"].hp == hp


def test_an_area_needs_an_enemy():
    _, f = fight()
    learn(f, "Mira", "fireball", "shatter")
    f.enc.combatants["Mira"].character = replace(f.enc.combatants["Mira"].character, level=5)
    on(f, "Mira", at="A8")
    on(f, "Kaito", at="A1")
    on(f, "goblin-warrior-1", at="H8")
    on(f, "goblin-warrior-2", at="H7")
    said = refused(f, "u2", {"kind": "cast", "spell": "Shatter", "square": "A1"})
    assert said == "That would catch Kaito and no enemy. To fight a friend, use /duel."
    on(f, "goblin-warrior-1", at="B1")
    assert check_steps(f, "u2", [{"kind": "cast", "spell": "Shatter", "square": "A1"}])


def test_a_hidden_enemy_is_not_given_away():
    """An area on an ally is refused the same whether or not something unseen is there, unless the party heard it."""
    _, f = fight()
    learn(f, "Mira", "shatter")
    f.enc.combatants["Mira"].character = replace(f.enc.combatants["Mira"].character, level=5)
    on(f, "Mira", at="A8")
    on(f, "Kaito", at="A1")
    on(f, "goblin-warrior-1", at="B1")
    on(f, "goblin-warrior-2", at="H7")
    f.enc.hide_totals["goblin-warrior-1"] = 25
    step = {"kind": "cast", "spell": "Shatter", "square": "A1"}
    assert "no enemy" in refused(f, "u2", step)
    f.enc.known["party"]["goblin-warrior-1"] = Square(1, 0)
    assert check_steps(f, "u2", [step])


def test_helping_still_works():
    _, f = fight()
    learn(f, "Mira", "cure-wounds", "bless", "calm-emotions")
    for step in ({"kind": "cast", "spell": "Cure Wounds", "target": "Kaito"},
                 {"kind": "cast", "spell": "Bless", "target": "Kaito"},
                 {"kind": "help", "target": "Kaito"},
                 {"kind": "shove", "target": "Kaito", "option": "push"}):
        assert check_steps(f, "u2", [step])


def test_only_kind_abilities_reach_an_ally():
    from isekai_dm.bot.fights import KIND_TO_ALLIES, spare_allies
    _, f = fight()
    me = f.enc.combatants["Mira"]
    for key in ABILITY_NAMES:
        step = {"kind": "ability", "name": key, "target": "Kaito"}
        if key in KIND_TO_ALLIES:
            spare_allies(f, SRD, me, step)
        else:
            with pytest.raises(ActionError, match="Kaito is your ally"):
                spare_allies(f, SRD, me, step)
    with pytest.raises(ActionError, match="Kaito is your ally"):
        spare_allies(f, SRD, me, {"kind": "ability", "name": "divine-spark", "option": "harm", "target": "Kaito"})


def test_a_duel_has_no_allies():
    _, f = fight()
    learn(f, "Mira", "guiding-bolt")
    for name in ("Kaito", "Mira"):
        f.enc.combatants[name].side = name
    assert check_steps(f, "u1", [{"kind": "attack", "target": "Mira"}])
    assert check_steps(f, "u2", [{"kind": "cast", "spell": "Guiding Bolt", "target": "Kaito"}])
