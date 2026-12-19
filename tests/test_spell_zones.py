"""Fog Cloud, Darkness and Light cast mid-fight on the battle board (Plan 3c, Tasks 5-6)."""
from dataclasses import replace

import pytest
from helpers import board_fight, next_turn_of

import isekai_dm.combat.encounter as encounter_module
from isekai_dm.combat.sight import can_see, light_at, torch
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.spellcasting import SpellError, slots_left

PREPARED = ("magic-missile", "burning-hands", "sleep", "fog-cloud", "darkness")
ONE_GOBLIN = [("goblin-warrior", "goblin-1")]


@pytest.fixture
def rin_zones(wizard3):
    return replace(wizard3, prepared_spells=PREPARED)


def lay(rin="A4", gob="L4", terrain=None):
    return {"size": [12, 8], "party_start": [rin], "terrain": terrain or {}, "positions": {"goblin-1": gob}}


def zone_fight(srd, hero_sheet, after=(), **kw):
    enc, hero, _ = board_fight(srd, hero_sheet, list(after), lay(**kw), monsters=ONE_GOBLIN)
    return enc, hero


def test_fog_cloud_blocks_sight(srd, rin_zones):
    enc, rin = zone_fight(srd, rin_zones)
    assert can_see(enc, srd, "goblin-1", "Rin")
    r = enc.cast(srd, "fog-cloud", at="F4")
    assert "🌫️ Rin's Fog Cloud fills a 20-foot-radius Sphere around F4." in r.notes
    assert "💡 " + TIPS["fog"] in r.notes
    assert not can_see(enc, srd, "goblin-1", "Rin") and not can_see(enc, srd, "Rin", "goblin-1")
    assert r.concentration_started and slots_left(srd, rin.character)[1] == 3


def test_fog_ends_with_concentration(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones)
    enc.cast(srd, "fog-cloud", at="F4")
    notes = enc.end_concentration("Rin", "Rin is knocked out.")
    assert "The fog clears." in notes
    assert enc.zones == [] and can_see(enc, srd, "goblin-1", "Rin")


def test_new_concentration_replaces_zone(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[1] * 20, gob="K4")
    enc.cast(srd, "fog-cloud", at="F4")
    next_turn_of(enc, "Rin")
    r = enc.cast(srd, "sleep", at="K4")
    assert "The fog clears." in r.notes and enc.zones == []


def test_darkness_beats_darkvision_and_torches(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones)
    enc.board.ambient = "dim"
    enc.lights = [torch(square=enc.board.square("F4"))]
    assert can_see(enc, srd, "goblin-1", "Rin")
    assert light_at(enc, enc.board.square("F4")) == "bright"
    r = enc.cast(srd, "darkness", at="F4")
    assert "🌑 Rin's Darkness fills a 15-foot-radius Sphere around F4. Darkvision can't see through it." in r.notes
    assert "💡 " + TIPS["magical-darkness"] in r.notes
    assert light_at(enc, enc.board.square("F4")) == "darkness"  # the torch can't light it
    assert light_at(enc, enc.board.square("B4")) == "bright"  # outside the Sphere, the torch still does
    assert not can_see(enc, srd, "goblin-1", "Rin")  # the goblin's darkvision can't see through it
    assert "The darkness lifts." in enc.end_concentration("Rin")


def test_zone_lift_can_spot(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[20], rin="E4")
    enc.cast(srd, "fog-cloud", at="E4")
    enc.turns["Rin"].action = True
    assert enc.hide(srd).success
    notes = enc.end_concentration("Rin")
    assert "👁️ Goblin Warrior spots Rin." in notes
    assert "Rin" not in enc.hide_totals


def test_hide_in_fresh_fog(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, rin="E4")
    assert not enc.can_hide(srd, "Rin")[0]
    enc.cast(srd, "fog-cloud", at="E4")
    assert enc.can_hide(srd, "Rin") == (True, "Rin can hide here.")


