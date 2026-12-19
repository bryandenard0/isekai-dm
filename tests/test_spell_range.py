import pytest
from helpers import board_fight

from isekai_dm.rules.spellcasting import SpellError, slots_left
from isekai_dm.srd.spell_profiles import parse_range, spell_profile


def lay(party=("A1",), goblins=("A4", "H8"), size=(8, 8)):
    return {"size": list(size), "terrain": {}, "positions": {"goblin-1": goblins[0], "goblin-2": goblins[1]},
            "party_start": list(party)}


def test_range_parsing(srd):
    assert spell_profile(srd, "Fire Bolt").range_ft == 120
    assert spell_profile(srd, "Cure Wounds").range_ft == 5
    assert spell_profile(srd, "Burning Hands").range_ft == 0
    assert spell_profile(srd, "Hold Person").range_ft == 60
    assert parse_range("1 mile") is None and parse_range("Sight") is None and parse_range("Unlimited") is None
    assert parse_range("60 feet Component: V") == 60 and parse_range("Touch Component: V, S") == 5


def test_spell_range(srd, wizard3, monkeypatch):
    enc, rin, _ = board_fight(srd, wizard3, [], lay())
    monkeypatch.setattr(enc.board, "distance", lambda a, b: 130)
    before = slots_left(srd, rin.character)
    with pytest.raises(SpellError, match=r"Goblin Warrior is 130 ft away, out of Fire Bolt's range \(120 ft\)."):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    with pytest.raises(SpellError, match="out of Magic Missile's range"):
        enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    assert enc.turns["Rin"].action and slots_left(srd, rin.character) == before


def test_touch_needs_5_ft(srd, cleric1, barbarian3):
    enc, _, _ = board_fight(srd, cleric1, [], lay(party=("A1", "A3")), allies=[barbarian3])
    with pytest.raises(SpellError, match=r"Goro is 10 ft away, out of Cure Wounds's range \(5 ft\)."):
        enc.cast(srd, "Cure Wounds", targets=["Goro"])
    enc, _, _ = board_fight(srd, cleric1, [4, 4], lay(party=("A1", "A2")), allies=[barbarian3])
    enc.combatants["Goro"].hp = 1
    assert enc.cast(srd, "Cure Wounds", targets=["Goro"]).outcomes[0].healed > 0


def test_self_spells_not_range_checked(srd, wizard3, monkeypatch):
    enc, _, _ = board_fight(srd, wizard3, [1, 1, 1, 10, 10], lay())
    monkeypatch.setattr(enc.board, "distance", lambda a, b: 50)
    # Plan 3c: on a board a Self area is aimed, and the area picks the targets
    assert [o.target_id for o in enc.cast(srd, "Burning Hands", aim="S").outcomes] == ["goblin-1"]


def test_spell_attack_threatened(srd, wizard3):
    enc, _, _ = board_fight(srd, wizard3, [15, 3, 6], lay(goblins=("B2", "A6")))
    o = enc.cast(srd, "Fire Bolt", targets=["goblin-2"]).outcomes[0]
    assert "Disadvantage: an enemy is within 5 feet of Rin." in o.notes
