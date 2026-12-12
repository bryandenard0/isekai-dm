import pytest

from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.resolve import ability_check
from isekai_dm.rules.spellcasting import always_prepared, choose_spells

BARD_6 = ["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave", "Hold Person"]


def test_cleric_order_choices(srd, sora):
    p = choose_class_options(srd, sora, order="Protector")
    assert p.order == "protector" and "martial-weapons" in p.weapon_proficiencies
    with pytest.raises(CreationError, match="Divine Order"):
        choose_class_options(srd, sora)
    with pytest.raises(CreationError, match="Divine Order"):
        choose_class_options(srd, sora, order="Paladin")


def test_order_only_for_clerics(srd, mei):
    with pytest.raises(CreationError, match="Divine Order"):
        choose_class_options(srd, mei, order="protector")


def test_thaumaturge_extra_cantrip_and_check_bonus(srd, sora):
    t = choose_class_options(srd, sora, order="thaumaturge")
    t = choose_spells(srd, t, cantrips=["Sacred Flame", "Guidance", "Spare the Dying", "Light"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])
    r = ability_check(srd, t, "int", skill="Religion", dc=10, rng=FixedRng([5]))
    assert ("Thaumaturge", 3) in r.parts
    assert ("Thaumaturge", 3) not in ability_check(srd, t, "int", skill="History", dc=10, rng=FixedRng([5])).parts
    with pytest.raises(CreationError, match="3 cantrips"):                     # a Protector doesn't get the extra
        choose_spells(srd, choose_class_options(srd, sora, order="protector"),
                      cantrips=["Sacred Flame", "Guidance", "Spare the Dying", "Light"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


def test_cleric_grows_prepared_list(srd, cleric1):
    c2 = level_up(srd, cleric1, prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Command"])
    assert len(c2.prepared_spells) == 5
    with pytest.raises(CreationError, match="prepare"):
        level_up(srd, c2, subclass="Life Domain")
    c3 = level_up(srd, c2, subclass="Life Domain",
                  prepared=["Bless", "Guiding Bolt", "Healing Word", "Command", "Spiritual Weapon", "Hold Person"])
    assert {"aid", "bless", "cure-wounds", "lesser-restoration"} <= set(always_prepared(srd, c3))


def test_cleric_needs_prepared_on_level_2(srd, cleric1):
    with pytest.raises(CreationError, match="prepare"):
        level_up(srd, cleric1)


def test_wizard_spellbook_grows(srd, wizard1):
    w2 = level_up(srd, wizard1, spellbook_add=["Thunderwave", "Feather Fall"], expertise=["Investigation"],
                  prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])
    assert len(w2.spellbook) == 8 and w2.expertise == frozenset({"investigation"})
    six = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Shatter", "Scorching Ray"]
    with pytest.raises(CreationError, match="spellbook"):                     # only one new spell
        level_up(srd, w2, subclass="Evoker", spellbook_add=["Shatter"], savant=["Scorching Ray", "Acid Arrow"],
                 prepared=six)
    with pytest.raises(CreationError, match="Evocation"):                     # Misty Step is Conjuration
        level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Shatter"],
                 savant=["Misty Step", "Acid Arrow"], prepared=six)
    w3 = level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Shatter"],
                  savant=["Scorching Ray", "Acid Arrow"], prepared=six)
    assert {"scorching-ray", "acid-arrow", "misty-step", "shatter"} <= set(w3.spellbook) and len(w3.spellbook) == 12


def test_wizard_spellbook_additions_checked(srd, wizard1):
    five = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"]
    with pytest.raises(CreationError, match="Wizard spell"):
        level_up(srd, wizard1, spellbook_add=["Thunderwave", "Cure Wounds"], expertise=["Investigation"],
                 prepared=five)
    with pytest.raises(CreationError, match="level 2"):
        level_up(srd, wizard1, spellbook_add=["Thunderwave", "Shatter"], expertise=["Investigation"], prepared=five)
    with pytest.raises(CreationError, match="already"):
        level_up(srd, wizard1, spellbook_add=["Thunderwave", "Shield"], expertise=["Investigation"], prepared=five)


def test_scholar_needs_listed_proficient_skill(srd, wizard1):
    with pytest.raises(CreationError, match="Scholar"):
        level_up(srd, wizard1, spellbook_add=["Thunderwave", "Feather Fall"], expertise=["Perception"],
                 prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])


def test_bard_expertise_jack_and_lore(srd, mei1):
    b2 = level_up(srd, mei1, expertise=["Performance", "Persuasion"],
                  prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave"])
    r = ability_check(srd, b2, "str", skill="Athletics", dc=10, rng=FixedRng([5]))
    assert ("Jack of All Trades", 1) in r.parts
    assert ("Jack of All Trades", 1) not in ability_check(srd, b2, "cha", skill="Deception", dc=10,
                                                         rng=FixedRng([5])).parts
    assert ("Jack of All Trades", 1) not in ability_check(srd, mei1, "str", skill="Athletics", dc=10,
                                                         rng=FixedRng([5])).parts
    b3 = level_up(srd, b2, subclass="College of Lore", bonus_skills=["Arcana", "History", "Nature"], prepared=BARD_6)
    assert {"arcana", "history", "nature"} <= b3.skill_proficiencies
    with pytest.raises(CreationError, match="already"):                       # Mei already has Deception
        level_up(srd, b2, subclass="College of Lore", bonus_skills=["Deception", "History", "Nature"],
                 prepared=BARD_6)
    with pytest.raises(CreationError, match="3 skills"):
        level_up(srd, b2, subclass="College of Lore", bonus_skills=["History"], prepared=BARD_6)


def test_bard_swaps_only_one_on_level_up(srd, mei1):
    with pytest.raises(CreationError, match="one spell"):
        level_up(srd, mei1, expertise=["Performance", "Persuasion"],
                 prepared=["Healing Word", "Thunderwave", "Bane", "Command", "Faerie Fire"])
