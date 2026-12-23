"""Plan 13, Task 2: a pack, attunement, and what the gear in it does."""
import json
from dataclasses import replace

import pytest
from helpers import board_fight, fight

from isekai_dm.ai.checks import resolve_check
from isekai_dm.bot.fights import FightError, check_steps
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.hp import apply_damage, death_save
from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, initiative_bonus, passive_perception, save_bonus, skill_bonus, speed
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.items import Item, ItemError, usable_by
from isekai_dm.rules.resolve import ability_check, saving_throw, weapon_attack
from isekai_dm.rules.rest import long_rest, short_rest


def give(srd, ch, key, **kw):
    """Add an item; returns (character, its id)."""
    ch = gear.add(srd, ch, Item("", key, **kw))
    return ch, gear.items_of(srd, ch)[-1].id


def wearing(srd, ch, key, **kw):
    ch, i = give(srd, ch, key, **kw)
    return gear.wear(srd, ch, i)


def attuned(srd, ch, key, **kw):
    """Worn (if it can be) and attuned."""
    ch, i = give(srd, ch, key, **kw)
    if gear.items_of(srd, ch)[-1].magic.slot:
        ch = gear.wear(srd, ch, i)
    return gear.finish_focus(srd, gear.set_focus(srd, ch, i))[0]


def ids(srd, ch, key):
    return [i.id for i in gear.items_of(srd, ch) if i.key == key]


def saved(ch):
    return Character.from_dict(json.loads(json.dumps(ch.to_dict())))


def test_an_old_character_keeps_its_gear(srd, mira):
    old = mira.to_dict()
    for key in ("copper", "pack", "focus"):
        del old[key]
    ch = Character.from_dict(json.loads(json.dumps(old)))
    assert (ch.copper, ch.pack, ch.focus) == (0, None, None)
    assert armor_class(srd, ch) == armor_class(srd, mira) and ch.weapons == ("Katana",)
    assert [(i.key, i.worn) for i in gear.items_of(srd, ch)] == [("chain-mail", True), ("shield", True), ("katana", True)]
    ch, _ = give(srd, ch, "potion-of-healing")
    assert (ch.armor, ch.shield, ch.weapons) == ("chain-mail", True, ("Katana",))
    assert saved(ch) == ch and len(ch.pack) == 4


def test_a_new_item_has_its_own_id(srd, mira):
    ch, a = give(srd, mira, "diamond")
    ch, b = give(srd, ch, "diamond")
    assert a != b
    ch, item = gear.remove(srd, ch, a)
    assert item.key == "diamond" and ids(srd, ch, "diamond") == [b]
    with pytest.raises(ItemError, match="doesn't have"):
        gear.remove(srd, ch, a)


def test_armor_class_and_saves(srd, mira, rin):
    ac, wis = armor_class(srd, mira), save_bonus(mira, "wis")
    ch = attuned(srd, attuned(srd, mira, "cloak-of-protection"), "ring-of-protection")
    assert armor_class(srd, ch) == ac + 2 and save_bonus(ch, "wis") == wis + 2
    assert saving_throw(ch, "wis", dc=10, rng=FixedRng([10])).bonus == wis + 2
    stone = attuned(srd, mira, "stone-of-good-luck")
    assert save_bonus(stone, "wis") == wis + 1 and armor_class(srd, stone) == ac
    assert from_character(srd, ch).ac == ac + 2 and from_character(srd, ch).save_bonuses["wis"] == wis + 2
    assert armor_class(srd, wearing(srd, mira, "shield-1")) == ac + 1
    assert armor_class(srd, wearing(srd, mira, "armor-1", base="chain-mail")) == ac + 1
    bare = armor_class(srd, rin)
    bracers = attuned(srd, rin, "bracers-of-defense")
    assert armor_class(srd, bracers) == bare + 2
    assert armor_class(srd, attuned(srd, mira, "bracers-of-defense")) == ac
    assert armor_class(srd, replace(bracers, shield=True)) == armor_class(srd, replace(rin, shield=True))


def test_the_stone_helps_checks(srd, kaito):
    ch = attuned(srd, kaito, "stone-of-good-luck")
    r = ability_check(srd, ch, "wis", skill="perception", dc=10, rng=FixedRng([10]))
    assert ("Stone of Good Luck", 1) in r.parts
    assert skill_bonus(srd, ch, "perception") == skill_bonus(srd, kaito, "perception") + 1
    assert passive_perception(srd, ch) == passive_perception(srd, kaito) + 1
    assert initiative_bonus(srd, ch) == initiative_bonus(srd, kaito) + 1
    assert ability_check(srd, ch, "str", dc=10, rng=FixedRng([10])).total == 11