def test_zone_casting_refusals(srd, rin_zones, monkeypatch):
    enc, rin = zone_fight(srd, rin_zones, terrain={"wall": ["C3", "C4", "C5"]}, rin="A4")
    with pytest.raises(SpellError, match=r"^Fog Cloud fills a 20-foot-radius Sphere: place it with at= "
                                         r"\(a square within 120 ft\)\.$"):
        enc.cast(srd, "fog-cloud")
    with pytest.raises(SpellError, match="^There's no clear line from Rin to E4.$"):
        enc.cast(srd, "fog-cloud", at="E4")
    real = encounter_module.spell_profile
    monkeypatch.setattr(encounter_module, "spell_profile",
                        lambda s, name: replace(real(s, name), range_ft=10) if "darkness" in name else real(s, name))
    with pytest.raises(SpellError, match=r"^A8 is 20 ft away, out of Darkness's range \(10 ft\)\.$"):
        enc.cast(srd, "darkness", at="A8")
    assert slots_left(srd, rin.character) == {1: 4, 2: 2} and enc.turns["Rin"].action and enc.zones == []


# --- Task 6: the Light cantrip ----------------------------------------------------------------------

def test_light_on_carried_object_moves(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones)
    enc.board.ambient = "darkness"
    r = enc.cast(srd, "light")
    assert "✨ Rin's Light: Rin's gear sheds Bright Light for 20 ft and Dim Light for 20 ft more." in r.notes
    sq = enc.board.square
    assert light_at(enc, sq("E4")) == "bright" and light_at(enc, sq("I4")) == "dim" and light_at(enc, sq("J4")) == "darkness"
    enc.board.positions["Rin"] = sq("E4")
    assert light_at(enc, sq("I4")) == "bright"


def test_light_at_square(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones)
    enc.board.ambient = "darkness"
    with pytest.raises(SpellError, match=r"^C4 is 10 ft away, out of Light's range \(5 ft\)\.$"):
        enc.cast(srd, "light", at="C4")
    assert enc.turns["Rin"].action
    r = enc.cast(srd, "light", at="B4")
    assert "✨ Rin's Light: the object at B4 sheds Bright Light for 20 ft and Dim Light for 20 ft more." in r.notes
    enc.board.positions["Rin"] = enc.board.square("H4")
    assert light_at(enc, enc.board.square("B4")) == "bright"


def test_recast_moves_light(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[1] * 20)
    enc.cast(srd, "light", at="B4")
    next_turn_of(enc, "Rin")
    enc.cast(srd, "light")
    lit = [x for x in enc.lights if x.magical]
    assert len(lit) == 1 and lit[0].carrier == "Rin"


def test_magical_light_brightens_magical_darkness(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[1] * 20)
    enc.cast(srd, "darkness", at="F4")
    next_turn_of(enc, "Rin")
    enc.board.positions["Rin"] = enc.board.square("E4")
    enc.lights.append(torch(carrier="goblin-1"))
    enc.board.positions["goblin-1"] = enc.board.square("G4")
    assert light_at(enc, enc.board.square("F4")) == "darkness"  # the goblin's torch can't light it
    enc.cast(srd, "light")
    assert light_at(enc, enc.board.square("F4")) == "bright"  # Rin's Light can


def test_darkness_dispels_light(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[1] * 20)
    enc.cast(srd, "light", at="B4")
    next_turn_of(enc, "Rin")
    r = enc.cast(srd, "darkness", at="H4")
    assert "Rin's Darkness snuffs out Rin's Light." in r.notes
    assert not any(x.magical for x in enc.lights)


def test_far_darkness_leaves_light(srd, rin_zones):
    enc, _rin = zone_fight(srd, rin_zones, after=[1] * 20, terrain={"wall": [f"C{r}" for r in range(1, 9)]})
    enc.cast(srd, "light", at="A3")
    next_turn_of(enc, "Rin")
    enc.board.positions["Rin"] = enc.board.square("D4")
    enc.cast(srd, "darkness", at="H4")  # behind the wall from the Light: they never overlap
    assert any(x.magical for x in enc.lights)
