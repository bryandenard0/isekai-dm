from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError, slots_left


def sorc(ren3, *options, prepared=()):
    return replace(ren3, metamagic=tuple(options),
                   prepared_spells=ren3.prepared_spells + ("burning-hands", *prepared))


def points(srd, enc):
    return uses_left(srd, enc.combatants["Ren"].character)["sorcery-points"]


def test_quickened_uses_bonus_action(srd, ren3):
    enc, _, _ = fight(srd, ren3, [15, 6])
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"quickened": True})
    assert enc.turns["Ren"].action and not enc.turns["Ren"].bonus_action and points(srd, enc) == 1
    assert "🔮 Quickened Spell (-2 Sorcery Points, 1 left)." in r.notes


def test_quickened_refused_after_a_levelled_spell(srd, ren3):
    enc, _, _ = fight(srd, ren3, [2, 2, 2])
    enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    with pytest.raises(SpellError, match="Quickened"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-2"], metamagic={"quickened": True})
    assert enc.turns["Ren"].bonus_action and points(srd, enc) == 3


def test_transmuted_fire_bolt_cold(srd, ren3):
    enc, _, _ = fight(srd, ren3, [15, 6])
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"transmuted": "cold"}).outcomes[0]
    assert o.damage.damage_type == "cold" and points(srd, enc) == 2


def test_careful_allies_take_nothing(srd, ren3, mei1):
    enc, _, _gobs = fight(srd, sorc(ren3, "careful"), [3, 4, 5, 5], allies=[mei1])
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1", "Mei"], metamagic={"careful": ["Mei"]})
    gob, mei = r.outcomes
    assert gob.damage.taken == 12 and mei.save.success and (mei.damage is None or mei.damage.taken == 0)
    assert enc.combatants["Mei"].hp == enc.combatants["Mei"].max_hp


def test_heightened_disadvantage(srd, ren3):
    enc, _, _ = fight(srd, sorc(ren3, "heightened"), [3, 4, 5, 18, 4])
    o = enc.cast(srd, "Burning Hands", targets=["goblin-1"], metamagic={"heightened": "goblin-1"}).outcomes[0]
    assert o.save.roll.rolls == (18, 4) and not o.save.success and o.damage.taken == 12 and points(srd, enc) == 1


def test_empowered_rerolls_low_dice(srd, ren3):
    enc, _, _ = fight(srd, sorc(ren3, "empowered"), [1, 6, 2, 5, 4, 10])
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1"], metamagic={"empowered": True})
    assert r.outcomes[0].damage.taken == 15 and "Empowered Spell: rerolled 2 dice." in r.notes


def test_seeking_rerolls_a_miss(srd, ren3):
    enc, _, _ = fight(srd, sorc(ren3, "seeking"), [3, 18, 6])
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"seeking": True}).outcomes[0]
    assert o.hit and o.attack_roll.natural == 18 and o.damage.taken == 6


def test_empowered_and_seeking_combine(srd, ren3):
    enc, _, _ = fight(srd, sorc(ren3, "empowered", "seeking"), [3, 18, 1, 9])
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"seeking": True, "empowered": True})
    assert r.outcomes[0].damage.taken == 9 and points(srd, enc) == 1


def test_extended_concentration_advantage(srd, ren3):
    enc, ren, _ = fight(srd, sorc(ren3, "extended", prepared=("hold-person",)), [5, 3, 15])
    enc.cast(srd, "Hold Person", targets=["goblin-1"], metamagic={"extended": True})
    notes = enc.after_damage("Ren", apply_damage(ren, 4, "slashing"))
    assert "Ren" in enc.concentration and any("18 vs DC 10" in n for n in notes)   # 15 + Con save 3


def test_twinned_extra_target(srd, ren3):
    held = sorc(ren3, "twinned", prepared=("hold-person",))
    enc, _, _ = fight(srd, held, [])
    with pytest.raises(SpellError, match="one target"):
        enc.cast(srd, "Hold Person", targets=["goblin-1", "goblin-2"])
    enc, _, _ = fight(srd, held, [5, 5])
    r = enc.cast(srd, "Hold Person", targets=["goblin-1", "goblin-2"], metamagic={"twinned": True})
    assert len(r.outcomes) == 2 and r.slot_level == 2


@pytest.mark.parametrize("options, mm, spell, targets, match", [
    (("quickened", "transmuted"), {"careful": ["goblin-1"]}, "Burning Hands", ["goblin-1"], "doesn't know"),
    (("quickened", "transmuted"), {"quickened": True, "transmuted": "cold"}, "Fire Bolt", ["goblin-1"], "Only one"),
    (("transmuted",), {"transmuted": "cold"}, "Magic Missile", ["goblin-1"], "acid, cold"),
    (("transmuted",), {"transmuted": "force"}, "Fire Bolt", ["goblin-1"], "acid, cold"),
    (("heightened",), {"heightened": "goblin-1"}, "Fire Bolt", ["goblin-1"], "saving throw"),
    (("heightened",), {"heightened": "goblin-2"}, "Burning Hands", ["goblin-1"], "isn't a target"),
    (("careful",), {"careful": ["goblin-1", "goblin-2", "Ren", "x"]}, "Burning Hands", ["goblin-1"], "up to 3"),
    (("seeking",), {"seeking": True}, "Burning Hands", ["goblin-1"], "attack roll"),
    (("extended",), {"extended": True}, "Fire Bolt", ["goblin-1"], "Concentration"),
    (("twinned",), {"twinned": True}, "Fire Bolt", ["goblin-1"], "more creature"),
    (("quickened",), {"quickened": True, "nope": True}, "Fire Bolt", ["goblin-1"], "Metamagic"),
])
def test_metamagic_refusals_spend_nothing(srd, ren3, options, mm, spell, targets, match):
    enc, ren, _ = fight(srd, sorc(ren3, *options), [])
    before = slots_left(srd, ren.character)
    with pytest.raises(SpellError, match=match):
        enc.cast(srd, spell, targets=targets, metamagic=mm)
    assert enc.turns["Ren"].action and enc.turns["Ren"].bonus_action and points(srd, enc) == 3
    assert slots_left(srd, ren.character) == before


def test_too_few_points(srd, ren3):
    enc, _ren, _ = fight(srd, replace(ren3, resources_spent={"sorcery-points": 2}), [])
    with pytest.raises(SpellError, match="Sorcery Points"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"quickened": True})
    assert enc.turns["Ren"].action


def test_metamagic_needs_a_sorcerer(srd, hana3):
    enc, _, _ = fight(srd, hana3, [])
    with pytest.raises(SpellError, match="Metamagic"):
        enc.cast(srd, "Produce Flame", targets=["goblin-1"], metamagic={"quickened": True})
