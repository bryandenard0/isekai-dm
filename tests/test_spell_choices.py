import pytest

from isekai_dm.rules.character import build_character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.spellcasting import SpellError, change_prepared, choose_spells, class_spells, max_spell_level
from isekai_dm.srd import SrdLookupError

WIZ_BOOK = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]
WIZ_CANTRIPS = ["Fire Bolt", "Light", "Mage Hand"]


@pytest.fixture
def cleric_with_spells(srd, sora):
    return choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


@pytest.fixture
def warlock_with_spells(srd):
    ch = build_character(
        srd, name="Yami", class_name="Warlock", species_name="Human", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 15},
        background_increase={"con": 2, "int": 1}, class_skills=["Deception", "Intimidation"],
    )
    return choose_spells(srd, ch, cantrips=["Eldritch Blast", "Minor Illusion"], prepared=["Hex", "Hellish Rebuke"])


def test_srd_spell_lookup(srd):
    assert srd.spell("fire bolt")["index"] == "fire-bolt"
    assert srd.spell("  Cure  Wounds ")["index"] == "cure-wounds"
    with pytest.raises(SrdLookupError, match="fire-bolt"):
        srd.spell("firebolt")
    assert len(srd.spells()) == 339


def test_class_spells_and_max_level(srd, rin):
    names = {s["index"] for s in class_spells(srd, "wizard", 1)}
    assert {"fire-bolt", "magic-missile"} <= names and "cure-wounds" not in names and "fireball" not in names
    assert max_spell_level(srd, rin) == 1


def test_wizard_choices(srd, rin):
    w = choose_spells(srd, rin, cantrips=WIZ_CANTRIPS,
                      prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)
    assert w.cantrips == ("fire-bolt", "light", "mage-hand") and len(w.spellbook) == 6
    assert w.prepared_spells == ("magic-missile", "burning-hands", "shield", "sleep")


def test_wrong_class_spell(srd, rin):
    with pytest.raises(CreationError, match="Cure Wounds isn't a Wizard spell"):
        choose_spells(srd, rin, cantrips=WIZ_CANTRIPS,
                      prepared=["Cure Wounds", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)


def test_spell_level_too_high(srd, rin):
    with pytest.raises(CreationError, match="level 3"):
        choose_spells(srd, rin, cantrips=WIZ_CANTRIPS,
                      prepared=["Fireball", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)


def test_wizard_prepares_only_from_spellbook(srd, rin):
    with pytest.raises(CreationError, match="spellbook"):
        choose_spells(srd, rin, cantrips=WIZ_CANTRIPS,
                      prepared=["Thunderwave", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)


def test_wizard_needs_six_spellbook_spells(srd, rin):
    with pytest.raises(CreationError, match="6"):
        choose_spells(srd, rin, cantrips=WIZ_CANTRIPS,
                      prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK[:5])


def test_cantrip_slot_mixups(srd, rin):
    with pytest.raises(CreationError, match="cantrip"):
        choose_spells(srd, rin, cantrips=["Magic Missile", "Light", "Mage Hand"],
                      prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)


def test_duplicate_spells_rejected(srd, sora):
    with pytest.raises(CreationError, match="twice"):
        choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                      prepared=["Bless", "bless", "Guiding Bolt", "Healing Word"])


def test_counts_enforced(srd, sora):
    with pytest.raises(CreationError, match="3 cantrips"):
        choose_spells(srd, sora, cantrips=["Sacred Flame"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


def test_non_wizard_has_no_spellbook(srd, sora):
    with pytest.raises(CreationError, match="spellbook"):
        choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"], spellbook=["Bless"])


def test_non_caster_cannot_choose(srd, kaito):
    with pytest.raises(CreationError, match="can't cast spells"):
        choose_spells(srd, kaito, cantrips=[], prepared=[])


def test_unknown_spell_name_is_creation_error(srd, sora):
    with pytest.raises(CreationError, match="Did you mean"):
        choose_spells(srd, sora, cantrips=["Sacred Flam", "Guidance", "Spare the Dying"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


def test_cleric_swaps_any_after_long_rest(srd, cleric_with_spells):
    c = change_prepared(srd, cleric_with_spells, ["Shield of Faith", "Command", "Guiding Bolt", "Healing Word"],
                        occasion="long_rest")
    assert "shield-of-faith" in c.prepared_spells


def test_warlock_swaps_one_only_on_level_up(srd, warlock_with_spells):
    with pytest.raises(SpellError, match="level"):
        change_prepared(srd, warlock_with_spells, ["Hex", "Bane"], occasion="long_rest")
    with pytest.raises(SpellError, match="one spell"):
        change_prepared(srd, warlock_with_spells, ["Bane", "Charm Person"], occasion="level_up")
    assert "bane" in change_prepared(srd, warlock_with_spells, ["Hex", "Bane"], occasion="level_up").prepared_spells


def test_unknown_occasion(srd, cleric_with_spells):
    with pytest.raises(SpellError, match="occasion"):
        change_prepared(srd, cleric_with_spells, ["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"],
                        occasion="lunch")
