from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.features import uses_left

pytestmark = pytest.mark.usefixtures("no_feats")

UNDEAD = [("skeleton", "skeleton-1"), ("zombie", "zombie-1")]


def test_divine_spark_heals(srd, cleric3, barbarian3):
    enc, sora, _ = fight(srd, cleric3, [4], allies=[barbarian3])
    enc.combatants["Goro"].hp -= 10
    assert enc.divine_spark(srd, "Goro", "heal") == "✨ Sora's Divine Spark: Goro regains 7 HP."
    assert not enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 1


def test_divine_spark_damages_half_on_save(srd, cleric3):
    enc, _, gobs = fight(srd, cleric3, [4, 15])
    assert enc.divine_spark(srd, "goblin-1", "radiant") == (
        "✨ Sora's Divine Spark: Goblin Warrior saves 15 vs DC 13 and takes 3 radiant damage.")
    assert gobs[0].hp == gobs[0].max_hp - 3


def test_divine_spark_full_damage_on_a_fail(srd, cleric3):
    enc, _, _gobs = fight(srd, cleric3, [4, 4])
    assert enc.divine_spark(srd, "goblin-1", "necrotic") == (
        "✨ Sora's Divine Spark: Goblin Warrior fails 4 vs DC 13 and takes 7 necrotic damage.")


def test_divine_spark_needs_channel_divinity(srd, cleric1, cleric3):
    enc, _, _ = fight(srd, cleric1, [])
    with pytest.raises(ActionError, match="Channel Divinity"):
        enc.divine_spark(srd, "goblin-1", "radiant")
    enc, _, _ = fight(srd, replace(cleric3, resources_spent={"channel-divinity": 2}), [])
    with pytest.raises(ActionError, match="Channel Divinity"):
        enc.divine_spark(srd, "goblin-1", "radiant")
    with pytest.raises(ActionError, match="heal"):
        enc.divine_spark(srd, "goblin-1", "fire")
    assert enc.turns["Sora"].action


def test_turn_undead_turns_and_frees_on_damage(srd, cleric3, barbarian3):
    enc, _, _ = fight(srd, cleric3, [7, 16, 15, 3, 4], goblins=0, allies=[barbarian3], monsters=UNDEAD)
    assert enc.turn_undead(srd, ["skeleton-1", "zombie-1"]) == [
        "☀️ Skeleton fails 6 vs DC 13 and is turned: Frightened and Incapacitated.",
        "☀️ Zombie saves 16 vs DC 13 and holds its ground."]  # Zombie Wis save +0 (SRD)
    skel = enc.combatants["skeleton-1"]
    assert {"frightened", "incapacitated"} <= skel.conditions and enc.turned == {"skeleton-1": "Sora"}
    enc.end_turn()                                                      # Goro
    a = enc.attack(srd, "skeleton-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.hit and "Skeleton shakes off Turn Undead." in a.notes
    assert not {"frightened", "incapacitated"} & skel.conditions and enc.turned == {}


def test_turn_undead_refuses_living_targets(srd, cleric3):
    enc, sora, _ = fight(srd, cleric3, [], monsters=UNDEAD)
    with pytest.raises(ActionError, match="Undead"):
        enc.turn_undead(srd, ["skeleton-1", "goblin-1"])
    with pytest.raises(ActionError, match="one"):
        enc.turn_undead(srd, [])
    assert enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 2


def test_turned_undead_freed_when_cleric_incapacitated(srd, cleric3, barbarian3):
    enc, sora, _ = fight(srd, cleric3, [7], goblins=0, allies=[barbarian3], monsters=UNDEAD[:1])
    enc.turn_undead(srd, ["skeleton-1"])
    add_condition(sora, "incapacitated")
    enc.end_turn()
    notes = enc.start_turn()
    assert "Skeleton shakes off Turn Undead." in notes
    assert not {"frightened", "incapacitated"} & enc.combatants["skeleton-1"].conditions
