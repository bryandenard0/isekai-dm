"""Plan 13, Task 3: potions, wands and the pearl of power in a fight."""
import base64
import pickle
import random
from dataclasses import replace

import pytest
from helpers import board_fight, next_turn_of
from test_bot_fights import fight as bot_fight
from test_bot_fights import party

from isekai_dm.bot.fights import FightError, check_steps, end_fight, plan_text, resolve_round
from isekai_dm.combat import ActionError
from isekai_dm.combat.hp import apply_damage
from isekai_dm.combat.item_use import usable_items
from isekai_dm.rules import gear
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.items import Item
from isekai_dm.rules.rest import long_rest
from isekai_dm.rules.spellcasting import choose_spells
from isekai_dm.srd import load_srd

SRD = load_srd()
LAYOUT = {"size": [8, 8], "positions": {"goblin-1": "D8", "goblin-2": "H8"}, "party_start": ["D4", "D5"]}


def holding(ch, *keys, **kw):
    for key in keys:
        ch = gear.add(SRD, ch, Item("", key, **kw))
    return ch, [i.id for i in gear.items_of(SRD, ch)][-len(keys):]


def bound(ch, key):
    ch, [i] = holding(ch, key)
    return gear.finish_focus(SRD, gear.set_focus(SRD, ch, i))[0], i


def keys(c):
    return [i.key for i in gear.items_of(SRD, c.character)]


@pytest.fixture
def mage(srd, rin):
    return choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                         prepared=["Magic Missile", "Shield", "Sleep", "Mage Armor"],
                         spellbook=["Magic Missile", "Shield", "Sleep", "Mage Armor", "Thunderwave", "Burning Hands"])


@pytest.mark.parametrize(("key", "dice", "healed"), [
    ("potion-of-healing", 2, 6), ("potion-of-healing-greater", 4, 12), ("potion-of-healing-superior", 8, 24)])
def test_drinking(kaito, key, dice, healed):
    ch, [i] = holding(replace(kaito, max_hp=40, current_hp=5), key)
    enc, hero, _ = board_fight(SRD, ch, [2] * dice, LAYOUT)
    r = enc.use_item(SRD, i)
    assert r.healed == healed and hero.hp == 5 + healed and key not in keys(hero)
    assert "Kaito drinks a" in r.line and f"{healed} HP" in r.line
    assert enc.turns[hero.id].action and not enc.turns[hero.id].bonus_action


def test_a_potion_for_the_dying(kaito, mira):
    ch, ids = holding(kaito, "potion-of-healing", "potion-of-healing")
    enc, hero, _ = board_fight(SRD, ch, [2, 3], LAYOUT, allies=(mira,))
    friend = enc.combatants["Mira"]
    apply_damage(friend, friend.hp, "fire")
    assert friend.hp == 0 and not friend.conscious
    enc.use_item(SRD, ids[0], target="Mira")
    assert friend.hp == 7 and friend.conscious
    enc.board.positions["Mira"] = enc.board.square("D7")
    enc.turns[hero.id].bonus_action = True
    with pytest.raises(ActionError, match="ft away"):
        enc.use_item(SRD, ids[1], target="Mira")
    apply_damage(hero, hero.hp, "fire")
    with pytest.raises(ActionError, match="unconscious"):
        enc.use_item(SRD, ids[1])
    assert keys(hero).count("potion-of-healing") == 1


def test_refusals_spend_nothing(kaito, mira):
    ch, [heal, cloak] = holding(kaito, "potion-of-healing", "cloak-of-protection")
    enc, hero, _ = board_fight(SRD, ch, [], LAYOUT, allies=(mira,))
    for item, target, why in ((heal, None, "full HP"), (heal, "goblin-1", "foe"), (cloak, None, "isn't something"),
                              ("i99", None, "doesn't have")):
        with pytest.raises(ActionError, match=why):
            enc.use_item(SRD, item, target=target)
    enc.combatants["Mira"].dead = True
    with pytest.raises(ActionError, match="dead"):
        enc.use_item(SRD, heal, target="Mira")
    assert enc.turns[hero.id].bonus_action and "potion-of-healing" in keys(hero)


