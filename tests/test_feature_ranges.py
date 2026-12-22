"""Class features check their range on the battle board (Plan 3c, Tasks 7-8).

The board is at most 12 squares a side, so nothing on it is more than 55 ft apart: tests for 60-foot features
stretch the board's distance by hand."""
import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.features import uses_left

pytestmark = pytest.mark.usefixtures("no_feats")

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


# --- Task 8: Monk, Druid, Warlock and Sorcerer ------------------------------------------------------

TWO_GOBS = [("goblin-warrior", "goblin-1"), ("goblin-warrior", "goblin-2")]


def two_gob_lay(party=("A1",), g1="B1", g2="C1"):
    return {"size": [12, 8], "party_start": list(party), "terrain": {}, "positions": {"goblin-1": g1, "goblin-2": g2}}


def test_deflect_redirect_range(srd, lin3):
    enc, lin, gobs = board_fight(srd, lin3, [18, 5, 4], two_gob_lay(), monsters=TWO_GOBS)
    enc.end_turn()  # goblin-1's turn
    a = enc.attack(srd, "Lin", "Scimitar", deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 0 and not enc.turns["Lin"].reaction
    assert "🛡️ Lin deflects 7 damage." in a.notes
    assert ("Lin can't redirect the blow: Goblin Warrior is 10 ft away, out of Deflect Attacks' range (5 ft). 💡 "
            + TIPS["range"]) in a.notes
    assert uses_left(srd, lin.character)["focus"] == 3 and gobs[1].hp == gobs[1].max_hp


def test_lands_aid_sphere(srd, hana3, ren):
    enc, hana, gobs = board_fight(srd, hana3, [3, 5, 7, 15], two_gob_lay(party=("A1", "B1"), g1="E1", g2="F2"),
                                  allies=[ren], monsters=TWO_GOBS)
    enc.combatants["Ren"].hp = 1
    with pytest.raises(ActionError, match=r"^Land's Aid fills a 10-foot-radius Sphere: place it with at= "
                                          r"\(a square within 60 ft\)\.$"):
        enc.lands_aid(srd, ["goblin-1"], None)
    with pytest.raises(ActionError, match="^Ren isn't in the Sphere.$"):
        enc.lands_aid(srd, ["goblin-1", "goblin-2"], "Ren", at="F1")
    with pytest.raises(ActionError, match="^Goblin Warrior isn't in the Sphere.$"):
        enc.lands_aid(srd, ["goblin-1", "goblin-2"], None, at="I1")
    stretch(enc, 65)
    with pytest.raises(ActionError, match=r"^F1 is 65 ft away, out of Land's Aid's range \(60 ft\)\.$"):
        enc.lands_aid(srd, ["goblin-1"], None, at="F1")
    del enc.board.distance
    assert enc.turns["Hana"].action and uses_left(srd, hana.character)["wild-shape"] == 2
    notes = enc.lands_aid(srd, ["goblin-1", "goblin-2"], None, at="F1")
    assert len(notes) == 2 and gobs[0].hp < gobs[0].max_hp and gobs[1].hp < gobs[1].max_hp


def test_lands_aid_off_board_has_no_at(srd, hana3):
    from helpers import fight

    enc, _, _ = fight(srd, hana3, [])
    with pytest.raises(ActionError, match=r"^at= needs a battle board\.$"):
        enc.lands_aid(srd, ["goblin-1"], None, at="E1")


def test_dark_ones_blessing_nearby(srd, barbarian3, akira3):
    enc, _, gobs = board_fight(srd, barbarian3, [15, 6, 6, 6, 6], two_gob_lay(party=("A1", "D1"), g2="L8"),
                               allies=[akira3], monsters=TWO_GOBS)
    gobs[0].hp = 1
    r = enc.attack(srd, "goblin-1", "Nodachi")
    assert gobs[0].hp == 0
    assert "😈 Dark One's Blessing: Akira gains 6 temporary HP." in r.notes
    assert enc.combatants["Akira"].temp_hp == 6


def test_dark_ones_blessing_not_from_afar(srd, barbarian3, akira3):
    enc, _, gobs = board_fight(srd, barbarian3, [15, 6, 6, 6, 6], two_gob_lay(party=("A1", "E1"), g2="L8"),
                               allies=[akira3], monsters=TWO_GOBS)
    gobs[0].hp = 1
    r = enc.attack(srd, "goblin-1", "Nodachi")
    assert gobs[0].hp == 0 and not any("Dark One" in n for n in r.notes)


def test_dark_ones_blessing_own_kill_once(srd, akira3):
    enc, ak, gobs = board_fight(srd, akira3, [15, 6], two_gob_lay(g1="C1", g2="L8"), monsters=TWO_GOBS)
    gobs[0].hp = 3
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert sum("Dark One's Blessing" in n for n in r.notes) == 1 and ak.temp_hp == 6


def test_distant_spell_range(srd, ren3):
    from dataclasses import replace

    ren = replace(ren3, metamagic=(*ren3.metamagic, "distant"))
    enc, _, _ = board_fight(srd, ren, [15, 6], two_gob_lay(g1="L1"), monsters=TWO_GOBS)
    stretch(enc, 150)
    from isekai_dm.rules.spellcasting import SpellError

    with pytest.raises(SpellError, match=r"out of Fire Bolt's range \(120 ft\)"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    assert enc.cast(srd, "Fire Bolt", targets=["goblin-1"], metamagic={"distant": True}).outcomes
    enc.turns["Ren"].action = True
    stretch(enc, 25)
    with pytest.raises(SpellError, match=r"out of Light's range \(5 ft\)"):
        enc.cast(srd, "Light", at="F1")
    enc.cast(srd, "Light", at="F1", metamagic={"distant": True})
    assert any(x.square == enc.board.square("F1") for x in enc.lights)


def test_eldritch_spear_range(srd, akira3):
    from dataclasses import replace

    from isekai_dm.rules.spellcasting import SpellError

    enc, _, _ = board_fight(srd, akira3, [15, 6], two_gob_lay(g1="L1"), monsters=TWO_GOBS)
    stretch(enc, 150)
    with pytest.raises(SpellError, match=r"out of Eldritch Blast's range \(120 ft\)"):
        enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    spear = replace(akira3, invocations=(*akira3.invocations, "eldritch-spear:eldritch-blast"))
    enc, _, _ = board_fight(srd, spear, [15, 6], two_gob_lay(g1="L1"), monsters=TWO_GOBS)
    stretch(enc, 150)
    assert enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]).outcomes
    stretch(enc, 215)
    enc.turns["Akira"].action = True
    with pytest.raises(SpellError, match=r"out of Eldritch Blast's range \(210 ft\)"):
        enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])


def test_dark_ones_blessing_each_drop(srd, barbarian3, akira3):
    enc, _, gobs = board_fight(srd, barbarian3, [15, 6, 6, 15, 6, 6, 6, 6], two_gob_lay(party=("A1", "D1"), g2="L8"),
                               allies=[akira3], monsters=TWO_GOBS)
    ak = enc.combatants["Akira"]
    gobs[0].hp = 1
    enc.attack(srd, "goblin-1", "Nodachi")
    ak.temp_hp = 0
    gobs[0].hp, gobs[0].dead = 1, False  # back on its feet
    enc.turns["Goro"].action = True
    r = enc.attack(srd, "goblin-1", "Nodachi")
    assert "😈 Dark One's Blessing: Akira gains 6 temporary HP." in r.notes
