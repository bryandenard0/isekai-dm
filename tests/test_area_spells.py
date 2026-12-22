"""Area spells on the battle board: they pick their own targets (Plan 3c, Tasks 3-4)."""
import re
from dataclasses import replace

import pytest
from helpers import board_fight, fight

import isekai_dm.combat.encounter as encounter_module
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.spellcasting import SpellError, slots_left

GOBS = [("goblin-warrior", "goblin-1"), ("goblin-warrior", "goblin-2"), ("goblin-warrior", "goblin-3")]
PREPARED = ("magic-missile", "burning-hands", "sleep", "thunderwave", "shatter", "acid-splash")


@pytest.fixture
def rin_areas(wizard3):
    return replace(wizard3, prepared_spells=PREPARED)


def lay(g1="D4", g2="E5", g3="H4", terrain=None, party=("B4",)):
    return {"size": [12, 8], "party_start": list(party), "terrain": terrain or {},
            "positions": {"goblin-1": g1, "goblin-2": g2, "goblin-3": g3}}


def slots(srd, c):
    return slots_left(srd, c.character)


def test_burning_hands_catches_the_cone(srd, rin_areas):
    enc, rin, gobs = board_fight(srd, rin_areas, [3, 3, 3, 2, 2], lay(), monsters=GOBS)
    r = enc.cast(srd, "burning-hands", aim="E")
    assert [o.target_id for o in r.outcomes] == ["goblin-1", "goblin-2"]
    assert "🔥 Burning Hands: a 15-foot Cone east from Rin catches Goblin Warrior and Goblin Warrior." in r.notes
    assert "💡 " + TIPS["area"] in r.notes
    assert gobs[2].hp == gobs[2].max_hp
    assert slots(srd, rin)[1] == 3


def test_area_hits_allies_too(srd, rin_areas, sora):
    enc, _, _ = board_fight(srd, rin_areas, [3, 3, 3, 2, 2, 2], lay(party=("B4", "C4")),
                                 allies=(sora,), monsters=GOBS)
    r = enc.cast(srd, "burning-hands", aim="E")
    assert "Sora" in [o.target_id for o in r.outcomes]
    assert enc.combatants["Sora"].hp < enc.combatants["Sora"].max_hp


def test_wall_shields_from_area(srd, rin_areas):
    terrain = {"wall": ["D3", "D4", "D5"]}
    enc, _rin, gobs = board_fight(srd, rin_areas, [3, 3, 3, 2], lay(g1="C4", g2="E4", terrain=terrain),
                                 monsters=GOBS)
    r = enc.cast(srd, "burning-hands", aim="E")
    assert [o.target_id for o in r.outcomes] == ["goblin-1"]
    assert any(re.fullmatch(r"Goblin Warrior is shielded from the Cone by the wall at D[345]\.", n) for n in r.notes)
    assert gobs[1].hp == gobs[1].max_hp


def test_sphere_at_point_range(srd, rin_areas, monkeypatch):
    real = encounter_module.spell_profile
    monkeypatch.setattr(encounter_module, "spell_profile",
                        lambda s, name: replace(real(s, name), range_ft=20) if "shatter" in name else real(s, name))
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(), monsters=GOBS)
    with pytest.raises(SpellError, match=r"^H4 is 30 ft away, out of Shatter's range \(20 ft\)\.$"):
        enc.cast(srd, "shatter", at="H4")
    assert slots(srd, rin)[2] == 2 and enc.turns["Rin"].action


def test_sphere_needs_a_clear_line(srd, rin_areas):
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(g1="C4", terrain={"wall": ["D3", "D4", "D5"]}),
                                 monsters=GOBS)
    with pytest.raises(SpellError, match="^There's no clear line from Rin to E4.$"):
        enc.cast(srd, "shatter", at="E4")
    assert slots(srd, rin)[2] == 2 and enc.turns["Rin"].action


def test_area_needs_aim_or_at(srd, rin_areas):
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(), monsters=GOBS)
    with pytest.raises(SpellError, match=r"Burning Hands fills a 15-foot Cone from Rin: aim it with aim= "
                                         r"\(N, NE, E, SE, S, SW, W, NW\)\."):
        enc.cast(srd, "burning-hands")
    with pytest.raises(SpellError, match=r"Shatter fills a 10-foot-radius Sphere: place it with at= "
                                         r"\(a square within 60 ft\)\."):
        enc.cast(srd, "shatter")
    with pytest.raises(SpellError, match="aim with one of"):
        enc.cast(srd, "burning-hands", aim="up")
    assert slots(srd, rin)[1] == 4 and enc.turns["Rin"].action