def test_magic_weapons(srd, mira, fen):
    plain = weapon_attack(srd, mira, "Longsword", target_ac=5, rng=FixedRng([10, 5]))
    for key, n in (("weapon-1", 1), ("weapon-2", 2)):
        ch = wearing(srd, mira, key, base="longsword")
        assert ch.weapons == ("Katana", f"Longsword +{n}")
        r = weapon_attack(srd, ch, f"Longsword +{n}", target_ac=5, rng=FixedRng([10, 5]))
        assert r.attack_bonus == plain.attack_bonus + n and r.weapon.display_name == f"Longsword +{n}"
        assert r.damage + sum(x for _, x, _ in r.extra) == plain.damage + n
    katana = wearing(srd, mira, "weapon-1", base="katana")
    assert weapon_attack(srd, katana, "Katana +1", target_ac=5, rng=FixedRng([10, 5])).attack_bonus == plain.attack_bonus + 1
    ch = wearing(srd, mira, "vicious-weapon", base="mace")
    r = weapon_attack(srd, ch, "Vicious Mace", target_ac=5, rng=FixedRng([10, 3, 4, 5]))
    assert ("Vicious", 9, "bludgeoning") in r.extra
    r = weapon_attack(srd, ch, "Vicious Mace", target_ac=5, rng=FixedRng([20, 3, 3, 1, 2, 3, 4]))
    assert ("Vicious", 10, "bludgeoning") in r.extra
    bow = weapon_attack(srd, fen, "Yumi", target_ac=5, rng=FixedRng([10, 5]))
    ch = attuned(srd, fen, "bracers-of-archery")
    r = weapon_attack(srd, ch, "Yumi", target_ac=5, rng=FixedRng([10, 5]))
    assert ("Bracers of Archery", 2, "piercing") in r.extra and r.attack_bonus == bow.attack_bonus


def test_bracers_teach_the_bow(srd, rin):
    bow = Item("x", "longbow")
    assert not usable_by(srd, rin, bow)
    ch = attuned(srd, rin, "bracers-of-archery")
    assert usable_by(srd, ch, bow)
    assert ("Proficiency", 2) in weapon_attack(srd, ch, "Longbow", target_ac=5, rng=FixedRng([10, 5])).parts


def test_a_magic_weapon_hits_harder_in_a_fight(srd, mira):
    ch = wearing(srd, mira, "weapon-1", base="longsword")
    enc, _hero, _gobs = fight(srd, ch, [10, 5, 5])
    r = enc.attack(srd, "goblin-1", "Longsword +1", ranged=False, within_5ft=True)
    assert r.name == "Longsword +1" and ("Magic weapon", 1, "slashing") in r.extra


def test_a_weapon_you_do_not_hold(srd, mira):
    ch, _ = give(srd, mira, "weapon-1", base="longsword")
    assert ch.weapons == ("Katana",)
    plain = weapon_attack(srd, mira, "Longsword", target_ac=5, rng=FixedRng([10, 5]))
    r = weapon_attack(srd, ch, "Longsword +1", target_ac=5, rng=FixedRng([10, 5]))
    assert (r.attack_bonus, r.extra, r.weapon.display_name) == (plain.attack_bonus, (), "Longsword")
    f = Plan(srd, ch)
    for name in ("Longsword +1", "Longsword +3"):
        with pytest.raises(FightError, match=r"no Longsword \+"):
            check_steps(f, "u1", [{"kind": "attack", "weapon": name, "target": "goblin-1"}])


class Plan:
    """Just enough of a bot fight to check a plan against."""

    def __init__(self, srd, ch):
        self.enc, self.me, _ = board_fight(srd, ch, [10] * 50, LAYOUT)
        self.fighters = {"u1": ch.name}
        self.names = {c: c for c in self.enc.combatants}


LAYOUT = {"size": [8, 8], "positions": {"goblin-1": "D4", "goblin-2": "H8"}, "party_start": ["D5"]}


def test_the_plain_name_finds_the_magic_one(srd, mira):
    f = Plan(srd, wearing(srd, mira, "weapon-1", base="longsword"))
    [s] = check_steps(f, "u1", [{"kind": "attack", "weapon": "longsword", "target": "goblin-1"}])
    assert s["weapon"] == "Longsword +1"


