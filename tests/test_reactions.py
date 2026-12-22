"""Reactions that fire by themselves (Plan 10b, Task 4)."""
from dataclasses import replace

import pytest
from test_bot_abilities import SRD, attack, fight_with, play

from isekai_dm.bot.fights import opening_text
from isekai_dm.combat.reactions import attack_with_reactions, reactions_for
from isekai_dm.gifts.library import load_library
from isekai_dm.gifts.parts import EFFECTS, TRIGGERS
from isekai_dm.rules.features import spend, uses_left


def gift_for(when, kind=None):
    return next(g for g in load_library().gifts if TRIGGERS[g.trigger].when == when and (kind is None or EFFECTS[g.effect].kind == kind))


def swing(f, me, *, ac=None, attacker="goblin-warrior-1"):
    """One goblin attack on the character, outside its turn order."""
    if ac is not None:
        me.ac = ac
    f.enc.turns[attacker].reaction = True
    return attack_with_reactions(f.enc, SRD, me.id, "Scimitar", attacker_id=attacker, reaction=True)


def test_a_gift_answers_a_hit_and_a_would_be_hit(fighter1):
    for when in ("hurt", "attacked"):
        _, f, me = fight_with(replace(fighter1, gift_id=gift_for(when).id))
        for _ in range(12):                                   # a natural 1 or 20 may slip past
            a = swing(f, me, ac=2)
            if not f.enc.turns[me.id].reaction:
                break
        assert any("🌀" in n for n in a.notes) and f.enc.reacted == [(me.id, "gift")]


def test_a_miss_spends_nothing(fighter1):
    _, f, me = fight_with(replace(fighter1, gift_id=gift_for("hurt").id))
    before = me.character
    while swing(f, me, ac=60).hit:
        pytest.skip("a natural 20")
    assert f.enc.turns[me.id].reaction and me.character == before and f.enc.reacted == []


def test_deflect_attacks_and_its_redirect(lin3):
    _, f, me = fight_with(lin3)
    goblin = f.enc.combatants["goblin-warrior-1"]
    kw = reactions_for(f.enc, SRD, goblin, me)[0]
    assert kw == {"deflect": True, "redirect_to": goblin.id}
    while f.enc.turns[me.id].reaction:
        a = swing(f, me, ac=2)
    assert any("deflects" in n for n in a.notes)
    f.enc.turns[me.id].reaction = True
    me.character = spend(SRD, replace(me.character, resources_spent={}), "focus", 3)
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {"deflect": True}


def test_only_the_first_in_the_order_fires(lin3):
    _, f, me = fight_with(replace(lin3, gift_id=gift_for("hurt", "reduce").id))
    goblin = f.enc.combatants["goblin-warrior-1"]
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {"target_gift": True}
    f.enc.auto_reactions[me.id] = ["gift"]
    assert "deflect" in reactions_for(f.enc, SRD, goblin, me)[0]
    f.enc.auto_reactions[me.id] = ["gift", "deflect-attacks"]
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {}


def test_cutting_words_keeps_one_inspiration(mei3):
    _, f, me = fight_with(mei3)
    goblin = f.enc.combatants["goblin-warrior-1"]
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {"cutting_words": (me.id, "attack")}
    me.character = spend(SRD, me.character, "bardic-inspiration", uses_left(SRD, me.character)["bardic-inspiration"] - 1)
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {}


def test_no_reaction_when_used_or_unable(lin3):
    _, f, me = fight_with(lin3)
    goblin = f.enc.combatants["goblin-warrior-1"]
    f.enc.turns[me.id].reaction = False
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {}
    f.enc.turns[me.id].reaction = True
    me.conditions.add("incapacitated")
    assert reactions_for(f.enc, SRD, goblin, me)[0] == {}


def test_switched_off_in_the_profile(lin3):
    _, f, me = fight_with(lin3, reactions_off=["deflect-attacks"])
    assert reactions_for(f.enc, SRD, f.enc.combatants["goblin-warrior-1"], me)[0] == {}


def test_uncanny_metabolism_when_a_fight_starts_with_no_focus(lin3):
    tired = spend(SRD, lin3, "focus", 3)
    _, f, me = fight_with(tired)
    assert uses_left(SRD, me.character)["focus"] == 3 and "Uncanny Metabolism" in opening_text(f)
    _, f, me = fight_with(tired, reactions_off=["uncanny-metabolism"])
    assert uses_left(SRD, me.character)["focus"] == 0 and "Uncanny" not in opening_text(f)
    _, f, me = fight_with(spend(SRD, lin3, "focus", 2))
    assert uses_left(SRD, me.character)["uncanny-metabolism"] == 1


def test_enemy_turns_and_opportunity_attacks_react(lin3):
    seen = ""
    for seed in range(6):
        _, f, me = fight_with(lin3, seed=seed)
        me.ac = 2
        seen += play(f, {"kind": "dodge"})
    assert "deflects" in seen
    seen = ""
    for seed in range(6):
        _, f, me = fight_with(lin3, seed=seed)
        me.ac = 2
        f.enc.start_turn()
        seen += "\n".join(n for a in f.enc.move(SRD, "A8", confirm=True).attacks for n in a.notes)
    assert "deflects" in seen


def test_outside_discord_nothing_fires_by_itself(srd, lin3):
    from helpers import fight
    enc, hero, gobs = fight(srd, lin3, [])
    assert reactions_for(enc, srd, gobs[0], hero) == ({}, None)
    assert attack()["kind"] == "attack"


def test_the_order_puts_uncanny_dodge_after_deflect_and_before_cutting_words(rogue3, mei3):
    from isekai_dm.combat.combatant import from_character
    rogue = replace(rogue3, level=5, gift_id=gift_for("hurt").id)
    _, f, me = fight_with(rogue)
    bard = from_character(SRD, mei3)
    f.enc.combatants[bard.id] = bard
    f.enc.turns[bard.id] = type(f.enc.turns[me.id])()
    f.enc.board.positions[bard.id] = f.enc.board.square("A6")
    f.enc.auto_reactions[bard.id] = []
    foe = f.enc.combatants["goblin-warrior-1"]
    order = []
    for _ in range(3):
        _, who = reactions_for(f.enc, SRD, foe, me)
        order.append(who[1])
        f.enc.auto_reactions[who[0]].append(who[1])
    assert order == ["gift", "uncanny-dodge", "cutting-words"]