def test_area_refuses_targets(srd, rin_areas):
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(), monsters=GOBS)
    with pytest.raises(SpellError, match="Burning Hands catches everyone in its Cone; aim it and leave out targets."):
        enc.cast(srd, "burning-hands", targets=["goblin-1"], aim="E")
    assert slots(srd, rin)[1] == 4


def test_of_choice_filters(srd, rin_areas):
    enc, rin, _gobs = board_fight(srd, rin_areas, [2], lay(g1="E4", g2="E5"), monsters=GOBS)
    with pytest.raises(SpellError, match="^Goblin Warrior isn't in the Sphere.$"):
        enc.cast(srd, "sleep", targets=["goblin-3"], at="E4")
    assert slots(srd, rin)[1] == 4
    r = enc.cast(srd, "sleep", targets=["goblin-1"], at="E4")
    assert [o.target_id for o in r.outcomes] == ["goblin-1"]


def test_catches_no_one_still_spends(srd, rin_areas):
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(party=("A4",)), monsters=GOBS)
    r = enc.cast(srd, "burning-hands", aim="W")
    assert r.outcomes == () and "Burning Hands catches no one." in r.notes
    assert slots(srd, rin)[1] == 3


def test_off_board_unchanged(srd, rin_areas):
    enc, _rin, _gobs = fight(srd, rin_areas, [3, 3, 3, 2, 2])
    r = enc.cast(srd, "burning-hands", targets=["goblin-1", "goblin-2"])
    assert [o.target_id for o in r.outcomes] == ["goblin-1", "goblin-2"]
    enc2, _, _ = fight(srd, rin_areas, [])
    with pytest.raises(SpellError, match=r"^at= and aim= need a battle board\.$"):
        enc2.cast(srd, "burning-hands", targets=["goblin-1"], aim="E")


def test_thunderwave_pushes_on_fail(srd, rin_areas):
    enc, _rin, _gobs = board_fight(srd, rin_areas, [4, 4, 2], lay(g1="C4", g2="J1", g3="J8"), monsters=GOBS)
    r = enc.cast(srd, "thunderwave", aim="E")
    assert [o.target_id for o in r.outcomes] == ["goblin-1"]
    assert str(enc.board.positions["goblin-1"]) == "E4"
    assert any(n.startswith("Goblin Warrior is pushed to E4.") for n in r.outcomes[0].notes)


# --- Task 4: Dexterity saves take cover from the area's point of origin ---------------------------------

def test_save_bonus_counts(srd):
    from isekai_dm.combat.combatant import combatant_save, from_monster
    from isekai_dm.rules.dice import FixedRng

    gob = from_monster(srd, "goblin-warrior", combatant_id="goblin-1")
    plain = combatant_save(gob, "dex", 15, FixedRng([10]))
    helped = combatant_save(gob, "dex", 15, FixedRng([10]), bonus=2, bonus_from=("half cover",))
    assert helped.total == plain.total + 2
    assert "+2 from half cover" in helped.reasons


def test_half_cover_dex_save(srd, rin_areas):
    # D3 is a wall: from B4, two of the four lines to E3's corners cross it, so E3 has half cover
    enc, _, _ = board_fight(srd, rin_areas, [3, 3, 3, 10, 10], lay(g1="E3", g2="E5", g3="J8",
                                                                      terrain={"wall": ["D3"]}), monsters=GOBS)
    r = enc.cast(srd, "burning-hands", aim="E")
    first = next(o for o in r.outcomes if o.target_id == "goblin-1")
    second = next(o for o in r.outcomes if o.target_id == "goblin-2")
    assert first.save.total == second.save.total + 2
    assert "Goblin Warrior has half cover from the wall at D3: +2 to its Dexterity save." in r.notes


def test_cover_only_for_dex(srd, rin_areas):
    enc, _, _ = board_fight(srd, rin_areas, [4, 4, 10, 10], lay(g1="D3", g2="D5", g3="J8",
                                                                terrain={"wall": ["C3"]}), monsters=GOBS)
    r = enc.cast(srd, "thunderwave", aim="E")
    assert not any(" cover from " in n for n in r.notes)
    assert len({o.save.total for o in r.outcomes}) == 1