def test_what_can_be_worn(srd, mira, rin, goro):
    ch, plate = give(srd, mira, "plate-armor")
    ch = gear.wear(srd, ch, plate)
    assert ch.armor == "plate-armor" and [i.key for i in gear.items_of(srd, ch) if i.worn].count("chain-mail") == 0
    ch = wearing(srd, wearing(srd, ch, "shield-1"), "shield-2")
    assert ch.shield and [i.key for i in gear.items_of(srd, ch) if i.worn and "shield" in i.key] == ["shield-2"]
    for one, two in (("cloak-of-protection", "cloak-of-elvenkind"), ("bracers-of-archery", "bracers-of-defense"),
                     ("brooch-of-shielding", "periapt-of-wound-closure"), ("boots-of-elvenkind", "boots-of-elvenkind")):
        both = wearing(srd, wearing(srd, mira, one), two)
        worn = [i for i in gear.items_of(srd, both) if i.worn and i.key in (one, two)]
        assert [i.key for i in worn] == [two]
    rings = wearing(srd, wearing(srd, mira, "ring-of-protection"), "ring-of-resistance", damage="fire")
    rings, third = give(srd, rings, "ring-of-resistance", damage="cold")
    with pytest.raises(ItemError, match="two rings.*Ring of Protection.*Ring of Fire Resistance"):
        gear.wear(srd, rings, third)
    for ch, key in ((rin, "chain-mail"), (rin, "shield"), (rin, "plate-armor")):
        ch, i = give(srd, ch, key)
        with pytest.raises(ItemError, match="trained"):
            gear.wear(srd, ch, i)
    ch, i = give(srd, mira, "potion-of-healing")
    with pytest.raises(ItemError, match="isn't something you wear"):
        gear.wear(srd, ch, i)


def test_a_shield_and_two_handed_weapons(srd, goro, mira):
    two = replace(goro, weapons=("Nodachi",))
    ch, i = give(srd, two, "shield")
    with pytest.raises(ItemError, match="two hands"):
        gear.wear(srd, ch, i)
    ch, i = give(srd, goro, "shield")                     # a Handaxe leaves a hand free
    assert gear.wear(srd, ch, i).shield
    ch, i = give(srd, mira, "greatsword")
    ch = gear.take_off(srd, ch, ids(srd, ch, "katana")[0])
    with pytest.raises(ItemError, match="two hands"):
        gear.wear(srd, ch, i)


def test_heavy_armor_slows_the_weak(srd, mira):
    weak = replace(mira, ability_scores={**mira.ability_scores, "str": 12})
    assert speed(srd, mira) == mira.speed and speed(srd, weak) == mira.speed - 10


def test_a_pact_moves_to_the_weapon_in_hand(srd, mira):
    ch = replace(mira, pact_weapon="Katana")
    ch, i = give(srd, ch, "weapon-1", base="longsword")
    ch = gear.wear(srd, ch, i)
    assert ch.pact_weapon == "Katana"
    ch, _ = gear.remove(srd, ch, ids(srd, ch, "katana")[0])
    assert ch.pact_weapon == "Longsword +1"


def test_attunement(srd, mira):
    ch, cloak = give(srd, mira, "cloak-of-protection")
    ch = gear.wear(srd, ch, cloak)
    ac = armor_class(srd, mira)
    assert armor_class(srd, ch) == ac                     # worn, but not attuned yet
    ch = gear.set_focus(srd, ch, cloak)
    assert armor_class(srd, ch) == ac and saved(ch) == ch
    rested = short_rest(srd, ch, 0, FixedRng([]))
    assert armor_class(srd, rested.character) == ac + 1 and rested.character.focus is None
    assert any("attuned to the Cloak of Protection" in n for n in rested.notes)
    slept = long_rest(ch)
    assert armor_class(srd, slept.character) == ac + 1 and any("Cloak of Protection" in n for n in slept.notes)
    ch = rested.character
    ch = attuned(srd, attuned(srd, ch, "ring-of-protection"), "stone-of-good-luck")
    fourth, i = give(srd, ch, "brooch-of-shielding")
    with pytest.raises(ItemError, match="three.*Cloak of Protection.*Ring of Protection.*Stone of Good Luck"):
        gear.set_focus(srd, fourth, i)
    let_go = gear.finish_focus(srd, gear.set_focus(srd, ch, cloak))
    assert "no longer attuned" in let_go[1] and armor_class(srd, let_go[0]) == ac + 1
    gone, item = gear.remove(srd, ch, cloak)
    assert not item.attuned and not item.worn and armor_class(srd, gone) == ac + 1


