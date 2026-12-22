"""Final-review fixes for Plan 3b: hidden information stays hidden, and refusals spend nothing."""
from dataclasses import replace

import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import Square
from isekai_dm.present.board_text import render_board_text
from isekai_dm.rules.spellcasting import SpellError, slots_left

pytestmark = pytest.mark.usefixtures("no_feats")

COLUMN = {"wall": [f"C{r}" for r in range(1, 9)]}


def lay(g1="E1", g2="L8", terrain=None, party=("A1",)):
    return {"size": [12, 8], "party_start": list(party), "positions": {"goblin-1": g1, "goblin-2": g2},
            "terrain": terrain or {}}


def hide_goblin(enc, foes, cid="goblin-1"):
    foe = next(f for f in foes if f.id == cid)
    foe.conditions.add("invisible")
    enc.hide_totals[cid] = 14
    return foe


def test_guess_into_total_cover_refused_alike(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [], lay(terrain=COLUMN))
    hide_goblin(enc, foes)
    for at in ("E1", "E2"):  # right or wrong, the same refusal: no free probe
        with pytest.raises(ActionError, match=f"{at} is behind total cover from Kaito."):
            enc.attack(srd, "goblin-1", "Kunai", ranged=True, at=at)
    assert enc.turns["Kaito"].action


def test_whiff_still_runs_the_pre_spend_checks(srd, kaito):
    enc, hero, foes = board_fight(srd, kaito, [], lay())
    hide_goblin(enc, foes)
    hero.effects.add("addled")
    with pytest.raises(ActionError, match="Addled"):
        enc.attack_square(srd, "F3", "Kunai", ranged=True, reaction=True)
    assert enc.turns["Kaito"].reaction


def test_attack_square_checks_the_weapon_name(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    with pytest.raises(Exception, match="Banana"):
        enc.attack_square(srd, "B2", "Banana")
    assert enc.turns["Kaito"].action


def test_spells_cant_target_a_hidden_creature(srd, wizard3):
    enc, rin, foes = board_fight(srd, wizard3, [], lay(g1="E1"))
    hide_goblin(enc, foes)
    before = slots_left(srd, rin.character)
    for spell in ("Fire Bolt", "Magic Missile"):
        with pytest.raises(SpellError, match="You can't see Goblin Warrior; it's hidden."):
            enc.cast(srd, spell, targets=["goblin-1"])
    assert enc.turns["Rin"].action and slots_left(srd, rin.character) == before


def test_bonus_attacks_cant_target_a_hidden_creature(srd, kaito):
    enc, hero, foes = board_fight(srd, kaito, [], lay(g1="B1"))
    goblin = hide_goblin(enc, foes)
    with pytest.raises(ActionError, match="You can't see Goblin Warrior"):
        enc._board_kwargs(srd, hero, goblin, "Kunai")


def test_cleave_uses_cover_and_sight(srd, fighter3):
    axe = replace(fighter3, weapons=("Greataxe",), weapon_masteries=("greataxe",))
    enc, _, _ = board_fight(srd, axe, [15, 5, 15, 5], {"size": [8, 8], "party_start": ["A1"],
                                                       "positions": {"goblin-1": "B1", "goblin-2": "B2"},
                                                       "terrain": {"fog": ["B2"]}})
    enc.attack(srd, "goblin-1", "Greataxe")
    c = enc.cleave(srd, "goblin-2", "Greataxe")
    assert "Disadvantage: Mira can't see Goblin Warrior." in c.context.reasons


def test_hiding_again_keeps_the_old_spot(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [20, 20], lay(g1="E3", g2="E4", terrain=COLUMN))
    assert enc.hide(srd, bonus=False).success
    enc.hide_totals["Kaito"] = 25  # unheard
    enc.move(srd, "A7")
    enc.turns["Kaito"].action = True
    assert enc.hide(srd).success
    assert enc.known["enemy"]["Kaito"] == Square(0, 0)


def test_copy_never_names_a_hidden_watcher(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [], lay(g1="E1", g2="L8"))
    hide_goblin(enc, foes)
    ok, why = enc.can_hide(srd, "Kaito")
    assert not ok and why.startswith("Kaito can't hide here: an unseen enemy can see Kaito clearly.")


def test_cover_note_never_names_a_hidden_blocker(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [11, 3, 3, 3, 3], lay(g1="E1", g2="C1"))
    hide_goblin(enc, foes, "goblin-2")
    res = enc.attack(srd, "goblin-1", "Kunai", ranged=True)
    assert "Goblin Warrior has half cover from an unseen creature: +2 AC." in res.notes


def test_a_hidden_creature_that_falls_is_no_longer_hidden(srd, kaito):
    enc, _, foes = board_fight(srd, kaito, [20, 20, 4, 4, 4, 4, 4, 4], lay(g1="B1"))
    goblin = hide_goblin(enc, foes)
    enc.known["party"]["goblin-1"] = Square(1, 0)
    goblin.hp = 1
    enc.attack(srd, "goblin-1", "Katana", at="B1")
    assert goblin.hp == 0
    assert "goblin-1" not in enc.hide_totals and "invisible" not in goblin.conditions
    assert "? Goblin" not in render_board_text(enc, {"Kaito": "Kaito", "goblin-1": "Goblin 1", "goblin-2": "Goblin 2"})


def test_spotted_mid_move(srd, kaito):
    # Hidden behind C1–C4, Kaito runs down column A past open, bright ground a goblin at E7 can see, into fog.
    enc, hero, _ = board_fight(srd, kaito, [20], lay(g1="E7", g2="E1",
                                                     terrain={"wall": ["C1", "C2", "C3", "C4"], "fog": ["A8"]}))
    assert enc.hide(srd).success
    enc.turns["Kaito"].movement = 60
    res = enc.move(srd, "A8")
    assert any("spots Kaito" in n for n in res.notes)
    assert "invisible" not in hero.conditions
