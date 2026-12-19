"""Class features check their range on the battle board (Plan 3c, Tasks 7-8).

The board is at most 12 squares a side, so nothing on it is more than 55 ft apart: tests for 60-foot features
stretch the board's distance by hand."""
import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.features import uses_left

GOB = [("goblin-warrior", "goblin-1")]
UNDEAD = [("skeleton", "skeleton-1")]


def lay(party=("A1", "B1"), foe="L8", foe_id="goblin-1", terrain=None):
    return {"size": [12, 8], "party_start": list(party), "terrain": terrain or {}, "positions": {foe_id: foe}}


def stretch(enc, feet):
    enc.board.distance = lambda a, b: feet


def test_bardic_inspiration_range(srd, mei3, barbarian3):
    enc, mei, _ = board_fight(srd, mei3, [], lay(), allies=[barbarian3], monsters=GOB)
    stretch(enc, 65)
    with pytest.raises(ActionError) as err:
        enc.inspire(srd, "Goro")
    assert str(err.value) == ("Goro is 65 ft away, out of Bardic Inspiration's range (60 ft). 💡 " + TIPS["range"])
    assert enc.turns["Mei"].bonus_action and uses_left(srd, mei.character)["bardic-inspiration"] == 3
    stretch(enc, 60)
    assert enc.inspire(srd, "Goro").startswith("🎵 Mei inspires Goro")


def test_range_tip_only_once(srd, mei3, barbarian3):
    enc, _, _ = board_fight(srd, mei3, [], lay(), allies=[barbarian3], monsters=GOB)
    stretch(enc, 65)
    for _ in range(2):
        with pytest.raises(ActionError) as err:
            enc.inspire(srd, "Goro")
    assert str(err.value) == "Goro is 65 ft away, out of Bardic Inspiration's range (60 ft)."


def test_cutting_words_range_and_sight(srd, mei3):
    enc, mei, _ = board_fight(srd, mei3, [12, 4], lay(party=("A1",), foe="B1"), monsters=GOB)
    enc.end_turn()  # goblin-1's turn
    stretch(enc, 65)
    with pytest.raises(ActionError, match=r"^Goblin Warrior is 65 ft away, out of Cutting Words' range \(60 ft\)"):
        enc.attack(srd, "Mei", "Shortbow", cutting_words=("Mei", "attack"))
    del enc.board.distance
    enc.board.terrain[enc.board.square("B1")] = "fog"
    with pytest.raises(ActionError, match="^Mei can't see Goblin Warrior.$"):
        enc.attack(srd, "Mei", "Scimitar", cutting_words=("Mei", "attack"))
    assert enc.turns["Mei"].reaction and enc.turns["goblin-1"].action
    assert uses_left(srd, mei.character)["bardic-inspiration"] == 3


def test_divine_spark_range_and_sight(srd, cleric3):
    enc, sora, _ = board_fight(srd, cleric3, [4, 4], lay(party=("A1",), foe="H1"), monsters=GOB)
    with pytest.raises(ActionError, match=r"^Goblin Warrior is 35 ft away, out of Divine Spark's range \(30 ft\)"):
        enc.divine_spark(srd, "goblin-1", "radiant")
    enc.board.positions["goblin-1"] = enc.board.square("G1")
    enc.board.terrain[enc.board.square("G1")] = "fog"
    with pytest.raises(ActionError, match="^Sora can't see Goblin Warrior.$"):
        enc.divine_spark(srd, "goblin-1", "radiant")
    assert enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 2
    del enc.board.terrain[enc.board.square("G1")]
    assert "Divine Spark" in enc.divine_spark(srd, "goblin-1", "radiant")


def test_turn_undead_range(srd, cleric3):
    enc, sora, _ = board_fight(srd, cleric3, [1], lay(party=("A1",), foe="H1", foe_id="skeleton-1"), monsters=UNDEAD)
    with pytest.raises(ActionError, match=r"^Skeleton is 35 ft away, out of Turn Undead's range \(30 ft\)"):
        enc.turn_undead(srd, ["skeleton-1"])
    assert enc.turns["Sora"].action and uses_left(srd, sora.character)["channel-divinity"] == 2
    enc.board.positions["skeleton-1"] = enc.board.square("G1")
    assert enc.turn_undead(srd, ["skeleton-1"])


def test_preserve_life_range(srd, cleric3, barbarian3):
    enc, _, _ = board_fight(srd, cleric3, [], lay(party=("A1", "H1")), allies=[barbarian3], monsters=GOB)
    goro = enc.combatants["Goro"]
    goro.hp = 5
    with pytest.raises(ActionError, match=r"^Goro is 35 ft away, out of Preserve Life's range \(30 ft\)"):
        enc.preserve_life(srd, {"Goro": 5})
    assert enc.turns["Sora"].action and goro.hp == 5
    enc.board.positions["Goro"] = enc.board.square("G1")
    assert "Goro regains 5 HP" in enc.preserve_life(srd, {"Goro": 5})


def test_lay_on_hands_is_touch(srd, paladin3, kaito):
    enc, aria, _ = board_fight(srd, paladin3, [], lay(party=("A1", "C1")), allies=[kaito], monsters=GOB)
    enc.combatants["Kaito"].hp -= 5
    with pytest.raises(ActionError, match=r"^Kaito is 10 ft away, out of Lay on Hands' range \(5 ft\)"):
        enc.lay_on_hands(srd, "Kaito", 5)
    assert enc.turns["Aria"].bonus_action and uses_left(srd, aria.character)["lay-on-hands"] == 15
    enc.board.positions["Kaito"] = enc.board.square("B1")
    assert "Kaito" in enc.lay_on_hands(srd, "Kaito", 5)


def test_help_needs_the_enemy_within_5_ft(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay(party=("A1",), foe="C1"), monsters=GOB)
    with pytest.raises(ActionError, match=r"^Goblin Warrior is 10 ft away, out of Help's range \(5 ft\)"):
        enc.help_attack("goblin-1")
    assert enc.turns["Kaito"].action and "goblin-1" not in enc.help_marks
    enc.board.positions["goblin-1"] = enc.board.square("B1")
    enc.help_attack("goblin-1")
    assert enc.help_marks["goblin-1"] == "Kaito"