def test_attunement_refusals(srd, mira, rin):
    ch, i = give(srd, attuned(srd, mira, "ring-of-protection"), "ring-of-protection")
    with pytest.raises(ItemError, match="two of the same"):
        gear.set_focus(srd, ch, i)
    ch, i = give(srd, mira, "pearl-of-power")
    with pytest.raises(ItemError, match="spellcaster"):
        gear.set_focus(srd, ch, i)
    ch, i = give(srd, mira, "weapon-1", base="longsword")
    with pytest.raises(ItemError, match="needs no attunement"):
        gear.set_focus(srd, ch, i)
    ch, i = give(srd, rin, "pearl-of-power")
    ch = gear.set_focus(srd, ch, i)
    ch, _ = gear.remove(srd, ch, i)
    assert ch.focus is None and gear.finish_focus(srd, ch) == (ch, None)


def test_adamantine_softens_a_critical_hit(srd, mira):
    ch = wearing(srd, mira, "adamantine-armor", base="chain-mail")
    for hero_ch, crit in ((mira, True), (ch, False)):
        enc, hero, _gobs = fight(srd, hero_ch, [20] + [3] * 9)
        r = enc.attack(srd, hero.id, "Scimitar", attacker_id="goblin-1", reaction=True, ranged=False, within_5ft=True)
        assert r.hit and r.critical is crit


def test_the_brooch(srd, mira, rin):
    c = from_character(srd, attuned(srd, mira, "brooch-of-shielding"))
    assert "force" in c.resistances
    from isekai_dm.combat.spells import resolve_spell
    from isekai_dm.rules.spellcasting import choose_spells
    from isekai_dm.srd.spell_profiles import spell_profile
    mage = from_character(srd, choose_spells(
        srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
        prepared=["Magic Missile", "Shield", "Sleep", "Mage Armor"],
        spellbook=["Magic Missile", "Shield", "Sleep", "Mage Armor", "Thunderwave", "Burning Hands"]))
    outcomes, *_ = resolve_spell(srd, mage, spell_profile(srd, "magic-missile"), [c], slot=1, rng=FixedRng([4] * 3))
    assert c.hp == c.max_hp and any("Brooch of Shielding" in n for o in outcomes for n in o.notes)


def test_a_ring_of_resistance(srd, mira):
    c = from_character(srd, wearing(srd, mira, "ring-of-resistance", damage="fire"))
    assert apply_damage(c, 10, "fire").taken == 5
    assert apply_damage(c, 4, "cold").taken == 4


@pytest.mark.parametrize("rolled", [1, 9])
def test_the_periapt(srd, mira, rolled):
    ch = attuned(srd, mira, "periapt-of-wound-closure")
    c = from_character(srd, ch)
    c.hp = 0
    r = death_save(c, FixedRng([rolled]))
    assert r.success and c.death_successes == 1 and c.death_failures == 0
    hurt = replace(ch, current_hp=1)
    con = 2
    assert short_rest(srd, hurt, 1, FixedRng([2])).healed == 2 * (2 + con)


def test_advantage_from_gear(srd, kaito):
    for key in ("cloak-of-elvenkind", "boots-of-elvenkind"):
        ch = attuned(srd, kaito, key) if "cloak" in key else wearing(srd, kaito, key)
        assert gear.check_edge(srd, ch, "stealth")[0] and not gear.check_edge(srd, ch, "perception")[0]
        assert check(srd, ch, "dex", "Stealth").roll.mode is RollMode.ADVANTAGE
    eyes = wearing(srd, kaito, "eyes-of-the-eagle")
    assert check(srd, eyes, "wis", "Perception").roll.mode is RollMode.ADVANTAGE
    assert passive_perception(srd, eyes) == passive_perception(srd, kaito) + 5


def check(srd, ch, ability, skill, rng=(10, 12)):
    return resolve_check(srd, {ch.name.lower(): (ch, True)}, {
        "character": ch.name, "kind": "check", "ability": ability, "skill": skill, "dc": 12, "reason": "x"},
        FixedRng(list(rng))).check


def test_the_cloak_is_hard_to_spot(srd, kaito):
    ch = attuned(srd, kaito, "cloak-of-elvenkind")
    enc, hero, _gobs = fight(srd, ch, [15, 16])
    enc.hide(srd, concealed=True)
    assert hero.id in enc.hide_totals
    enc.end_turn()
    enc.start_turn()
    enc.rng = FixedRng([20, 2])
    assert enc.search(srd, hero.id).roll.mode is RollMode.DISADVANTAGE


