import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError, sight
from isekai_dm.combat.board import Square
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.sight import can_see, darkvision, light_at, seen_level, torch


def lay(party=("A1",), g1="L8", g2="L7", terrain=None):
    return {"size": [12, 8], "party_start": list(party), "positions": {"goblin-1": g1, "goblin-2": g2},
            "terrain": terrain or {}}


def test_darkvision_values(srd, rin, goro, mira, kaito):
    assert [darkvision(srd, from_character(srd, c)) for c in (rin, goro, mira, kaito)] == [60, 120, 120, 0]
    assert darkvision(srd, from_monster(srd, "goblin-warrior", combatant_id="g")) == 60


def test_torch_radii(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [], lay())
    enc.board.ambient = "darkness"
    enc.lights = [torch(carrier=hero.id)]
    levels = [light_at(enc, Square(c, 0)) for c in (4, 5, 8, 9)]
    assert levels == ["bright", "dim", "dim", "darkness"]


def test_walls_block_light(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [], lay(terrain={"wall": [f"C{r}" for r in range(1, 9)]}))
    enc.board.ambient = "darkness"
    enc.lights = [torch(carrier=hero.id)]
    assert light_at(enc, Square(1, 0)) == "bright"
    assert light_at(enc, Square(4, 0)) == "darkness"


def test_carried_light_moves(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [], lay())
    enc.board.ambient = "darkness"
    enc.lights = [torch(carrier=hero.id)]
    enc.board.positions[hero.id] = Square(8, 0)  # 40 ft from A1
    assert light_at(enc, Square(0, 0)) == "dim"
    assert light_at(enc, Square(11, 0)) == "bright"


def test_dropped_torch_stays(srd, kaito):
    enc, hero, _ = board_fight(srd, kaito, [], lay())
    enc.board.ambient = "darkness"
    enc.lights = [torch(carrier=hero.id), torch(carrier=hero.id)]
    assert enc.drop_light(srd) == "Kaito drops the torch at A1."
    enc.board.positions[hero.id] = Square(11, 7)
    assert light_at(enc, Square(0, 0)) == "bright"
    with pytest.raises(ActionError, match="already"):
        enc.drop_light(srd)


def test_drop_with_no_light_refused(srd, kaito):
    enc, _, _ = board_fight(srd, kaito, [], lay())
    with pytest.raises(ActionError, match="isn't carrying a light"):
        enc.drop_light(srd)


def test_fog_blocks_everyone(srd, rin):
    enc, hero, _ = board_fight(srd, rin, [], lay(g1="E1", terrain={"fog": ["C1"]}))
    assert not can_see(enc, srd, hero.id, "goblin-1")
    enc2, hero2, _ = board_fight(srd, rin, [], lay(g1="E1", terrain={"fog": ["E1"]}))
    assert not can_see(enc2, srd, hero2.id, "goblin-1")


def test_darkness_needs_darkvision(srd, rin, kaito):
    for ch, sees in ((kaito, False), (rin, True)):
        enc, hero, _ = board_fight(srd, ch, [], lay(g1="E1", terrain={"darkness": ["E1"]}))
        assert can_see(enc, srd, hero.id, "goblin-1") is sees


def test_darkvision_range_edge(srd, rin, monkeypatch):
    monkeypatch.setattr(sight, "darkvision", lambda srd, c: 30 if c.side == "party" else 0)
    for at, sees in (("G1", True), ("H1", False)):
        enc, hero, _ = board_fight(srd, rin, [], lay(g1=at))
        enc.board.ambient = "darkness"
        assert can_see(enc, srd, hero.id, "goblin-1") is sees


def test_darkvision_upgrades_dim(srd, rin, kaito):
    for ch, level in ((rin, "bright"), (kaito, "dim")):
        enc, hero, _ = board_fight(srd, ch, [], lay())
        enc.board.ambient = "dim"
        assert seen_level(enc, srd, hero.id, Square(4, 0)) == level


def test_walls_block_sight(srd, rin):
    enc, hero, _ = board_fight(srd, rin, [], lay(g1="E1", terrain={"wall": [f"C{r}" for r in range(1, 9)]}))
    assert not can_see(enc, srd, hero.id, "goblin-1")


def test_blinded_sees_nothing(srd, rin):
    enc, hero, _ = board_fight(srd, rin, [], lay(g1="B1"))
    hero.conditions.add("blinded")
    assert not can_see(enc, srd, hero.id, "goblin-1")


def test_seeing_out_of_fog_only_adjacent(srd, rin):
    enc, hero, _ = board_fight(srd, rin, [], lay(g1="B1", g2="C2", terrain={"fog": ["A1"]}))
    assert can_see(enc, srd, hero.id, "goblin-1")
    assert not can_see(enc, srd, hero.id, "goblin-2")


def test_hiding_invisible_ignored_when_asked(srd, rin):
    enc, hero, foes = board_fight(srd, rin, [], lay(g1="E1"))
    foes[0].conditions.add("invisible")
    enc.hide_totals["goblin-1"] = 17
    assert not can_see(enc, srd, hero.id, "goblin-1")
    assert can_see(enc, srd, hero.id, "goblin-1", ignore_hiding=True)
    del enc.hide_totals["goblin-1"]  # truly Invisible, not hiding
    assert not can_see(enc, srd, hero.id, "goblin-1", ignore_hiding=True)
