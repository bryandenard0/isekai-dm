"""Plan 13, Task 1: the magic items this game has, what they're worth and who can use them."""
from dataclasses import replace

import pytest

from isekai_dm.rules.items import (
    CATALOGUE,
    SCROLL_SPELLS,
    Item,
    ItemError,
    coins,
    item_name,
    rarity,
    sale_price,
    scroll_spells,
    usable_by,
    value,
)

LASTING = {
    "Uncommon": {"weapon-1", "shield-1", "adamantine-armor", "cloak-of-protection", "stone-of-good-luck",
                 "bracers-of-archery", "brooch-of-shielding", "periapt-of-wound-closure", "pearl-of-power",
                 "wand-of-the-war-mage-1", "wand-of-magic-missiles", "cloak-of-elvenkind", "boots-of-elvenkind",
                 "eyes-of-the-eagle"},
    "Rare": {"weapon-2", "shield-2", "armor-1", "vicious-weapon", "ring-of-protection", "ring-of-resistance",
             "bracers-of-defense", "wand-of-the-war-mage-2"}}
CONSUMABLES = {"potion-of-healing": "Common", "potion-of-healing-greater": "Uncommon",
               "potion-of-healing-superior": "Rare", "potion-of-resistance": "Uncommon", "potion-of-heroism": "Rare",
               "potion-of-invisibility": "Rare", "spell-scroll": None}
GP = 100


def thing(key, **kw):
    return Item("i1", key, **kw)


def test_the_catalogue():
    lasting = {r: {k for k, m in CATALOGUE.items() if m.rarity == r and not m.consumable} for r in LASTING}
    assert lasting == LASTING
    assert {k: m.rarity for k, m in CATALOGUE.items() if m.consumable} == CONSUMABLES
    assert len([m for m in CATALOGUE.values() if m.key != "diamond"]) == 29


@pytest.mark.parametrize("key", sorted(LASTING["Uncommon"] | LASTING["Rare"]))
def test_catalogue_matches_the_srd(srd, key):
    ours, theirs = CATALOGUE[key], srd.magic_item(CATALOGUE[key].srd)
    assert ours.rarity in theirs["rarity"]["name"]
    assert ours.attune == theirs["attunement"]
    assert theirs["name"].startswith(ours.name.split(" (")[0])


def test_every_line_is_short_and_plain():
    for m in CATALOGUE.values():
        assert 0 < len(m.line) < 100 and m.line.endswith("."), m.key


def test_scrambled_records_are_corrected(srd):
    healing = srd.magic_item("potions-of-healing")["desc"]
    assert "8d4 + 8" in healing and "10d4 + 20" in healing
    heroism = srd.magic_item("potion-of-heroism")["desc"]
    assert "10 Temporary Hit Points" in heroism and "Gaseous" not in heroism


def test_names(srd):
    assert item_name(srd, thing("weapon-1", base="longsword")) == "Longsword +1"
    assert item_name(srd, thing("weapon-2", base="katana")) == "Katana +2"
    assert item_name(srd, thing("vicious-weapon", base="mace")) == "Vicious Mace"
    assert item_name(srd, thing("armor-1", base="plate-armor")) == "Plate Armor +1"
    assert item_name(srd, thing("adamantine-armor", base="chain-mail")) == "Adamantine Chain Mail"
    assert item_name(srd, thing("spell-scroll", spell="bless")) == "Spell Scroll of Bless"
    assert item_name(srd, thing("potion-of-resistance", damage="fire")) == "Potion of Fire Resistance"
    assert item_name(srd, thing("ring-of-resistance", damage="cold")) == "Ring of Cold Resistance"
    assert item_name(srd, thing("chain-mail")) == "Chain Mail"
    assert item_name(srd, thing("katana")) == "Katana"


