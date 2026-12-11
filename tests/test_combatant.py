import pytest

from isekai_dm.combat.combatant import from_character, from_monster, sync_to_character
from isekai_dm.srd import SrdLookupError


def test_kaito_combatant(srd, kaito):
    c = from_character(srd, kaito, protected=True)
    assert (c.id, c.side, c.kind, c.ac, c.hp, c.max_hp, c.speed, c.save_bonuses["dex"], c.initiative_bonus,
            c.protected) == ("Kaito", "party", "character", 14, 10, 10, 30, 5, 3, True)
    assert c.conscious and not c.bloodied and c.character is kaito


def test_goblin_warrior(srd):
    g = from_monster(srd, "Goblin Warrior", combatant_id="goblin-1")
    assert (g.id, g.name, g.ac, g.hp, g.speed, g.initiative_bonus, g.side, g.kind, g.monster_index) == (
        "goblin-1", "Goblin Warrior", 15, 10, 30, 2, "enemy", "monster", "goblin-warrior")


def test_skeleton_defenses(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1")
    assert (s.vulnerabilities, s.immunities, s.condition_immunities) == (
        frozenset({"bludgeoning"}), frozenset({"poison"}), frozenset({"exhaustion", "poisoned"}))


def test_monster_save_uses_listed_total(srd):
    z = from_monster(srd, "zombie", combatant_id="z1")
    assert (z.save_bonuses["wis"], z.save_bonuses["str"]) == (0, 1)
    assert z.speed == 20


def test_unknown_monster_suggests(srd):
    with pytest.raises(SrdLookupError) as e:
        from_monster(srd, "goblin warior", combatant_id="x")
    assert "goblin-warrior" in str(e.value)


def test_bloodied(srd):
    g = from_monster(srd, "goblin-warrior", combatant_id="g")
    g.hp = 5
    assert g.bloodied


def test_sync_back(srd, kaito):
    c = from_character(srd, kaito)
    c.hp, c.temp_hp, c.exhaustion = 4, 3, 1
    ch = sync_to_character(c)
    assert (ch.current_hp, ch.temp_hp, ch.exhaustion, ch.dead) == (4, 3, 1, False)
    assert kaito.current_hp == 10
