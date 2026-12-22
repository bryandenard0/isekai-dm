import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.rules.features import uses_left

pytestmark = pytest.mark.usefixtures("no_feats")


def mei_then_goro(srd, bard, barbarian3, after):
    enc, mei, gobs = fight(srd, bard, after, allies=[barbarian3])
    return enc, mei, gobs


def test_inspire(srd, mei1, barbarian3):
    enc, mei, _ = mei_then_goro(srd, mei1, barbarian3, [])
    assert enc.inspire(srd, "Goro") == "🎵 Mei inspires Goro: a d6 of Bardic Inspiration. (2 left)"
    assert enc.inspiration["Goro"] == ("Mei", "1d6") and not enc.turns["Mei"].bonus_action
    assert uses_left(srd, mei.character)["bardic-inspiration"] == 2


def test_die_kept_on_a_hit(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [15, 3, 4])
    enc.inspire(srd, "Goro")
    enc.end_turn()                                                    # Goro's turn
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.hit and not a.rescue_used and "Goro" in enc.inspiration


def test_die_turns_a_miss_into_a_hit_once(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [8, 4, 3, 4, 8])
    enc.inspire(srd, "Goro")
    enc.end_turn()
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)   # 8+5 = 13 misses; +4 = 17
    assert a.hit and a.rescue_used and a.attack_bonus == 9 and "Goro" not in enc.inspiration
    assert "🎵 Goro adds Bardic Inspiration: +4." in a.notes
    enc.turns["Goro"].action = True
    b = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)   # no die left: 13 misses
    assert not b.hit


def test_no_die_on_a_natural_1(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [1])
    enc.inspire(srd, "Goro")
    enc.end_turn()
    assert not enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False).hit
    assert "Goro" in enc.inspiration


def test_one_die_at_a_time_and_not_self(srd, mei1, barbarian3):
    enc, mei, _ = mei_then_goro(srd, mei1, barbarian3, [])
    enc.inspire(srd, "Goro")
    enc.turns["Mei"].bonus_action = True
    with pytest.raises(ActionError, match="already"):
        enc.inspire(srd, "Goro")
    with pytest.raises(ActionError, match="yourself"):
        enc.inspire(srd, "Mei")
    assert uses_left(srd, mei.character)["bardic-inspiration"] == 2 and enc.turns["Mei"].bonus_action


def test_inspire_needs_uses(srd, mei1, barbarian3):
    from dataclasses import replace
    enc, _, _ = mei_then_goro(srd, replace(mei1, resources_spent={"bardic-inspiration": 3}), barbarian3, [])
    with pytest.raises(ActionError, match="Bardic Inspiration"):
        enc.inspire(srd, "Goro")


def test_inspiration_on_a_failed_save(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [7, 5])
    enc.inspire(srd, "Goro")
    s = enc.save(srd, "Goro", "wis", 13)                              # 7 + 1 = 8 fails; +5 = 13
    assert s.success and s.rescue == 5 and "Goro" not in enc.inspiration


def test_save_without_a_die(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [7])
    s = enc.save(srd, "Goro", "wis", 13)
    assert not s.success and s.rescue == 0


def test_cutting_words_turns_a_hit_into_a_miss(srd, mei3):
    enc, mei, _ = fight(srd, mei3, [12, 4])
    enc.end_turn()                                                    # goblin-1's turn
    a = enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "attack"))
    assert not a.hit and "✂️ Mei's Cutting Words: -4 to the attack roll." in a.notes
    assert not enc.turns["Mei"].reaction and uses_left(srd, mei.character)["bardic-inspiration"] == 2


def test_cutting_words_on_damage(srd, mei3):
    enc, _mei, _ = fight(srd, mei3, [15, 4, 4])
    enc.end_turn()
    a = enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "damage"))
    assert a.hit and a.damage.taken == 2 and "✂️ Mei's Cutting Words: -4 damage." in a.notes


def test_cutting_words_not_spent_on_a_miss(srd, mei3):
    enc, mei, _ = fight(srd, mei3, [3])
    enc.end_turn()
    enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "attack"))
    assert enc.turns["Mei"].reaction and uses_left(srd, mei.character)["bardic-inspiration"] == 3


def test_cutting_words_needs_lore_and_reaction(srd, mei1, mei3):
    enc, _, _ = fight(srd, mei1, [])
    enc.end_turn()
    with pytest.raises(ActionError, match="Cutting Words"):
        enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "attack"))
    enc, _, _ = fight(srd, mei3, [])
    enc.end_turn()
    enc.turns["Mei"].reaction = False
    with pytest.raises(ActionError, match="reaction"):
        enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "attack"))
    assert enc.turns["goblin-1"].action


def test_inspiration_on_a_failed_check(srd, mei1, barbarian3):
    enc, _, _ = mei_then_goro(srd, mei1, barbarian3, [3, 6])
    enc.inspire(srd, "Goro")
    enc.end_turn()
    r = enc.hide(srd, concealed=True)                                # Goro's Stealth: 3 + 1 = 4 fails DC 15
    assert ("Bardic Inspiration", 6) in r.parts and "Goro" not in enc.inspiration


def test_inspiration_rescues_a_spell_attack(srd, mei1, wizard3):
    enc, _, _gobs = fight(srd, mei1, [8, 4, 6], allies=[wizard3])
    enc.inspire(srd, "Rin")
    enc.end_turn()                                                    # Rin's turn
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"])              # 8 + 5 = 13 misses AC 15; +4 = 17
    o = r.outcomes[0]
    assert o.hit and o.rescue == 4 and o.damage.taken == 6 and "Rin" not in enc.inspiration
    assert "🎵 Rin adds Bardic Inspiration: +4." in r.notes


def test_cutting_words_not_spent_on_a_natural_20(srd, mei3):
    enc, mei, _ = fight(srd, mei3, [20, 4, 4])
    enc.end_turn()
    a = enc.attack(srd, "Mei", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "attack"))
    assert a.hit and a.critical and enc.turns["Mei"].reaction
    assert uses_left(srd, mei.character)["bardic-inspiration"] == 3