@pytest.mark.parametrize(("item", "gp"), [
    (thing("weapon-1", base="longsword"), 415), (thing("weapon-1", base="katana"), 415),
    (thing("armor-1", base="plate-armor"), 5500), (thing("shield-1"), 410),
    (thing("potion-of-healing"), 50), (thing("potion-of-healing-greater"), 200),
    (thing("potion-of-healing-superior"), 2000), (thing("ring-of-protection"), 4000),
    (thing("spell-scroll", spell="fire-bolt"), 30), (thing("spell-scroll", spell="bless"), 50),
    (thing("spell-scroll", spell="shatter"), 200), (thing("spell-scroll", spell="fireball"), 300),
    (thing("diamond"), 300), (thing("plate-armor"), 1500), (thing("iai-blade"), 0),
])
def test_values(srd, item, gp):
    assert value(srd, item) == gp * GP


def test_scroll_rarity():
    assert [rarity(thing("spell-scroll", spell=s)) for s in ("fire-bolt", "bless", "shatter", "fireball")] == [
        "Common", "Common", "Uncommon", "Uncommon"]


def test_selling(srd):
    assert sale_price(srd, thing("longsword")) == 750
    assert sale_price(srd, thing("diamond")) == 300 * GP
    assert sale_price(srd, thing("cloak-of-protection")) == 200 * GP
    with pytest.raises(ItemError, match="prize"):
        sale_price(srd, thing("cloak-of-protection", prize=True))
    with pytest.raises(ItemError, match="worth nothing"):
        sale_price(srd, thing("iai-blade"))


def test_coins():
    assert [coins(n) for n in (0, 1250, 7, 100, 1011)] == ["0 gp", "12 gp 5 sp", "7 cp", "1 gp", "10 gp 1 sp 1 cp"]
    assert coins(123456700) == "1,234,567 gp"


def test_who_can_use_it(srd, kaito, mira, rin, sora):
    assert usable_by(srd, mira, thing("weapon-1", base="greatsword"))
    assert not usable_by(srd, rin, thing("weapon-1", base="greatsword"))
    assert usable_by(srd, mira, thing("armor-1", base="plate-armor"))
    assert not usable_by(srd, sora, thing("plate-armor"))
    assert usable_by(srd, replace(sora, order="protector"), thing("plate-armor"))
    assert usable_by(srd, sora, thing("shield-1")) and not usable_by(srd, kaito, thing("shield-1"))
    for key in ("pearl-of-power", "wand-of-the-war-mage-1"):
        assert usable_by(srd, rin, thing(key)) and not usable_by(srd, mira, thing(key))
    assert usable_by(srd, rin, thing("spell-scroll", spell="fireball"))
    assert not usable_by(srd, sora, thing("spell-scroll", spell="fireball"))
    assert not usable_by(srd, mira, thing("spell-scroll", spell="bless"))
    assert usable_by(srd, mira, thing("potion-of-healing")) and usable_by(srd, mira, thing("cloak-of-protection"))
    # Bracers of Defense do nothing for someone in armor, but they could take it off; a Barbarian or Monk needs none
    assert usable_by(srd, rin, thing("bracers-of-defense"))


def test_scrolls_only_hold_spells_the_engine_casts(srd):
    from isekai_dm.srd.spell_profiles import spell_profile
    found = scroll_spells(srd)
    assert set(found) == set(SCROLL_SPELLS) and len(found) == len(set(found))
    for index in found:
        p = spell_profile(srd, index)
        assert p.level <= 3 and p.casting in ("action", "bonus_action"), index
    assert "revivify" in found
    for lists in (("wizard",), ("cleric",), ("druid",), ("bard",)):
        assert any(c["index"] in lists for s in found for c in srd.spell(s)["classes"])


def test_an_item_saves_and_loads():
    item = thing("wand-of-magic-missiles", spent=3, worn=True, attuned=False, prize=True)
    assert Item.from_dict(item.to_dict()) == item
    assert Item.from_dict({"id": "i2", "key": "longsword"}) == Item("i2", "longsword")