def test_cover_traced_from_sphere_center(srd, rin_areas, monkeypatch):
    # a Dexterity-save Shatter bursts at F6; the wall at E4 stands between F6 and D4, not between Rin (B4) and D4
    real = encounter_module.spell_profile
    monkeypatch.setattr(encounter_module, "spell_profile",
                        lambda s, name: replace(real(s, name), save_ability="dex") if "shatter" in name
                        else real(s, name))
    enc, _, _ = board_fight(srd, rin_areas, [3, 3, 3, 10, 10], lay(g1="D4", g2="H8", g3="J1",
                                                                  terrain={"wall": ["E4"]}), monsters=GOBS)
    r = enc.cast(srd, "shatter", at="F6")
    near, far = r.outcomes
    assert near.save.total == far.save.total + 2
    assert "Goblin Warrior has half cover from the wall at E4: +2 to its Dexterity save." in r.notes


# --- Review fixes --------------------------------------------------------------------------------------

def sorc_areas(ren3, *options):
    return replace(ren3, metamagic=tuple(options), prepared_spells=(*ren3.prepared_spells, "burning-hands"))


def test_careful_spell_on_a_board(srd, ren3, mei1):
    # Rin's cone east from B4 holds Mei (C4) and both goblins (D4, E5)
    enc, _, gobs = board_fight(srd, sorc_areas(ren3, "careful"), [3, 4, 5, 5, 5, 5], lay(party=("B4", "C4")),
                                 allies=[mei1], monsters=GOBS)
    r = enc.cast(srd, "Burning Hands", aim="E", metamagic={"careful": ["Mei"]})
    assert enc.combatants["Mei"].hp == enc.combatants["Mei"].max_hp
    assert gobs[0].hp < gobs[0].max_hp and gobs[1].hp < gobs[1].max_hp
    assert {o.target_id for o in r.outcomes} == {"Mei", "goblin-1", "goblin-2"}


def test_careful_names_only_creatures_caught(srd, ren3, mei1):
    enc, ren, _ = board_fight(srd, sorc_areas(ren3, "careful"), [], lay(party=("B4", "A1")),
                              allies=[mei1], monsters=GOBS)
    with pytest.raises(SpellError, match="^Mei isn't a target of this spell.$"):
        enc.cast(srd, "Burning Hands", aim="E", metamagic={"careful": ["Mei"]})
    assert slots_left(srd, ren.character)[1] == slots_left(srd, ren3)[1]


def test_heightened_spell_on_a_board(srd, ren3):
    enc, _, _ = board_fight(srd, sorc_areas(ren3, "heightened"), [5, 5, 5, 20, 3, 10], lay(), monsters=GOBS)
    r = enc.cast(srd, "Burning Hands", aim="E", metamagic={"heightened": "goblin-1"})
    first = next(o for o in r.outcomes if o.target_id == "goblin-1")
    assert not first.save.success  # rolled 20 and 3 with disadvantage, kept the 3
    assert any("Heightened" in reason for reason in first.save.reasons)


def test_area_target_limit(srd, rin_areas, monkeypatch):
    real = encounter_module.spell_profile
    monkeypatch.setattr(encounter_module, "spell_profile",
                        lambda s, name: replace(real(s, name), of_choice=True, max_targets=1)
                        if "burning" in name.lower() else real(s, name))
    enc, _, _ = board_fight(srd, rin_areas, [3, 3, 3, 2, 2], lay(), monsters=GOBS)
    with pytest.raises(SpellError, match="^Burning Hands has one target; you named 2.$"):
        enc.cast(srd, "Burning Hands", aim="E", targets=["goblin-1", "goblin-2"])
    r = enc.cast(srd, "Burning Hands", aim="E")        # nobody named: the nearest foes, up to the limit
    assert [o.target_id for o in r.outcomes] == ["goblin-1"]


def test_wrong_placement_keyword_refused(srd, rin_areas):
    enc, rin, _ = board_fight(srd, rin_areas, [], lay(), monsters=GOBS)
    with pytest.raises(SpellError, match=r"^Burning Hands goes out from Rin: aim it with aim=, not at=\.$"):
        enc.cast(srd, "Burning Hands", aim="E", at="Z9")
    with pytest.raises(SpellError, match=r"^Shatter is placed at a point: use at=, not aim=\.$"):
        enc.cast(srd, "shatter", at="E5", aim="N")
    assert enc.turns["Rin"].action and slots_left(srd, rin.character) == slots_left(srd, rin_areas)
