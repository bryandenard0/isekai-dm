"""What the review of the fight Gifts found: each of these went wrong once."""
from dataclasses import replace

import pytest
from test_bot_abilities import ability, attack, core_with, fight_with, planned, play, say
from trickkit import holder, on_board

from isekai_dm.combat import ActionError
from isekai_dm.combat.hp import apply_damage
from isekai_dm.gifts.use import gift_uses_left
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError


@pytest.mark.parametrize("level", [1, 3, 5])
def test_not_yet_ends_in_a_fall_at_every_level(srd, mira, level):
    enc, me, _ = on_board(srd, replace(mira, level=level), "Not Yet")
    me.hp = 5
    enc.after_damage(me.id, apply_damage(me, 5, "slashing"))
    assert me.conscious
    left = gift_uses_left(me.character)
    enc.end_turn()                                             # still this turn: the time runs to the end of the next
    while enc.current != me.id:
        enc.end_turn()
    enc.start_turn()
    enc.end_turn()
    assert me.down and gift_uses_left(me.character) == left


def test_a_statue_casts_no_attack_spells(srd, wizard1):
    enc, me, _ = on_board(srd, wizard1, "Statue Breath")
    enc.use_gift(srd)
    with pytest.raises(SpellError, match="statue"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    assert enc.turns[me.id].action


def test_a_stopped_clock_lets_no_ability_hurt(srd, cleric3):
    from isekai_dm.combat.abilities import run_ability
    enc, me, gobs = on_board(srd, cleric3, "Stopped Clock")
    enc.use_gift(srd)
    enc.end_turn()
    enc.start_turn()
    before = me.character
    step = {"name": "divine-spark", "target": "goblin-1", "option": "radiant"}
    with pytest.raises(ActionError, match="clock has stopped"):
        run_ability(enc, srd, step)
    assert gobs[0].hp == 60 and me.character == before and enc.turns[me.id].action
    me.hp = 1
    run_ability(enc, srd, {**step, "target": me.id, "option": "heal"})
    assert me.hp > 1


def test_no_punches_as_a_statue(srd, lin):
    from isekai_dm.combat.abilities import run_ability
    enc, me, _ = on_board(srd, lin, "Statue Breath")
    enc.use_gift(srd)
    enc.turns[me.id].bonus_action = True
    with pytest.raises(ActionError, match="statue"):
        run_ability(enc, srd, {"name": "unarmed-strike", "target": "goblin-1"})
    with pytest.raises(ActionError, match="statue"):
        enc.grapple(srd, "goblin-1")


def test_cowards_door_ends_the_walk(srd, mira):
    enc, me, _ = on_board(srd, mira, "Coward's Door", g2="L12")
    me.ac, me.hp, me.max_hp = 5, 60, 60
    enc.rng = FixedRng([15] + [3] * 30)
    r = enc.move(srd, "E9", confirm=True)
    text = "\n".join(n for a in r.attacks for n in a.notes)
    assert "Coward's Door" in text
    assert f"appears at {enc.position(me.id)}." in text and enc.position(me.id) != "E9"
    assert not any("moves to E9" in n for n in r.notes)


@pytest.mark.parametrize("name, words", [("Paper Road", "works in the story"), ("Mirror Wound", "fires by itself"),
                                         ("Cat's Landing", "always on")])
def test_i_use_my_gift_gets_a_plain_answer(mira, name, words):
    client = planned()
    core = core_with(holder(mira, name), "B4", client=client)[0]
    [r] = say(core, "I use my Gift")
    assert name in r.text and words in r.text
    assert name in client.requests[0].messages[0]["content"]


def test_my_gift_is_the_gift(srd, mira):
    from isekai_dm.combat.abilities import find_ability
    assert find_ability(srd, holder(mira, "Paper Double"), "my gift").key == "gift"


@pytest.mark.parametrize("name, step", [("Gate Step", {"option": "K10"}), ("Rewound Step", {})])
def test_a_hidden_holders_square_stays_secret(srd, kaito, name, step):
    enc, me, _ = on_board(srd, kaito, name, g1="L12", g2="L11")
    enc._reveal_hidden = lambda *a, **k: []                    # still out of everyone's sight
    enc.hide_totals = {me.id: 20}
    text = "\n".join(enc.use_gift(srd, **step).split("\n"))
    if name == "Rewound Step":
        enc.move(srd, "E8")
        enc.end_turn()
        text = "\n".join(enc.end_turn_notes)
        assert enc.position(me.id) == "E5"
    assert name in text and "K10" not in text and "E5" not in text


def test_second_glance_waits_for_the_miss(mira):
    """Two attacks, and the first one hits: the planned second look is still there for the second."""
    _, f, me = fight_with(holder(replace(mira, level=5), "Second Glance"), "B4")
    left = gift_uses_left(me.character)
    f.enc.rng = FixedRng([15, 3, 3, 2, 15] + [3] * 60)
    said = play(f, ability("gift"), attack(), ac=12)
    assert "Second Glance: " in said and gift_uses_left(f.enc.combatants[me.name].character) == left - 1