def test_resistance_heroism_invisibility(kaito):
    ch, [fire] = holding(kaito, "potion-of-resistance", damage="fire")
    ch, [brave, unseen] = holding(ch, "potion-of-heroism", "potion-of-invisibility")
    enc, hero, _ = board_fight(SRD, ch, [], LAYOUT)
    assert "fire" in enc.use_item(SRD, fire).line
    assert apply_damage(hero, 4, "fire").taken == 2
    enc.turns[hero.id].bonus_action = True
    enc.use_item(SRD, brave)
    assert hero.temp_hp == 10 and hero.id not in enc.concentration
    enc.rng = FixedRng([10, 3])
    assert enc.save(SRD, hero.id, "dex", 10).blessed == 3
    enc.turns[hero.id].bonus_action = True
    enc.use_item(SRD, unseen)
    assert "invisible" in hero.conditions
    enc.rng = FixedRng([10] * 60)
    next_turn_of(enc, hero.id)
    enc.rng = FixedRng([10, 2])
    assert "invisible" in hero.conditions and enc.save(SRD, hero.id, "dex", 10).blessed == 2
    enc.board.positions["goblin-1"] = enc.board.square("D5")
    enc.rng = FixedRng([1] * 9)
    r = enc.attack(SRD, "goblin-1", "Katana")
    assert "invisible" not in hero.conditions and any("can be seen again" in n for n in r.notes)


def test_wand_of_magic_missiles(kaito):
    ch, [wand] = holding(kaito, "wand-of-magic-missiles")
    enc, hero, foes = board_fight(SRD, ch, [1] * 5, LAYOUT)
    foes[0].hp = foes[0].max_hp = 50
    r = enc.use_item(SRD, wand, target="goblin-1", amount=3)
    assert foes[0].hp == 50 - 10 and r.spell.slot_level == 3 and not enc.turns[hero.id].action
    assert gear.find(SRD, hero.character, wand).spent == 3 and "4 of 7" in r.line
    for amount, why in ((5, "1 to 3"), (0, "1 to 3")):
        enc.turns[hero.id].action = True
        with pytest.raises(ActionError, match=why):
            enc.use_item(SRD, wand, target="goblin-1", amount=amount)
    enc.rng = FixedRng([1] * 5)
    enc.use_item(SRD, wand, target="goblin-1", amount=3)
    enc.turns[hero.id].action = True
    with pytest.raises(ActionError, match="1 charge"):
        enc.use_item(SRD, wand, target="goblin-1", amount=2)
    assert enc.turns[hero.id].action
    kept = hero.character
    enc.rng = FixedRng([1, 1, 1, 2])
    enc.use_item(SRD, wand, target="goblin-1")
    assert gear.find(SRD, hero.character, wand).spent == 7
    hero.character = kept
    enc.turns[hero.id].action = True
    enc.rng = FixedRng([1, 1, 1, 1])
    assert "ash" in enc.use_item(SRD, wand, target="goblin-1").line
    assert "wand-of-magic-missiles" not in keys(hero)


def test_a_long_rest_recharges(kaito, mage):
    ch, [wand] = holding(kaito, "wand-of-magic-missiles")
    ch = replace(ch, pack=tuple({**d, "spent": 7} if d["id"] == wand else d for d in ch.pack))
    r = long_rest(ch, FixedRng([2]))
    assert gear.find(SRD, r.character, wand).spent == 4 and any("3 of 7 charges" in n for n in r.notes)
    assert gear.find(SRD, long_rest(ch).character, wand).spent == 3
    pearled, pearl = bound(mage, "pearl-of-power")
    pearled = replace(pearled, pack=tuple({**d, "spent": 1} if d["id"] == pearl else d for d in pearled.pack))
    assert gear.find(SRD, long_rest(pearled).character, pearl).spent == 0


def test_pearl_of_power(mage):
    ch, pearl = bound(replace(mage, level=5, slots_expended={1: 2, 2: 1}), "pearl-of-power")
    enc, hero, _ = board_fight(SRD, ch, [], LAYOUT)
    r = enc.use_item(SRD, pearl)
    assert hero.character.slots_expended.get(2, 0) == 0 and hero.character.slots_expended[1] == 2
    assert "level 2" in r.line and not enc.turns[hero.id].action
    enc.turns[hero.id].action = True
    with pytest.raises(ActionError, match="Long Rest"):
        enc.use_item(SRD, pearl)
    fresh, pearl = bound(mage, "pearl-of-power")
    enc, hero, _ = board_fight(SRD, fresh, [], LAYOUT)
    with pytest.raises(ActionError, match="no spent spell slot"):
        enc.use_item(SRD, pearl)
    loose, [pearl] = holding(replace(mage, slots_expended={1: 1}), "pearl-of-power")
    enc, hero, _ = board_fight(SRD, loose, [], LAYOUT)
    with pytest.raises(ActionError, match="attuned"):
        enc.use_item(SRD, pearl)
    assert enc.turns[hero.id].action


def test_the_wand_and_what_stops_it(kaito, barbarian1):
    ch, [wand] = holding(barbarian1, "wand-of-magic-missiles")
    enc, hero, _ = board_fight(SRD, ch, [], LAYOUT)
    hero.effects.add("rage")
    with pytest.raises(ActionError, match="raging"):
        enc.use_item(SRD, wand, target="goblin-1")
    assert gear.find(SRD, hero.character, wand).spent == 0 and enc.turns[hero.id].action


