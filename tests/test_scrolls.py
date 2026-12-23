"""Plan 13, Task 4: Spell Scrolls, and the diamond Revivify uses up."""
from dataclasses import replace

import pytest
from test_bot_abilities import fight_with
from test_level_3_spells import at5, battle, lay

from isekai_dm.bot.fights import FightError, check_steps, plan_text
from isekai_dm.combat import ActionError
from isekai_dm.rules import gear
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.items import Item
from isekai_dm.rules.spellcasting import SpellError, slots_left
from isekai_dm.srd import load_srd

SRD = load_srd()
pytestmark = pytest.mark.usefixtures("no_feats")


def scroll(ch, *spells):
    for s in spells:
        ch = gear.add(SRD, ch, Item("", "spell-scroll", spell=s))
    return ch, [i.id for i in gear.items_of(SRD, ch)][-len(spells):]


def keys(c):
    return [i.key for i in gear.items_of(SRD, c.character)]


def test_reading_a_scroll(wizard3):
    ch, [fire, bolt] = scroll(replace(at5(wizard3), prepared_spells=("magic-missile",)), "scorching-ray", "fireball")
    enc, me, gobs = battle(ch, dice=2)
    enc.cast(SRD, "magic-missile", targets=["goblin-3"])
    before = slots_left(SRD, me.character)
    enc.turns[me.id].action = True
    r = enc.use_item(SRD, fire, target="goblin-1")
    assert {o.attack_bonus for o in r.spell.outcomes} == {5} and "Spell Scroll of Scorching Ray" in r.line
    assert slots_left(SRD, me.character) == before and keys(me).count("spell-scroll") == 1
    enc.turns[me.id].action = True
    r = enc.use_item(SRD, bolt, at="E4")
    assert r.spell.dc == 15 and gobs[0].hp < 90 and "spell-scroll" not in keys(me)
    assert not enc.turns[me.id].action


def test_not_on_your_list(cleric3, fighter3):
    for ch in (at5(cleric3), fighter3):
        ch, [s] = scroll(ch, "fireball")
        enc, me, _ = battle(ch)
        with pytest.raises(ActionError, match="spell list"):
            enc.use_item(SRD, s, at="E4")
        assert "spell-scroll" in keys(me) and enc.turns[me.id].action


def test_a_scroll_above_your_level(wizard3):
    ch, [a, b] = scroll(wizard3, "fireball", "fireball")
    enc, me, gobs = battle(ch)
    enc.rng = FixedRng([2])
    r = enc.use_item(SRD, a, at="E4")
    assert "DC 13" in r.line and "Intelligence" in r.line and r.spell is None
    assert gobs[0].hp == 90 and keys(me).count("spell-scroll") == 1 and not enc.turns[me.id].action
    enc.turns[me.id].action = True
    enc.rng = FixedRng([19] + [1] * 60)
    r = enc.use_item(SRD, b, at="E4")
    assert "DC 13" in r.line and gobs[0].hp < 90 and "spell-scroll" not in keys(me)


def test_a_refused_cast_keeps_the_scroll(wizard3):
    ch, [ray] = scroll(at5(wizard3), "ray-of-frost")
    enc, me, _ = battle(ch, lay(g1="L4"))
    with pytest.raises(ActionError, match="needs a target"):
        enc.use_item(SRD, ray)
    me.effects.add("rage")
    with pytest.raises(ActionError, match="raging"):
        enc.use_item(SRD, ray, target="goblin-1")
    me.effects.discard("rage")
    ch, [touch] = scroll(at5(wizard3), "shocking-grasp")
    enc, me, _ = battle(ch)
    with pytest.raises(ActionError, match="out of"):
        enc.use_item(SRD, touch, target="goblin-3")
    assert "spell-scroll" in keys(me) and enc.turns[me.id].action


def test_the_scrolls_spell_goes_on_with_its_own_numbers(hana3):
    ch, [storm] = scroll(replace(at5(hana3), prepared_spells=()), "call-lightning")
    enc, me, _ = battle(ch)
    enc.use_item(SRD, storm, at="F4")
    enc.turns[me.id].action = True
    r = enc.cast(SRD, "call-lightning", at="F4")
    assert r.again and r.dc == 15


def fallen(cleric3, fighter3, *, diamond):
    ch = at5(cleric3)
    if diamond:
        ch = gear.add(SRD, ch, Item("", "diamond"))
    enc, me, _ = battle(ch, lay(party=("B4", "B5")), allies=(fighter3,))
    mira = enc.combatants["Mira"]
    mira.hp, mira.dead, mira.died_round = 0, True, 1
    return enc, me, mira


def test_revivify_needs_the_diamond(cleric3, fighter3):
    enc, me, mira = fallen(cleric3, fighter3, diamond=False)
    with pytest.raises(SpellError, match="diamond"):
        enc.cast(SRD, "revivify", targets=["Mira"])
    assert enc.turns[me.id].action and slots_left(SRD, me.character)[3] == 2
    enc, me, mira = fallen(cleric3, fighter3, diamond=True)
    r = enc.cast(SRD, "revivify", targets=["Mira"])
    assert (mira.hp, mira.dead) == (1, False) and slots_left(SRD, me.character)[3] == 1
    assert "diamond" not in keys(me) and any("Mira" in n and "alive" in n for n in r.notes)
    enc, me, mira = fallen(cleric3, fighter3, diamond=True)
    me.character, [s] = scroll(me.character, "revivify")
    enc.use_item(SRD, s, target="Mira")
    assert not mira.dead and keys(me).count("diamond") == 1 and slots_left(SRD, me.character)[3] == 2


def test_planning_a_scroll(wizard3):
    ch, _ = scroll(replace(at5(wizard3), prepared_spells=("magic-missile",)), "fireball")
    _, f, _ = fight_with(ch)
    [s] = check_steps(f, "u1", [{"kind": "use", "item": "fireball scroll", "square": "E4"}])
    assert plan_text(f, [s]) == "read a Spell Scroll of Fireball at E4"
    [t] = check_steps(f, "u1", [{"kind": "cast", "spell": "Fireball", "square": "E4"}])
    assert t == s
    _, f2, _ = fight_with(scroll(wizard3, "bless")[0])
    with pytest.raises(FightError, match="spell list"):
        check_steps(f2, "u1", [{"kind": "use", "item": "bless scroll"}])
