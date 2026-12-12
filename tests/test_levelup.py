import pytest

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import choose_class_options, feature_indexes
from isekai_dm.rules.levelup import level_up, level_up_summary
from isekai_dm.rules.spellcasting import always_prepared, choose_spells


@pytest.fixture
def fighter1(srd, mira):
    return choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana", "greatsword", "longbow"])


@pytest.fixture
def rogue1(srd, kaito):
    return choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "shortbow"])


@pytest.fixture
def barbarian1(srd, goro):
    return choose_class_options(srd, goro, weapon_masteries=["Nodachi", "Handaxe"])


@pytest.fixture
def ranger1(srd, fen):
    r = choose_class_options(srd, fen, weapon_masteries=["Yumi", "shortsword"])
    return choose_spells(srd, r, cantrips=[], prepared=["Cure Wounds", "Ensnaring Strike"])


@pytest.fixture
def paladin1(srd, aria):
    p = choose_class_options(srd, aria, weapon_masteries=["Katana", "javelin"])
    return choose_spells(srd, p, cantrips=[], prepared=["Bless", "Cure Wounds"])


def test_fighter_hp_by_level(srd, fighter1):
    m2 = level_up(srd, fighter1)
    m3 = level_up(srd, m2, subclass="Champion")
    assert (fighter1.max_hp, m2.max_hp, m3.max_hp, m3.current_hp) == (12, 20, 28, 28) and m3.subclass == "champion"
    assert "champion-improved-critical" in feature_indexes(srd, m3)


def test_hurt_character_keeps_damage(srd, fighter1):
    from dataclasses import replace
    assert level_up(srd, replace(fighter1, current_hp=5)).current_hp == 13


def test_rogue_hp_by_level(srd, rogue1):
    assert level_up(srd, level_up(srd, rogue1), subclass="thief").max_hp == 24


def test_subclass_required_at_3(srd, fighter1):
    m2 = level_up(srd, fighter1)
    with pytest.raises(CreationError, match="subclass"):
        level_up(srd, m2)


def test_wrong_subclass(srd, fighter1):
    with pytest.raises(CreationError, match="Champion"):
        level_up(srd, level_up(srd, fighter1), subclass="Thief")


def test_subclass_too_early(srd, fighter1):
    with pytest.raises(CreationError, match="subclass"):
        level_up(srd, fighter1, subclass="Champion")


def test_choice_not_granted(srd, fighter1):
    with pytest.raises(CreationError, match="fighting style"):
        level_up(srd, fighter1, fighting_style="archery")


def test_barbarian_primal_knowledge(srd, barbarian1):
    b3 = level_up(srd, level_up(srd, barbarian1), subclass="Path of the Berserker", skill="Nature")
    assert "nature" in b3.skill_proficiencies


def test_primal_knowledge_must_be_new_and_on_list(srd, barbarian1):
    b2 = level_up(srd, barbarian1)
    with pytest.raises(CreationError, match="already"):
        level_up(srd, b2, subclass="Path of the Berserker", skill="Perception")
    with pytest.raises(CreationError, match="Barbarian"):
        level_up(srd, b2, subclass="Path of the Berserker", skill="Arcana")
    with pytest.raises(CreationError, match="skill"):
        level_up(srd, b2, subclass="Path of the Berserker")


def test_ranger_level_2_and_3(srd, ranger1):
    r2 = level_up(srd, ranger1, fighting_style="Archery", expertise=["Stealth"],
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry"])
    r3 = level_up(srd, r2, subclass="Hunter", hunters_prey="colossus-slayer",
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"])
    assert r3.expertise == frozenset({"stealth"}) and r3.hunters_prey == "colossus-slayer"
    assert r3.fighting_style == "archery" and "hunters-mark" in always_prepared(srd, r3)


def test_hunters_prey_required_and_checked(srd, ranger1):
    r2 = level_up(srd, ranger1, fighting_style="Archery", expertise=["Stealth"],
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry"])
    with pytest.raises(CreationError, match="Hunter's Prey"):
        level_up(srd, r2, subclass="Hunter", prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"])
    with pytest.raises(CreationError, match="Hunter's Prey"):
        level_up(srd, r2, subclass="Hunter", hunters_prey="giant-killer",
                 prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"])


def test_paladin_needs_prepared_list(srd, paladin1):
    with pytest.raises(CreationError, match="prepare"):
        level_up(srd, paladin1, fighting_style="Defense")


def test_devotion_spells(srd, paladin1):
    p2 = level_up(srd, paladin1, fighting_style="Defense", prepared=["Bless", "Cure Wounds", "Heroism"])
    assert always_prepared(srd, paladin1) == () and always_prepared(srd, p2) == ("divine-smite",)
    p3 = level_up(srd, p2, subclass="Oath of Devotion", prepared=["Bless", "Cure Wounds", "Heroism", "Command"])
    assert set(always_prepared(srd, p3)) == {"divine-smite", "protection-from-evil-and-good", "shield-of-faith"}


def test_no_level_4_yet(srd, fighter1):
    f3 = level_up(srd, level_up(srd, fighter1), subclass="Champion")
    with pytest.raises(CreationError, match="later update"):
        level_up(srd, f3)


def test_monk_levels_without_choices(srd, lin):
    l3 = level_up(srd, level_up(srd, lin), subclass="Warrior of the Open Hand")
    assert (l3.max_hp, l3.subclass) == (24, "warrior-of-the-open-hand")    # 8+2, then 5+2 twice


def test_summary(srd, fighter1):
    m2 = level_up(srd, fighter1)
    m3 = level_up(srd, m2, subclass="Champion")
    lines = level_up_summary(srd, m2, m3)
    assert lines[0] == "Level 3 Fighter: +8 HP (28)."
    assert "New: Champion — Improved Critical, Remarkable Athlete." in lines


def test_cast_always_prepared(srd, ranger1):
    ranger = from_character(srd, ranger1)
    gob = from_monster(srd, "Goblin Warrior", combatant_id="goblin-1")
    enc = Encounter([ranger, gob], FixedRng([20, 1]))
    r = enc.cast(srd, "Hunter's Mark", targets=["goblin-1"])
    assert r.slot_level == 1
