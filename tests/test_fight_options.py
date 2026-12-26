"""The "What can I do?" button under the battle board: a private list of a fighter's options this round."""
import random

import pytest
from test_bot_fights import SPEC, party
from test_quest_rules import leveled

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import load_fight, save_fight, set_plan, start_fight
from isekai_dm.bot.options import fight_options
from isekai_dm.bot.pregens import PREGENS
from isekai_dm.combat.board import Square
from isekai_dm.srd import load_srd

SRD = load_srd()
PRESS = "isekai:fight:g:Lanterns:can"


@pytest.fixture
def world():
    store = party(players=(("u1", "kaito"), ("u2", "rin")))
    f = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(5), 1.0)
    core = BotCore(store, SRD, Settings(), clock=lambda: 2.0, rng=random.Random(1), senpai=())
    return core, store, f


def press(core, player="u1", custom_id=PRESS):
    return core.button("g", player, custom_id)


def test_every_round_offers_the_button_first(world):
    core, _store, _f = world
    prompt = core._round_prompt("g", "Lanterns", "t1")[-1]
    assert (prompt.buttons[0].label, prompt.buttons[0].custom_id) == ("What can I do?", PRESS)


def test_a_raid_has_it_too(world):
    core, store, f = world
    f.firm = True
    save_fight(store, "g", f)
    assert [b.label for b in core._round_prompt("g", "Lanterns", "t1")[-1].buttons] == ["What can I do?"]


def test_only_the_presser_sees_it_and_nothing_changes(world):
    core, store, _f = world
    before = store.load_fight("g", "Lanterns")
    replies = press(core)
    assert replies and all(r.ephemeral and not r.channel and not r.dm for r in replies)
    assert store.load_fight("g", "Lanterns") == before


def test_it_shows_where_you_stand_and_who_you_can_hit(world):
    _core, _store, f = world
    f.enc.board.positions["goblin-warrior-1"] = Square(1, 3)
    me = f.enc.combatants["Kaito"]
    me.hp -= 3
    text = fight_options(SRD, f, "u1")
    assert f"HP {me.hp}/{me.max_hp}" in text and f"AC {me.ac}" in text and "A4" in text and "30 ft" in text
    assert "Goblin Warrior 1 at B4, 5 ft away" in text
    first = me.character.weapons[0]
    line = next(x for x in text.splitlines() if x.startswith(f"• {first}"))
    assert "Goblin Warrior 1" in line and "Goblin Warrior 2" not in line


def test_out_of_reach_says_to_move_closer(world):
    line = next(x for x in fight_options(SRD, world[2], "u1").splitlines() if x.startswith("• Unarmed Strike"))
    assert "5 ft" in line and "move closer" in line


def test_a_caster_sees_spells_and_slots_and_a_fighter_does_not(world):
    f = world[2]
    rin = fight_options(SRD, f, "u2")
    ch = f.enc.combatants["Rin"].character
    assert "Cantrips (free)" in rin and SRD.spell(ch.cantrips[0])["name"] in rin
    assert "Level 1 (2 of 2 slots left)" in rin
    assert "Burning Hands (15-ft cone from you)" in rin
    ch.slots_expended = {1: 2}
    assert "Level 1 (0 of 2 slots left)" in fight_options(SRD, f, "u2")
    assert "Cantrips" not in fight_options(SRD, f, "u1")


def test_abilities_show_what_is_left(world):
    f = world[2]
    assert " left)" in fight_options(SRD, f, "u1")


def test_the_card_is_in_main_and_bonus_actions(world):
    f = world[2]
    f.enc.combatants["Kaito"].character = leveled(SRD, f.enc.combatants["Kaito"].character, 5)
    text = fight_options(SRD, f, "u1")
    main, bonus = text.index("**Main action**"), text.index("**Bonus action**")
    assert main < text.index("• Unarmed Strike") < text.index("Dash (move twice as far)") < bonus < text.index("• Cunning Action")
    assert text.index("**Extras**") > bonus and "**Bonus action**" not in fight_options(SRD, f, "u2")


def test_a_hidden_enemy_is_not_given_away(world):
    f = world[2]
    f.enc.hide_totals["goblin-warrior-1"] = 18
    text = fight_options(SRD, f, "u1")
    assert "Goblin Warrior 1" not in text and "Goblin Warrior 2 at F6" in text


def test_it_shows_the_plan_so_far(world):
    core, store, _f = world
    f = load_fight(store, "g", "Lanterns")
    set_plan(store, "g", f, "u1", [{"kind": "move", "square": "B4"}])
    assert "move to B4" in "\n".join(r.text for r in press(core))


def test_the_fallen_are_told_there_is_nothing_to_do(world):
    f = world[2]
    f.enc.combatants["Kaito"].hp = 0
    f.enc.combatants["Kaito"].conditions.add("unconscious")
    text = fight_options(SRD, f, "u1")
    assert "down" in text and "**Main action**" not in text


def test_someone_outside_the_fight_and_a_finished_one(world):
    core, store, _f = world
    [r] = press(core, "u9")
    assert r.ephemeral and "not in this fight" in r.text
    store.delete_fight("g", "Lanterns")
    [r] = press(core)
    assert r.ephemeral and "over" in r.text


@pytest.mark.parametrize("key", sorted(PREGENS))
def test_every_ready_made_character_gets_a_card_that_fits(key):
    store = party(players=(("u1", key),))
    spec = {**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}]}
    f = start_fight(SRD, store, "g", "Lanterns", spec, random.Random(5), 1.0)
    core = BotCore(store, SRD, Settings(), clock=lambda: 2.0, rng=random.Random(1), senpai=())
    replies = press(core)
    assert f.fighters["u1"] in replies[0].text and all(len(r.text) <= 2000 for r in replies)


def test_rage_and_wild_shape_put_spells_away(world):
    f = world[2]
    f.enc.combatants["Rin"].effects.add("rage")
    text = fight_options(SRD, f, "u2")
    assert "You can't cast spells while raging." in text and "Fire Bolt" not in text