def test_the_war_mages_wand(srd, rin):
    from isekai_dm.combat.casting import casting_numbers
    ch = attuned(srd, rin, "wand-of-the-war-mage-1")
    a, b = (casting_numbers(srd, from_character(srd, c), "fire-bolt") for c in (rin, ch))
    assert b.attack_bonus == a.attack_bonus + 1 and b.dc == a.dc


def test_the_wand_ignores_half_cover(srd, rin):
    from isekai_dm.rules.spellcasting import choose_spells
    mage = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                         prepared=["Magic Missile", "Shield", "Sleep", "Mage Armor"],
                         spellbook=["Magic Missile", "Shield", "Sleep", "Mage Armor", "Thunderwave", "Burning Hands"])
    layout = {"size": [8, 8], "positions": {"goblin-1": "D1", "goblin-2": "D4"}, "party_start": ["D8"]}
    acs = []
    for ch in (mage, attuned(srd, mage, "wand-of-the-war-mage-1")):
        enc, _hero, foes = board_fight(srd, ch, [10, 5, 5], layout)
        r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
        acs.append(r.outcomes[0].target_ac - foes[0].ac)
    assert acs == [2, 0]


def test_armor_that_clanks(srd, mira):
    assert check(srd, mira, "dex", "Stealth").roll.mode is RollMode.DISADVANTAGE
    assert check(srd, mira, "dex", None).roll.mode is RollMode.NORMAL
    enc, _hero, _ = fight(srd, mira, [15, 16])
    assert enc.hide(srd, concealed=True).roll.mode is RollMode.DISADVANTAGE


def test_advantage_and_disadvantage_cancel(srd, mira, kaito):
    boots = wearing(srd, mira, "boots-of-elvenkind")
    assert check(srd, boots, "dex", "Stealth").roll.mode is RollMode.NORMAL
    enc, _hero, _ = fight(srd, boots, [15])
    assert enc.hide(srd, concealed=True).roll.mode is RollMode.NORMAL
    priced = replace(wearing(srd, kaito, "boots-of-elvenkind"), gift_unsteady=True)
    assert check(srd, priced, "dex", "Stealth").roll.mode is RollMode.NORMAL


def test_the_status_card(srd, mira):
    from isekai_dm.present.status import render_status
    ch = replace(attuned(srd, mira, "cloak-of-protection"), copper=1250)
    card = render_status(srd, ch)
    assert "Gold: 12 gp 5 sp" in card and "Attuned: Cloak of Protection" in card
    assert "Attuned" not in render_status(srd, mira) and "Gold: 0 gp" in render_status(srd, mira)


def test_a_wild_shape_keeps_its_ring(srd, mira):
    """Worn gear goes on working in Beast form: protection adds to the Beast's own numbers."""
    from isekai_dm.rules.character import build_character
    from isekai_dm.rules.features import choose_class_options
    from isekai_dm.rules.levelup import level_up
    druid = build_character(srd, name="Hana", class_name="Druid", species_name="Human", background_name="Acolyte",
                            scores={"str": 8, "dex": 13, "con": 14, "int": 10, "wis": 15, "cha": 12},
                            background_increase={"wis": 2, "cha": 1}, class_skills=["Nature", "Survival"])
    del choose_class_options, level_up
    druid = replace(druid, level=2, wild_forms=("wolf",))
    acs = []
    for ch in (druid, attuned(srd, druid, "ring-of-protection")):
        enc, hero, _ = fight(srd, ch, [10] * 5)
        enc.wild_shape(srd, "wolf")
        acs.append((hero.ac, hero.save_bonuses["dex"]))
    assert acs[1] == (acs[0][0] + 1, acs[0][1] + 1)


def test_monsters_have_no_gear(srd):
    assert from_monster(srd, "Goblin Warrior", combatant_id="g").character is None


def test_a_shield_doesnt_stay_beside_a_two_handed_weapon(srd, mira):
    """Not by putting away the one-handed weapon either."""
    ch = wearing(srd, mira, "greatsword")                          # ready beside the Katana
    [katana], [shield] = ids(srd, ch, "katana"), ids(srd, ch, "shield")
    for away in (gear.take_off, gear.remove):
        with pytest.raises(ItemError, match="two hands"):
            away(srd, ch, katana)
    assert not gear.take_off(srd, gear.take_off(srd, ch, shield), katana).shield
    bow = replace(mira, weapons=("Longbow",))                      # an old sheet can still use its pack
    ch, potion = give(srd, bow, "potion-of-healing")
    assert gear.remove(srd, ch, potion)[0].shield
