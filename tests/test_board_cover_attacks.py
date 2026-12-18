import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.teaching import TIPS
from isekai_dm.rules.spellcasting import SpellError, slots_left


def lay(g1="E1", g2="L8", terrain=None, party=("A1",)):
    return {"size": [12, 8], "party_start": list(party), "positions": {"goblin-1": g1, "goblin-2": g2},
            "terrain": terrain or {}}


COLUMN = {"wall": [f"C{r}" for r in range(1, 9)]}


def test_teach_once_per_encounter(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    assert enc.teach("cover") == "💡 " + TIPS["cover"]
    assert enc.teach("cover") == ""
    assert TIPS["spotted"].startswith("The 2024 rules are unclear about when hiding ends.")


def test_half_cover_adds_2_ac(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [11], lay(terrain={"wall": ["C1"]}))
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert res.roll.total + res.attack_bonus == 16  # would hit AC 15
    assert not res.hit
    assert "Goblin Warrior has half cover from the wall at C1: +2 AC." in res.notes
    assert "💡 " + TIPS["cover"] in res.notes
    enc.turns[kaito.name].action = True
    enc.rng._values.extend([11])
    again = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert "💡 " + TIPS["cover"] not in again.notes


def test_creature_cover_note_names_creature(srd, kaito, mira):
    enc, _, _ = board_fight(srd, kaito, [11], lay(party=("A1", "C1")), allies=[mira])
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert "Goblin Warrior has half cover from Mira: +2 AC." in res.notes


def test_total_cover_refused(srd, kaito, wizard3):
    enc, _, _ = board_fight(srd, kaito, [], lay(terrain=COLUMN))
    with pytest.raises(ActionError, match="Goblin Warrior has total cover from Kaito."):
        enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert enc.turns["Kaito"].action
    enc, rin, _ = board_fight(srd, wizard3, [], lay(terrain=COLUMN))
    before = slots_left(srd, rin.character)
    with pytest.raises(SpellError, match="Goblin Warrior has total cover from Rin."):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    assert enc.turns["Rin"].action and slots_left(srd, rin.character) == before


def test_unseen_target_disadvantage(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [11, 3, 3, 3, 3, 3], lay(terrain={"fog": ["E1"]}))
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert "Disadvantage: Kaito can't see Goblin Warrior." in res.context.reasons
    assert "💡 " + TIPS["unseen"] in res.notes


def test_unseen_attacker_advantage(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [11, 11, 3, 3, 3, 3], {**lay(terrain={"darkness": ["A1"]}),
                                                   "positions": {"bandit-1": "E1"}},
                            monsters=[("bandit", "bandit-1")])
    res = enc.attack(srd, "bandit-1", "Kunai", ranged=True)
    assert "Advantage: Bandit can't see Kaito." in res.context.reasons
    assert not any("Kaito can't see" in r for r in res.context.reasons)


def test_invisible_not_doubled(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [11, 11, 3, 3, 3, 3], lay())
    foes[0].conditions.add("invisible")
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert "Disadvantage: Goblin Warrior is Invisible." in res.context.reasons
    assert not any("can't see" in r for r in res.context.reasons)


def test_spell_attack_gets_cover(srd, wizard3):
    enc, _, _ = board_fight(srd, wizard3, [10, 5, 5, 5], lay(terrain={"wall": ["C1"]}))
    out = enc.cast(srd, "Fire Bolt", targets=["goblin-1"]).outcomes[0]
    assert out.target_ac == 17


def test_spell_attack_cover_note(srd, wizard3):
    enc, _, _ = board_fight(srd, wizard3, [10, 5, 5, 5], lay(terrain={"wall": ["C1"]}))
    assert "Goblin Warrior has half cover from the wall at C1: +2 AC." in enc.cast(srd, "Fire Bolt", targets=["goblin-1"]).notes