def store_with(*keys, hp=None):
    store = party()
    ch, _ = holding(store.character_of("g", "u1"), *keys)
    store.save_character("g", "u1", replace(ch, current_hp=hp or ch.current_hp))
    return bot_fight(store)


def use(item, **kw):
    return {"kind": "use", "item": item, **kw}


def test_the_same_potion_twice():
    _, f = store_with("potion-of-healing", hp=1)
    [s] = check_steps(f, "u1", [use("potion of healing")])
    assert plan_text(f, [s]) == "drink a Potion of Healing"
    with pytest.raises(FightError, match="Potion of Healing"):
        check_steps(f, "u1", [use("potion of healing"), use("potion of healing")])
    f.plans = {"Kaito": [s, s, {"kind": "dodge"}], "Mira": [{"kind": "dodge"}]}
    for g in ("goblin-warrior-1", "goblin-warrior-2"):
        f.enc.combatants[g].hp = 1
        f.enc.combatants[g].conditions.add("incapacitated")
    lines = "\n".join(resolve_round(f, SRD).lines)
    assert lines.count("Kaito drinks") == 1 and lines.count("doesn't have that any more") == 1
    assert "Kaito takes the Dodge action" in lines


def test_which_potion():
    _, f = store_with("potion-of-healing", "potion-of-healing-greater", "potion-of-heroism")

    def chosen(text):
        return check_steps(f, "u1", [use(text)])[0]["name"]
    assert chosen("my potion") == chosen("healing potion") == "Potion of Healing"
    f.enc.combatants["Kaito"].hp = 1
    assert chosen("potion") == "Potion of Greater Healing"
    assert chosen("Potion of Healing") == "Potion of Healing" and chosen("heroism") == "Potion of Heroism"
    with pytest.raises(FightError, match="has no wand.*Potion of Healing"):
        check_steps(f, "u1", [use("wand")])
    [s] = check_steps(f, "u1", [use("heroism", target="Mira")])
    assert plan_text(f, [s]) == "give Mira a Potion of Heroism"
    assert [i.key for i in usable_items(SRD, f.enc.combatants["Kaito"].character)] == [
        "potion-of-healing", "potion-of-healing-greater", "potion-of-heroism"]


def test_the_ai_can_plan_an_item():
    from isekai_dm.ai.fight_ai import ACTION_RULES, ACTION_SCHEMA, STEP_KINDS, action_request
    item = ACTION_SCHEMA["properties"]["steps"]["items"]
    assert "use" in STEP_KINDS and "item" in item["required"] and "use (item:" in ACTION_RULES
    r = action_request(model="m", name="Kaito", text="I drink my potion", square="A1", board="", weapons=[], spells=[],
                       others=[], items=["Potion of Healing"])
    assert "Items: Potion of Healing" in r.messages[0]["content"]


def test_used_up_after_the_fight():
    store, f = store_with("potion-of-healing", hp=1)
    f.enc.current = "Kaito"
    f.enc.use_item(SRD, gear.items_of(SRD, f.enc.combatants["Kaito"].character)[-1].id)
    end_fight(store, "g", f)
    assert "potion-of-healing" not in [i.key for i in gear.items_of(SRD, store.character_of("g", "u1"))]


def test_an_old_fight_loads():
    """A fight saved before packs: its characters and its steps lack the new fields."""
    from isekai_dm.bot.fights import Fight
    _, f = bot_fight()
    for c in f.enc.combatants.values():
        if c.character is not None:
            for k in ("copper", "pack", "focus"):
                del c.character.__dict__[k]
    f.plans = {"Kaito": [{"kind": "dodge"}], "Mira": [{"kind": "dodge"}]}
    doc = {**f.to_doc(), "encounter": base64.b64encode(pickle.dumps(f.enc)).decode("ascii")}
    again = Fight.from_doc(doc)
    assert again.enc.combatants["Kaito"].character.pack is None
    assert resolve_round(again, SRD).lines
    assert usable_items(SRD, again.enc.combatants["Kaito"].character) == []


def test_rests_pass_their_dice(kaito):
    from isekai_dm.bot.rests import rest_between_sessions
    store = party()
    ch, [wand] = holding(store.character_of("g", "u1"), "wand-of-magic-missiles")
    store.save_character("g", "u1", replace(ch, pack=tuple({**d, "spent": 7} if d["id"] == wand else d for d in ch.pack)))
    rest_between_sessions(store, "g", "Lanterns", random.Random(1))
    assert gear.find(SRD, store.character_of("g", "u1"), wand).spent == 7 - (1 + random.Random(1).randint(1, 6))
