"""Unique Gifts that are always on, or used with a Bonus Action or for free (Plan 11d, Task 4)."""
import pickle
from dataclasses import replace

import pytest
from helpers import next_turn_of
from trickkit import holder, no_board, on_board

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import apply_damage, apply_hit, death_save, heal
from isekai_dm.combat.sight import can_see
from isekai_dm.gifts.library import find, unique_library
from isekai_dm.gifts.tricks import MOMENTS, all_tricks, gift_dc, trick
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.gift_uses import gift_uses_left

pytestmark = pytest.mark.usefixtures("no_feats")


def test_every_fight_gift_has_its_trick():
    fights = {g.trick for g in unique_library() if g.where == "fight"}
    assert fights == set(all_tricks()) and len(fights) == 70
    assert {t.moment for t in all_tricks().values()} <= set(MOMENTS)
    for g in unique_library():
        if g.where == "fight" and g.when in ("bonus", "free"):
            assert trick(g.trick).run is not None, g.name


def test_the_save_dc(mira):
    assert gift_dc(mira) == 8 + 2 + max((n - 10) // 2 for n in mira.ability_scores.values())


# --- always on ---------------------------------------------------------------------------------------------
def test_cats_landing(srd, mira, lin):
    enc, me, _ = on_board(srd, mira, "Cat's Landing")
    add_condition(me, "prone")
    before = enc.turns[me.id].movement
    assert "Cat's Landing" in enc.stand_up()[0]
    assert "prone" not in me.conditions and enc.turns[me.id].movement == before - 5
    enc, me, _ = on_board(srd, mira, "Cat's Landing", level=3)
    add_condition(me, "prone")
    enc.stand_up()
    assert enc.turns[me.id].movement == before
    enc, me, _ = on_board(srd, mira, "First to the Door")
    add_condition(me, "prone")
    assert "stands up" in enc.stand_up()[0] and enc.turns[me.id].movement == me.speed - me.speed // 2


def test_first_to_the_door(srd, mira):
    plain = from_character(srd, mira).initiative_bonus
    assert from_character(srd, holder(mira, "First to the Door")).initiative_bonus == plain + 2
    assert from_character(srd, holder(mira, "First to the Door", level=5)).initiative_bonus == plain + 4


def test_pocket_candle(srd, mira):
    enc, me, _ = on_board(srd, mira, "Pocket Candle")
    light = next(x for x in enc.lights if x.carrier == me.id)
    assert (light.bright, light.dim) == (10, 0)
    with pytest.raises(ActionError, match="isn't carrying a light"):
        enc.drop_light(srd)


def test_homeward_steel(srd, kaito, goro):
    enc, me, _ = on_board(srd, goro, "Homeward Steel", level=5)
    assert enc._attack_shape(srd, me, "Handaxe", True)[2] == (30, 60)
    assert enc._attack_shape(srd, me, "Nodachi", None)[1] == 5


def test_stubborn_boots(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Stubborn Boots")
    assert "hold" in enc.push(me.id, gobs[0].id, 10) and enc.position(me.id) == "E5"
    assert "pushed" in enc.push(me.id, gobs[0].id, 10)              # the second one works
    enc, me, _ = on_board(srd, mira, "Stubborn Boots", level=3)     # two a fight
    assert add_condition(me, "prone")[0] is False and add_condition(me, "prone")[0] is False
    assert add_condition(me, "prone")[0] is True


def test_tripwire_shadow(srd, mira):
    enc, me, _gobs = on_board(srd, mira, "Tripwire Shadow", g1="F5")
    next_turn_of(enc, "goblin-1")
    before = enc.turns["goblin-1"].movement
    r = enc.move(srd, "G5", confirm=True)
    assert any("Tripwire Shadow" in n for n in r.notes)
    assert enc.turns["goblin-1"].movement == before - 15
    assert enc._trick_left(me, find("Tripwire Shadow")) == 0


def test_steady_pulse(srd, sora):
    enc, me, _ = on_board(srd, sora, "Steady Pulse")
    from isekai_dm.combat.encounter import Concentration
    enc.concentration[me.id] = Concentration(me.id, "bless", "Bless")
    enc.rng = FixedRng([8 - me.save_bonuses["con"], 2, *[3] * 9])
    lines = enc.after_damage(me.id, apply_damage(me, 1, "piercing"))
    assert me.id in enc.concentration and "adds 2" in " ".join([*lines, *enc.gift_notes])
    assert gift_uses_left(me.character) == 1


def test_possums_mercy(srd, mira):
    me = from_character(srd, holder(mira, "Possum's Mercy", level=3))
    apply_damage(me, me.hp, "slashing")
    assert apply_hit(me, [(1, "slashing")], critical=True).death_failures_added == 1
    assert death_save(me, FixedRng([9])).success                    # 9 + 1


def test_weatherwise(srd, mira):
    enc, me, _ = on_board(srd, mira, "Weatherwise")
    assert apply_hit(me, [(6, "fire")]).taken == 3
    assert apply_hit(me, [(2, "cold")]).taken == 2
    assert any("Weatherwise" in n for n in enc.gift_notes) and gift_uses_left(me.character) == 0


def test_nape_prickle(srd, mira):
    enc, me, _gobs = on_board(srd, mira, "Nape Prickle", g1="G5", g2="L12")
    enc.hide_totals["goblin-2"] = 15
    next_turn_of(enc, "goblin-2")
    assert enc._nape_prickle(me) == []
    enc.hide_totals = {"goblin-1": 15}
    assert "something hidden is within 10 ft" in enc._nape_prickle(me)[0]


def test_helping_elbow(srd, mira):
    enc, me, _ = on_board(srd, mira, "Helping Elbow", g1="H5", g2="L5")
    enc.help_attack("goblin-1")
    assert enc.help_marks == {"goblin-1": me.id}
    enc, me, _ = on_board(srd, mira, "Helping Elbow", g1="H5", g2="L5")
    with pytest.raises(ActionError):
        enc.help_attack("goblin-2")


def test_marching_song(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Marching Song", allies=[kaito])
    assert enc.turns[me.id].movement == me.speed + 10
    next_turn_of(enc, "Kaito")
    ally = enc.combatants["Kaito"]
    assert enc.turns["Kaito"].movement == ally.speed + 10
    next_turn_of(enc, me.id)
    assert enc.turns[me.id].movement == me.speed and gift_uses_left(me.character) == 0


# --- Bonus Actions and free ones ------------------------------------------------------------------------------
def test_pocket_gale(srd, mira):
    enc, _, _ = on_board(srd, mira, "Pocket Gale", [2])
    text = enc.use_gift(srd, "goblin-1")
    assert enc.position("goblin-1") == "G5" and "Strength save" in text and "Drawback" in text   # H5 is taken
    enc, _, _ = on_board(srd, mira, "Pocket Gale", [20])
    assert "stands firm" in enc.use_gift(srd, "goblin-1") and enc.position("goblin-1") == "F5"


def test_loose_stones(srd, mira):
    enc, me, _ = on_board(srd, mira, "Loose Stones")
    enc.use_gift(srd, option="E3")
    assert enc.move(srd, "E4").cost == 10
    next_turn_of(enc, me.id)
    assert not enc.zones and not enc.board.rough


def test_loud_heart(srd, mira, kaito):
    enc, _, _ = on_board(srd, mira, "Loud Heart", allies=[kaito])
    with pytest.raises(ActionError, match="isn't Frightened"):
        enc.use_gift(srd, "Kaito")
    add_condition(enc.combatants["Kaito"], "frightened")
    enc.use_gift(srd, "Kaito")
    assert "frightened" not in enc.combatants["Kaito"].conditions


def test_low_sun(srd, mira):
    enc, _, _ = on_board(srd, mira, "Low Sun")
    enc.use_gift(srd, "goblin-1")
    assert enc.move(srd, "C5").moved                                 # no warning: nothing is provoked


def test_changing_places(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Changing Places", allies=[kaito])
    enc.use_gift(srd, "Kaito")
    assert (enc.position(me.id), enc.position("Kaito")) == ("E6", "E5")
    assert enc.turns[me.id].bonus_action


def test_handy_shadow(srd, mira):
    from isekai_dm.combat.sight import torch
    enc, me, _ = on_board(srd, mira, "Handy Shadow")
    enc.lights.append(torch(square=enc.board.square("E3")))
    assert "fetches the torch" in enc.use_gift(srd)
    assert enc.lights[0].carrier == me.id


def test_borrowed_second(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Borrowed Second", allies=[kaito])
    assert enc.order[:2] == [me.id, "Kaito"]
    enc.use_gift(srd, "Kaito")
    while enc.round == 1:
        enc.end_turn()
        enc.start_turn()
    assert enc.order[:2] == ["Kaito", me.id] and enc.current == "Kaito"


def test_paper_double(srd, mira):
    enc, me, _ = on_board(srd, mira, "Paper Double")
    enc.use_gift(srd)
    next_turn_of(enc, "goblin-1")
    hp = me.hp
    a = enc.attack(srd, me.id, "Scimitar")
    assert not a.hit and a.target_id is None and me.hp == hp and any("paper copy" in n for n in a.notes)
    assert enc._paper_double(enc.actor, me, "Scimitar") is None


def test_red_string(srd, mira, kaito):
    enc, _, _ = on_board(srd, mira, "Red String", allies=[kaito], start=["E5", "A12"])
    enc.use_gift(srd, "Kaito")
    assert enc.board.distance_between("Mira", "Kaito") == 5


def test_heavy_shadow(srd, mira):
    enc, _, _ = on_board(srd, mira, "Heavy Shadow", [2])
    enc.use_gift(srd, "goblin-2")
    next_turn_of(enc, "goblin-2")
    with pytest.raises(ActionError, match="can't move"):
        enc.move(srd, "J5")
    next_turn_of(enc, "goblin-2")
    assert enc.move(srd, "J5", confirm=True).moved


def test_nail_rain(srd, mira):
    enc, _, gobs = on_board(srd, mira, "Nail Rain", [4, 5, 2], g1="H6")
    enc.use_gift(srd, option="H5")
    assert (gobs[0].hp, gobs[1].hp) in ((51, 51), (51, 56), (56, 51))


def test_kindled_blade(srd, mira, kaito):
    enc, me, _gobs = on_board(srd, mira, "Kindled Blade", allies=[kaito], g1="F6")
    enc.use_gift(srd, "Kaito")
    next_turn_of(enc, "Kaito")
    enc.rng = FixedRng([15] + [3] * 20)
    a = enc.attack(srd, "goblin-1", "Katana")
    assert a.hit and ("Kindled Blade", 3, "fire") in a.extra
    assert enc._lasting("kindled-blade", me.id)["hits"] == 1


def test_frost_print(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Frost Print", g1="G5", g2="L12")
    enc.use_gift(srd)
    enc.move(srd, "C5", confirm=True)
    icy = {str(sq) for z in enc.zones for sq in z.squares}
    assert len(icy) == 2 and "E5" in icy
    next_turn_of(enc, "goblin-1")
    enc.rng = FixedRng([1] + [3] * 9)
    r = enc.move(srd, "E5", confirm=True)
    assert "prone" in gobs[0].conditions and enc.position("goblin-1") == "E5" and any("slips" in n for n in r.notes)
    next_turn_of(enc, me.id)
    assert not enc.zones


def test_long_arm(srd, mira):
    enc, _, _ = on_board(srd, mira, "Long Arm", g1="G5", g2="L12")
    with pytest.raises(ActionError, match="reaches 5 ft"):
        enc.attack(srd, "goblin-1", "Katana")
    enc.use_gift(srd)
    enc.attack(srd, "goblin-1", "Katana")
    enc.end_turn()
    assert not enc.lasting_gifts


def test_bramble_pelt(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Bramble Pelt")
    enc.use_gift(srd)
    for _ in range(4):
        next_turn_of(enc, me.id)
    assert gobs[0].hp == 60 - 3 * 3 and gobs[1].hp == 60


def test_wall_walker(srd, mira):
    enc, _me, _ = on_board(srd, mira, "Wall Walker", g1="F5", g2="L12", terrain={"wall": ["G4", "G5", "G6"]})
    enc.use_gift(srd)
    r = enc.move(srd, "H5")
    assert r.moved and r.cost == 15
    with pytest.raises(ActionError, match="is a wall"):
        enc.move(srd, "G5")


def test_statue_breath(srd, mira):
    enc, me, _ = on_board(srd, mira, "Statue Breath")
    enc.use_gift(srd)
    assert apply_hit(me, [(8, "slashing")]).taken == 4
    with pytest.raises(ActionError, match="statue"):
        enc.attack(srd, "goblin-1", "Katana")
    with pytest.raises(ActionError, match="can't move"):
        enc.move(srd, "D5")
    next_turn_of(enc, me.id)
    assert enc.turns[me.id].movement and apply_hit(me, [(2, "slashing")]).taken == 2
    enc, me, _ = on_board(srd, mira, "Statue Breath")
    enc.move(srd, "E4", confirm=True)
    with pytest.raises(ActionError, match="before anything else"):
        enc.use_gift(srd)


def test_stillwater_hush(srd, mira):
    enc, me, _ = on_board(srd, mira, "Stillwater Hush")
    enc.use_gift(srd)
    assert not enc.may_react("goblin-1") and not enc.may_react(me.id)
    assert enc.move(srd, "D5").moved                                # no Opportunity Attack
    with pytest.raises(ActionError, match="Stillwater Hush"):
        enc.use("reaction", "goblin-1")


def test_spare_moment(srd, mira):
    enc, me, _ = on_board(srd, mira, "Spare Moment")
    with pytest.raises(ActionError, match="still has a Bonus Action"):
        enc.use_gift(srd)
    enc.use("bonus_action")
    hp = me.hp
    enc.use_gift(srd)
    assert enc.turns[me.id].bonus_action and me.hp < hp


def test_answering_steel(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Answering Steel")
    enc.use_gift(srd)
    next_turn_of(enc, "goblin-1")
    enc.rng = FixedRng([1, 5] + [3] * 9)
    a = enc.attack(srd, me.id, "Scimitar")
    assert not a.hit and gobs[0].hp < 60
    hp = gobs[0].hp
    enc.turns["goblin-1"].action = True
    enc.rng = FixedRng([1] + [3] * 9)
    enc.attack(srd, me.id, "Scimitar")
    assert gobs[0].hp == hp                                          # once each


def test_blade_orchard(srd, mira):
    enc, _, gobs = on_board(srd, mira, "Blade Orchard")
    enc.use_gift(srd)
    enc.rng = FixedRng([4] + [3] * 9)
    enc.end_turn()
    assert gobs[0].hp == 56 and any("floating blade" in n for n in enc.end_turn_notes)


def test_gate_step(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Gate Step", allies=[kaito])
    enc.use_gift(srd, "Kaito", option="K10")
    assert enc.position(me.id) == "K10" and enc.board.distance_between(me.id, "Kaito") == 5
    assert "poisoned" in me.conditions


def test_storms_ledger(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Storm's Ledger")
    me.hp = me.max_hp = 90
    with pytest.raises(ActionError, match="no charges"):
        enc.use_gift(srd, "goblin-1")
    for _ in range(2):
        next_turn_of(enc, "goblin-1")
        enc.rng = FixedRng([19] + [3] * 9)
        enc.attack(srd, me.id, "Scimitar")
    next_turn_of(enc, me.id)
    assert enc.charges[me.id] == 2
    enc.rng = FixedRng([8, 6, 1, 1] + [3] * 9)
    enc.use_gift(srd, "goblin-1")
    assert (gobs[0].hp, gobs[1].hp) == (46, 46) and enc.charges[me.id] == 0


def test_giants_minute(srd, mira):
    enc, _me, _ = on_board(srd, mira, "Giant's Minute")
    enc.use_gift(srd)
    enc.rng = FixedRng([15] + [3] * 9)
    assert ("Giant's Minute", 3, "slashing") in enc.attack(srd, "goblin-1", "Katana").extra


def test_pyre_oath(srd, mira):
    enc, me, _gobs = on_board(srd, mira, "Pyre Oath", g2="E4")
    enc.use_gift(srd, "goblin-1")
    enc.rng = FixedRng([15] + [3] * 9)
    assert ("Pyre Oath", 3, "fire") in enc.attack(srd, "goblin-1", "Katana").extra
    enc.turns[me.id].action = True
    enc.rng = FixedRng([15] + [3] * 9)
    full = 3 + 3
    a = enc.attack(srd, "goblin-2", "Katana")
    assert a.hit and a.damage.taken == full // 2


def test_rewound_step(srd, mira):
    enc, me, _ = on_board(srd, mira, "Rewound Step", g1="L1", g2="L12")
    enc.use_gift(srd)
    enc.move(srd, "B5")
    add_condition(me, "prone")
    enc.end_turn()
    assert enc.position(me.id) == "E5" and "prone" not in me.conditions
    assert "poisoned" in me.conditions                               # its own price stays


def test_captains_breath(srd, mira, kaito):
    enc, _, gobs = on_board(srd, mira, "Captain's Breath", [15], allies=[kaito], g1="F6")
    assert "Kaito attacks" in enc.use_gift(srd, "Kaito")
    assert gobs[0].hp < 60 and not enc.turns["Kaito"].reaction
    enc, _me, gobs = on_board(srd, mira, "Captain's Breath", allies=[kaito], g1="L1", g2="L12", start=["A1", "A2"])
    enc.combatants["Kaito"].character = replace(enc.combatants["Kaito"].character, weapons=("Katana",))
    with pytest.raises(ActionError, match="no foe in reach"):
        enc.use_gift(srd, "Kaito")


def test_living_wall(srd, mira, kaito):
    enc, me, gobs = on_board(srd, mira, "Living Wall", allies=[kaito])
    enc.use_gift(srd)
    assert "can't be moved" in enc.push(me.id, "goblin-1", 10)
    assert enc._cover(gobs[1], enc.combatants["Kaito"]).level == "half"
    assert enc._cover(gobs[0], me).level == "none"


def test_black_tide(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Black Tide", allies=[kaito])
    enc.use_gift(srd, option="E5")
    assert can_see(enc, srd, me.id, "goblin-1") and not can_see(enc, srd, "goblin-1", me.id)
    for _ in range(10):
        next_turn_of(enc, me.id)
    assert not enc.zones


def test_hearts_exchange_never_goes_below_one(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "Heart's Exchange", allies=[kaito])
    ally = enc.combatants["Kaito"]
    ally.hp, ally.max_hp = 1, 99
    had = me.hp
    enc.use_gift(srd, "Kaito", amount=500)
    assert me.hp == 1 and ally.hp == had
    assert "necrotic" in me.vulnerabilities


def test_green_hour_stops_after_three_rounds(srd, mira, kaito):
    enc, _me, _ = on_board(srd, mira, "Green Hour", allies=[kaito])
    ally = enc.combatants["Kaito"]
    ally.max_hp, ally.hp = 100, 10
    enc.use_gift(srd)
    for _ in range(5):
        next_turn_of(enc, "Kaito")
    assert ally.hp == 10 + 3 * 6


def test_stopped_clock(srd, mira, rin):
    enc, me, _ = on_board(srd, mira, "Stopped Clock")
    enc.use_gift(srd)
    assert enc.end_turn() == me.id
    enc.start_turn()
    assert enc.turns[me.id].action and enc.turns[me.id].movement
    with pytest.raises(ActionError, match="clock has stopped"):
        enc.attack(srd, "goblin-1", "Katana")
    enc.dash()
    assert enc.end_turn() != me.id


def test_falling_star(srd, mira):
    enc, _me, gobs = on_board(srd, mira, "Falling Star", g1="H5", g2="H6")
    enc.use_gift(srd, option="H5")
    while enc.current != "goblin-2":
        enc.end_turn()
        enc.start_turn()
    assert gobs[0].hp == 60
    enc.end_turn()
    enc.rng = FixedRng([4] * 3 + [1, 1] + [3] * 9)
    assert any("star lands" in n for n in enc.start_turn())
    assert gobs[0].hp == 60 - 12 and gobs[1].hp == 60 - 12


def test_rising_shadow(srd, mira):
    enc, _me, gobs = on_board(srd, mira, "Rising Shadow")
    enc.use_gift(srd)
    enc.rng = FixedRng([15, 5, 15, 5] + [3] * 9)
    a = enc.attack(srd, "goblin-1", "Katana")
    assert any("Rising Shadow" in n for n in a.notes)
    assert gobs[0].hp == 60 - a.damage.taken - a.damage.taken // 2


def test_struck_from_the_book(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Struck from the Book")
    enc.use_gift(srd, option="slashing")
    assert apply_hit(me, [(9, "slashing"), (2, "fire")]).taken == 2
    assert apply_hit(gobs[0], [(9, "slashing")]).taken == 0
    next_turn_of(enc, me.id)
    assert apply_hit(gobs[0], [(9, "slashing")]).taken == 9


def test_all_eyes(srd, mira, kaito):
    enc, me, _ = on_board(srd, mira, "All Eyes", [1, 20], allies=[kaito], g1="F6")
    enc.use_gift(srd)
    assert enc.drawn_to("goblin-1") == me.id and enc.drawn_to("goblin-2") is None
    next_turn_of(enc, "goblin-1")
    with pytest.raises(ActionError, match="can attack only Mira"):
        enc.attack(srd, "Kaito", "Scimitar")
    assert apply_hit(me, [(4, "slashing")]).taken == 2


# --- refusals ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", [g.name for g in unique_library() if g.where == "fight" and trick(g.trick).run
                                  and (trick(g.trick).target or trick(g.trick).square == "needed")])
def test_no_legal_target_costs_nothing(srd, mira, kaito, name):
    enc, me, _ = on_board(srd, mira, name, allies=[kaito], start=["A1", "L12"], g1="L1", g2="A12")
    left = enc._trick_left(me, find(name))
    apply_damage(enc.combatants["Kaito"], 1, "cold")
    for target, option in ((None, None), ("goblin-1", "Z9"), (me.id, "Z9"), ("nobody", "Z9")):
        if name in ("Pyre Oath",) and target == "goblin-1":
            continue
        with pytest.raises(ActionError):
            enc.use_gift(srd, target, option=option)
    assert enc._trick_left(me, find(name)) == left and enc.turns[me.id].bonus_action
    assert "poisoned" not in me.conditions and me.exhaustion == 0


def test_a_used_up_gift_refuses(srd, mira):
    enc, me, _ = no_board(srd, mira, "Paper Double")
    enc.use_gift(srd)
    enc.turns[me.id].bonus_action = True
    with pytest.raises(ActionError, match="no uses left until a Long Rest"):
        enc.use_gift(srd)


@pytest.mark.parametrize("name", ["Loose Stones", "Changing Places", "Red String", "Nail Rain", "Frost Print",
                                  "Wall Walker", "Gate Step", "Black Tide", "Falling Star"])
def test_without_a_board_they_say_so(srd, mira, kaito, name):
    enc, _, _ = no_board(srd, mira, name, allies=[kaito])
    with pytest.raises(ActionError, match="needs a battle board"):
        enc.use_gift(srd, "Kaito", option="E5")


def test_an_ally_can_refuse(srd, mira, kaito):
    enc, _, _ = on_board(srd, mira, "Changing Places", allies=[kaito])
    enc.auto_reactions = {"Mira": [], "Kaito": ["allies-gifts"]}
    with pytest.raises(ActionError, match="switched Allies' Gifts off"):
        enc.use_gift(srd, "Kaito")


# --- saves of older fights ------------------------------------------------------------------------------------------
def test_an_older_fight_still_loads(srd, mira):
    enc, me, _ = on_board(srd, mira, "Paper Double")
    from isekai_dm.combat.encounter import TRICK_STATE
    for name in (*TRICK_STATE, "again", "answered", "striker", "marched"):
        del enc.__dict__[name]
    del me.__dict__["fight"], me.__dict__["last_d20"], enc.board.__dict__["rough"]
    again = pickle.loads(pickle.dumps(enc))
    assert again.combatants[me.id].fight is again
    again.use_gift(srd)
    next_turn_of(again, me.id)


def test_a_fight_saved_mid_gift_goes_on(srd, mira):
    enc, _me, _ = on_board(srd, mira, "Heavy Shadow", [2])
    enc.use_gift(srd, "goblin-1")
    enc = pickle.loads(pickle.dumps(enc))
    next_turn_of(enc, "goblin-1")
    next_turn_of(enc, "goblin-1")
    assert not enc.lasting_gifts and enc.combatants["goblin-1"].effects == set()


def test_healing_wakes_but_leaves_them_prone(srd, mira):
    enc, me, _ = on_board(srd, mira, "Stubborn Boots")
    apply_damage(me, me.hp, "slashing")
    heal(me, 3)
    assert "prone" in me.conditions and enc.stand_up()


# --- through /ability and /turn ---------------------------------------------------------------------------------------
def _checked(enc, srd, me, step, before=()):
    from isekai_dm.combat.abilities import check_ability
    return check_ability(enc, srd, me, {"kind": "ability", **step}, lambda t: t, list(before))


def test_the_ability_card_lists_used_gifts_only(srd, mira):
    from isekai_dm.combat.abilities import abilities_for
    names = {g.name: g for g in unique_library() if g.where == "fight"}
    for name, g in names.items():
        _enc, me, _ = on_board(srd, mira, name)
        listed = [a for a in abilities_for(srd, me.character) if a.key == "gift"]
        t = trick(g.trick)
        assert bool(listed) == bool(t.run or t.next_attack), name
        for a in listed:
            assert a.line and "{" not in a.line


def test_every_used_gift_can_be_asked_for_by_name(srd, mira, kaito):
    for g in unique_library():
        if g.where != "fight" or trick(g.trick).run is None or g.when not in ("bonus", "free"):
            continue
        enc, me, _ = on_board(srd, mira, g.name, allies=[kaito])
        t = trick(g.trick)
        step = {"name": g.name}
        if t.target:
            step["target"] = "Kaito" if t.target != "foe" else "goblin-1"
        if t.square:
            step["option"] = "E4"
        if t.options and t.option_needed:
            step["option"] = t.options[0]
        s = _checked(enc, srd, me, step)
        assert s["name"] == "gift", g.name


def test_always_on_and_story_gifts_get_a_plain_answer(srd, mira):
    story = next(g for g in unique_library() if g.where == "story")
    enc, me, _ = on_board(srd, mira, story.name)
    with pytest.raises(ActionError, match="story"):
        _checked(enc, srd, me, {"name": "gift"})
    enc, me, _ = on_board(srd, mira, "Cat's Landing")
    with pytest.raises(ActionError, match="always on"):
        _checked(enc, srd, me, {"name": "gift"})
    enc, me, _ = on_board(srd, mira, "Not Yet")
    with pytest.raises(ActionError, match="by itself"):
        _checked(enc, srd, me, {"name": "gift"})


def test_a_shove_says_so_when_boots_hold(srd, mira, lin):
    enc, _, _ = on_board(srd, lin, "Paper Double", [15, 3, 1], allies=[holder(mira, "Stubborn Boots")])
    foe = enc.combatants["Mira"]
    foe.side = "enemy"
    lines = " ".join(enc.shove(srd, "Mira", "prone"))
    assert "prone" not in foe.conditions and "falls Prone" not in lines and "hold" in lines


def test_green_hour_does_not_raise_the_fallen(srd, mira, kaito):
    enc, _me, _ = on_board(srd, mira, "Green Hour", allies=[kaito])
    enc.use_gift(srd)
    ally = enc.combatants["Kaito"]
    ally.hp = 0
    ally.conditions.add("unconscious")
    next_turn_of(enc, "Kaito")
    assert ally.hp == 0


def test_pyre_oath_ends_when_its_foe_falls(srd, mira):
    enc, _me, gobs = on_board(srd, mira, "Pyre Oath", g2="E4")
    enc.use_gift(srd, "goblin-1")
    apply_damage(gobs[0], gobs[0].hp, "fire")
    enc.rng = FixedRng([15] + [3] * 9)
    assert enc.attack(srd, "goblin-2", "Katana").damage.taken == 3 + 3


def test_blade_orchard_lasts_three_rounds(srd, mira):
    enc, me, gobs = on_board(srd, mira, "Blade Orchard")
    enc.use_gift(srd)
    for _ in range(5):
        next_turn_of(enc, me.id)
    assert gobs[0].hp == 60 - 3 * 3
