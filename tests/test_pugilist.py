"""The Pugilist in a fight and out of it, levels 1 to 5, and four subclasses (Plan 11b)."""
import pickle
import random
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import ability, attack, fight_with, play

from isekai_dm.ai.checks import resolve_check
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for
from isekai_dm.combat.combatant import combatant_save, from_character
from isekai_dm.combat.conditions import add_condition, d20_penalty, effective_speed
from isekai_dm.combat.hp import apply_hit
from isekai_dm.combat.reactions import reactions_of
from isekai_dm.rules.derived import armor_class, skill_bonus
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import max_uses, swagger_streak, uses_left
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.resolve import ability_check
from isekai_dm.rules.rest import long_rest, short_rest

FISTS = "Unarmed Strike"
LINE = {"size": [8, 8], "terrain": {}, "party_start": ["B4"], "light": "bright",
        "positions": {"goblin-1": "C4", "goblin-2": "G7"}}


def swing(enc, srd, weapon=FISTS, target="goblin-1", **kw):
    where = {"within_5ft": True, "ranged": False} if enc.board is None else {}
    return enc.attack(srd, target, weapon, **where, **kw)


def ring(srd, ch, rolls, **kw):
    enc, me, foes = fight(srd, ch, rolls, **kw)
    for f in foes:
        f.hp = f.max_hp = 200
    return enc, me, foes


def left(srd, me, key="moxie"):
    return uses_left(srd, me.character)[key]


def automatic(enc, me, off=()):
    enc.auto_reactions = {me.id: list(off)}


def hurt(enc, c, amount, kind="slashing"):
    return "\n".join(enc.after_damage(c.id, apply_hit(c, [(amount, kind)])))


# --- level 1 ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("weapon", [FISTS, "Club", "Handaxe", "Improvised Weapon"])
def test_the_fist_die(srd, rocco1, weapon):
    enc, _, _ = ring(srd, rocco1, [15, 8])
    assert swing(enc, srd, weapon).damage.taken == 8 + 2


def test_a_better_die_stays(srd, rocco1):
    enc, _, _ = ring(srd, replace(rocco1, weapons=("greatclub",)), [15, 8])
    assert swing(enc, srd, "greatclub").damage.taken == 10


@pytest.mark.parametrize("change, weapon, die", [
    ({"weapons": ("longsword",)}, "longsword", 8), ({"shield": True}, "Club", 4), ({"armor": "scale-mail"}, "Club", 4)])
def test_no_fist_die(srd, rocco1, change, weapon, die):
    enc, _, _ = ring(srd, replace(rocco1, **change), [15, die])
    assert swing(enc, srd, weapon).damage.taken == die + 2          # a FixedRng refuses more than the die's sides
    enc, me, _ = ring(srd, replace(rocco1, **change), [15, die])
    if weapon != "longsword":
        with pytest.raises(ActionError, match="Shield"):
            enc.bonus_punch(srd, "goblin-1")
        assert enc.turns[me.id].bonus_action


def test_iron_chin(srd, rocco1):
    assert armor_class(srd, rocco1) == 12 + 3
    assert armor_class(srd, replace(rocco1, armor="leather-armor")) == 15
    strong = {**rocco1.ability_scores, "dex": 18, "con": 10}
    assert armor_class(srd, replace(rocco1, armor="studded-leather-armor", ability_scores=strong)) == 16
    assert armor_class(srd, replace(rocco1, shield=True)) == 10 + 1 + 2


def test_the_bonus_punch(srd, rocco1):
    enc, me, _ = ring(srd, rocco1, [15, 5, 15, 6])
    swing(enc, srd, "Club")
    assert enc.bonus_punch(srd, "goblin-1").damage.taken == 8 and not enc.turns[me.id].bonus_action
    enc, _, _ = ring(srd, replace(rocco1, weapons=("longsword",)), [15, 5])
    swing(enc, srd, "longsword")
    with pytest.raises(ActionError, match="simple melee"):
        enc.bonus_punch(srd, "goblin-1")


def test_improvised_weapons_sap(srd, rocco1, fighter1):
    enc, _, foes = ring(srd, rocco1, [15, 5])
    assert any("Sap" in n for n in swing(enc, srd, "Improvised Weapon").notes) and "sapped" in foes[0].effects
    enc, _, foes = ring(srd, fighter1, [19, 4, 4])
    assert not any("Sap" in n for n in swing(enc, srd, "Improvised Weapon").notes)


def test_grabbing_whatever_is_at_hand_in_a_plan(rocco1):
    _, f, _ = fight_with(rocco1)
    assert "Improvised Weapon" in play(f, attack(weapon="improvised weapon"), ability("bonus-punch"), ac=1)


# --- level 2: Moxie ---------------------------------------------------------------------------------------
def test_moxie_comes_back_on_any_rest(srd, rocco):
    ch = rocco(2)
    assert max_uses(srd, ch)["moxie"] == 2 and max_uses(srd, rocco(4))["moxie"] == 3
    spent = replace(ch, resources_spent={"moxie": 2, "bloodied-but-unbowed": 1, "swagger-streak": 1})
    rested = short_rest(srd, spent, 0, random.Random(1)).character
    assert not rested.resources_spent
    assert short_rest(srd, replace(spent, temp_hp=9), 0, random.Random(1)).character.temp_hp == 0


def test_brace_up(srd, rocco):
    enc, me, _ = ring(srd, rocco(2), [5])
    enc.brace_up(srd)
    assert me.temp_hp == 5 + 2 + 3 and left(srd, me) == 1 and not enc.turns[me.id].bonus_action
    enc, me, _ = ring(srd, rocco(2), [5])
    me.temp_hp = 30
    enc.brace_up(srd)
    assert me.temp_hp == 30                                        # the higher amount stays


def test_one_two_punch(srd, rocco):
    enc, me, _ = ring(srd, rocco(2), [15, 5, 2])
    a, b = enc.one_two_punch(srd, ["goblin-1"])
    assert a.hit and not b.hit and left(srd, me) == 1 and enc.turns[me.id].action


def test_stick_and_move(srd, rocco):
    enc, me, _ = ring(srd, rocco(2), [2, 2])
    feet = enc.turns[me.id].movement
    enc.stick_and_move(srd, "goblin-1", "dash")
    assert enc.turns[me.id].movement == 2 * feet and not enc.turns[me.id].disengaged
    enc.turns[me.id].bonus_action = True
    enc.stick_and_move(srd, "goblin-1", "disengage")
    assert enc.turns[me.id].disengaged and left(srd, me) == 0


@pytest.mark.parametrize("act", ["brace_up", "one_two_punch", "stick_and_move"])
def test_no_moxie_no_move(srd, rocco, act):
    enc, me, _ = ring(srd, replace(rocco(2), resources_spent={"moxie": 2}), [])
    args = {"brace_up": (), "one_two_punch": (["goblin-1"],), "stick_and_move": ("goblin-1", "dash")}[act]
    with pytest.raises(ActionError, match="no Moxie"):
        getattr(enc, act)(srd, *args)
    assert enc.turns[me.id].bonus_action


def test_level_one_has_no_moxie(srd, rocco1):
    enc, _, _ = ring(srd, rocco1, [])
    with pytest.raises(ActionError, match="doesn't have"):
        enc.brace_up(srd)


# --- Bloodied But Unbowed ------------------------------------------------------------------------------------
def test_unbowed_when_out_of_moxie(srd, rocco):
    enc, me, _ = ring(srd, replace(rocco(2), resources_spent={"moxie": 2}), [])
    automatic(enc, me)
    assert "Bloodied But Unbowed" in hurt(enc, me, 1)
    assert left(srd, me) == 2 and me.temp_hp == 0 and not enc.turns[me.id].reaction
    assert (me.id, "bloodied-but-unbowed") in enc.reacted


def test_unbowed_when_bloodied(srd, rocco):
    enc, me, _ = ring(srd, rocco(2), [])
    automatic(enc, me)
    assert "Unbowed" not in hurt(enc, me, 1)                       # full Moxie, barely scratched
    hurt(enc, me, me.hp - me.max_hp // 2)
    assert me.temp_hp == 8 and left(srd, me, "bloodied-but-unbowed") == 0
    enc.turns[me.id].reaction = True
    me.temp_hp = 0
    assert "Unbowed" not in hurt(enc, me, 1)                       # once per rest


def test_unbowed_never_at_zero_or_without_a_reaction(srd, rocco):
    enc, me, _ = ring(srd, rocco(2), [])
    automatic(enc, me)
    hurt(enc, me, me.hp)
    assert me.hp == 0 and me.temp_hp == 0 and left(srd, me, "bloodied-but-unbowed") == 1
    for change in ("reaction", "off", "stunned"):
        enc, me, _ = ring(srd, rocco(2), [])
        automatic(enc, me, off=("bloodied-but-unbowed",) if change == "off" else ())
        if change == "reaction":
            enc.turns[me.id].reaction = False
        if change == "stunned":
            add_condition(me, "stunned")
        hurt(enc, me, me.max_hp - 2)
        assert me.temp_hp == 0


# --- Swagger Streak --------------------------------------------------------------------------------------------
def failed(srd, ch, ability_name="cha", dc=15, roll=5):
    return ability_check(srd, ch, ability_name, dc=dc, rng=FixedRng([roll]))


def test_swagger_turns_a_failure(srd, rocco):
    ch = rocco(2)
    r, after = swagger_streak(srd, ch, failed(srd, ch, dc=12), FixedRng([8]))
    assert r.success and uses_left(srd, after)["moxie"] == 1 and uses_left(srd, after)["swagger-streak"] == 1


def test_swagger_gives_the_point_back_and_is_spent(srd, rocco):
    ch = rocco(2)
    r, after = swagger_streak(srd, ch, failed(srd, ch), FixedRng([1]))
    assert not r.success and uses_left(srd, after)["moxie"] == 2 and uses_left(srd, after)["swagger-streak"] == 0
    with pytest.raises(ActionError, match="rest"):
        swagger_streak(srd, after, failed(srd, after), FixedRng([1]))


def test_what_swagger_cant_do(srd, rocco):
    ch = rocco(2)
    for ability_name in ("int", "wis"):
        with pytest.raises(ActionError, match="Strength, Dexterity, Constitution or Charisma"):
            swagger_streak(srd, ch, failed(srd, ch, ability_name), FixedRng([8]))
    with pytest.raises(ActionError, match="failed"):
        swagger_streak(srd, ch, failed(srd, ch, dc=5, roll=19), FixedRng([8]))
    with pytest.raises(ActionError, match="Moxie"):
        broke = replace(ch, resources_spent={"moxie": 2})
        swagger_streak(srd, broke, failed(srd, broke), FixedRng([8]))


def test_swagger_fires_in_a_fight(srd, rocco):
    for off, rolls in (((), [8, 8]), (("swagger-streak",), [8])):
        enc, me, _ = ring(srd, rocco(2), rolls)
        automatic(enc, me, off)
        r = enc.hide(srd, concealed=True)
        assert r.success == (not off) and left(srd, me) == (2 if off else 1)
        assert any("Swagger" in n for n in r.notes) == (not off)


def test_swagger_fires_in_the_story(srd, rocco):
    ch = rocco(2)
    call = {"character": "Rocco", "kind": "check", "ability": "cha", "skill": None, "dc": 12, "reason": "bluff"}
    out = resolve_check(srd, {"rocco": (ch, True)}, call, FixedRng([5, 8]))
    assert out.check.success and "Swagger Streak" in out.line and uses_left(srd, out.character)["moxie"] == 1
    out = resolve_check(srd, {"rocco": (ch, True)}, call, FixedRng([5]), quiet=frozenset({"rocco"}))
    assert not out.check.success and out.character == ch
    out = resolve_check(srd, {"rocco": (ch, True)}, {**call, "dc": 25}, FixedRng([5]))
    assert out.character == ch                                      # it couldn't have helped


# --- level 3: Heavy Hitter ------------------------------------------------------------------------------------
def test_a_punch_that_grabs_or_shoves(srd, rocco):
    enc, me, foes = ring(srd, rocco(3), [15, 5, 1, 15, 5, 1, 2])
    a = swing(enc, srd, then=("grapple",))
    assert a.damage.taken == 7 and me.grappling == "goblin-1"
    enc.turns[me.id].action = True
    swing(enc, srd, then=("prone",))
    assert "prone" in foes[0].conditions
    enc.turns[me.id].action = True
    foes[0].conditions.discard("prone")
    enc.rng = FixedRng([2])
    swing(enc, srd, then=("prone",))
    assert "prone" not in foes[0].conditions                         # a miss does neither


def test_heavy_hitter_in_a_plan(rocco):
    _, f, me = fight_with(rocco(3))
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    foe.save_bonuses.update(str=-30, dex=-30)
    text = play(f, ability("heavy-hitter", option="grapple"), attack(weapon=FISTS),
                ability("one-two-punch", option="prone"), ac=-20)
    assert me.grappling == foe.id and "prone" in foe.conditions and text.count("falls Prone") == 1


def test_a_bonus_punch_option_needs_heavy_hitter(srd, rocco):
    assert not next(a for a in abilities_for(srd, rocco(2)) if a.key == "one-two-punch").options
    enc, _, _ = ring(srd, rocco(2), [])
    with pytest.raises(ActionError, match="can't grab"):
        enc.one_two_punch(srd, ["goblin-1"], then="grapple")


# --- level 4: Dig Deep -----------------------------------------------------------------------------------------
def test_dig_deep(srd, rocco):
    ch = replace(rocco(4), exhaustion=2)
    enc, me, _ = ring(srd, ch, [])
    enc.start_turn()
    assert d20_penalty(me) == -4 and effective_speed(me, 30) == 20
    enc.dig_deep(srd)
    assert {"bludgeoning", "piercing", "slashing"} <= me.resistances
    assert d20_penalty(me) == 0 and effective_speed(me, 30) == 30 and enc.turns[me.id].movement == 30
    assert left(srd, me, "dig-deep") == 0
    with pytest.raises(ActionError, match="already"):
        enc.dig_deep(srd)


def test_digging_deeper_costs_exhaustion(srd, rocco):
    ch = replace(rocco(4), resources_spent={"dig-deep": 1})
    enc, me, _ = ring(srd, ch, [])
    with pytest.raises(ActionError, match="exhaustion"):
        enc.dig_deep(srd)
    enc.dig_deep(srd, tired=True)
    assert me.exhaustion == 1 and "slashing" in me.resistances
    enc, me, _ = ring(srd, replace(ch, exhaustion=5), [])
    with pytest.raises(ActionError, match="too exhausted"):
        enc.dig_deep(srd, tired=True)
    assert me.exhaustion == 5 and enc.turns[me.id].bonus_action
    assert long_rest(ch).character.resources_spent == {}
    assert short_rest(srd, ch, 0, random.Random(1)).character.resources_spent == {"dig-deep": 1}


def test_dig_deep_in_a_plan(rocco):
    _, f, me = fight_with(replace(rocco(4), resources_spent={"dig-deep": 1}))
    assert "digs deep" in play(f, ability("dig-deep", option="exhaustion")) and me.exhaustion == 1


# --- level 5 ------------------------------------------------------------------------------------------------------
def test_two_attacks_and_two_more(srd, rocco):
    enc, me, _ = ring(srd, rocco(5), [2, 2, 2, 2])
    swing(enc, srd)
    swing(enc, srd)
    assert len(enc.one_two_punch(srd, ["goblin-1"])) == 2
    with pytest.raises(ActionError):
        swing(enc, srd)
    assert left(srd, me) == 2


def test_haymaker(srd, rocco):
    enc, me, _ = ring(srd, rocco(5), [15, 2])
    a = swing(enc, srd, haymaker=True)
    assert a.damage.taken == 10 + 2 and left(srd, me) == 3 and any("Haymaker" in n for n in a.notes)
    assert not swing(enc, srd, haymaker=True).hit and left(srd, me) == 2


def test_a_critical_haymaker(srd, rocco):
    enc, _, _ = ring(srd, rocco(5), [20])
    assert swing(enc, srd, haymaker=True).damage.taken == 20 + 2


def test_haymaker_never_makes_moxie(srd, rocco):
    enc, me, _ = ring(srd, replace(rocco(5), resources_spent={"moxie": 2}), [15])
    swing(enc, srd, haymaker=True)
    assert left(srd, me) == 1
    enc, me, _ = ring(srd, replace(rocco(5), resources_spent={"moxie": 3}), [])
    with pytest.raises(ActionError, match="no Moxie"):
        swing(enc, srd, haymaker=True)
    assert enc.turns[me.id].action
    enc, me, _ = ring(srd, replace(rocco(5), weapons=("longsword",)), [])
    with pytest.raises(ActionError, match="simple melee"):
        swing(enc, srd, "longsword", haymaker=True)
    assert left(srd, me) == 3


def test_haymaker_in_a_plan(rocco):
    _, f, _ = fight_with(rocco(5))
    text = play(f, ability("haymaker"), attack(weapon=FISTS), ac=-20)
    mine = text.split("⚔️ Goblin")[0]                               # before anyone he might counter
    assert text.count("Haymaker") == 1 and mine.count("⚔️ Rocco attacks") == 2
    assert "haymaker" in f.used["Rocco"]


# --- Sweet Science --------------------------------------------------------------------------------------------------
def test_knockout_artist(srd, rocco):
    enc, _, _ = ring(srd, rocco(3), [19, 1, 1, 19, 1])
    assert swing(enc, srd).critical
    enc.turns["Rocco"].action = True
    assert not swing(enc, srd, "Club").critical


def countering(srd, rocco, rolls, **kw):
    enc, me, foes = ring(srd, rocco(3), rolls)
    foes[0].ac = 10
    enc.end_turn()
    enc.start_turn()
    return enc, me, foes


def test_cross_counter_strikes_back(srd, rocco):
    enc, me, foes = countering(srd, rocco, [18, 3, 5, 15, 6])        # the hit, its damage, the counter, my punch
    a = enc.attack(srd, me.id, "Scimitar", within_5ft=True, ranged=False, cross_counter=True)
    assert a.damage.taken == 0 and foes[0].hp == 200 - 8 and left(srd, me) == 1
    assert not enc.turns[me.id].reaction and "strikes back" in " ".join(a.notes)


def test_cross_counter_only_softens_a_big_blow(srd, rocco):
    enc, me, foes = countering(srd, rocco, [20, 6, 6, 1])
    a = enc.attack(srd, me.id, "Scimitar", within_5ft=True, ranged=False, cross_counter=True)
    assert a.damage.taken == 6 + 6 + 2 - (1 + 2 + 3) and foes[0].hp == 200


def test_cross_counter_keeps_the_point_on_a_miss_or_an_arrow(srd, rocco):
    enc, me, _ = countering(srd, rocco, [2, 18, 3])
    enc.attack(srd, me.id, "Scimitar", within_5ft=True, ranged=False, cross_counter=True)
    enc.turns["goblin-1"].action = True
    a = enc.attack(srd, me.id, "Shortbow", within_5ft=False, ranged=True, cross_counter=True)
    assert a.damage.taken and left(srd, me) == 2 and enc.turns[me.id].reaction


def test_cross_counter_fires_by_itself(srd, rocco):
    from isekai_dm.combat.reactions import reactions_for
    enc, me, foes = countering(srd, rocco, [])
    automatic(enc, me)
    assert reactions_for(enc, srd, foes[0], me)[0] == {"cross_counter": True}
    assert reactions_for(enc, srd, foes[0], me, ranged=True)[0] == {}
    automatic(enc, me, off=("cross-counter",))
    assert reactions_for(enc, srd, foes[0], me)[0] == {}
    automatic(enc, me)
    me.character = replace(me.character, resources_spent={"moxie": 2})
    assert reactions_for(enc, srd, foes[0], me)[0] == {}


# --- Squared Circle ----------------------------------------------------------------------------------------------------
def wrestling(srd, rocco, rolls):
    enc, me, foes = ring(srd, rocco(3, "Squared Circle"), rolls)
    enc.grapple(srd, "goblin-1")
    return enc, me, foes


def test_the_grip_hurts_each_turn(srd, rocco):
    enc, me, foes = wrestling(srd, rocco, [1, 6])
    enc.end_turn()
    enc.end_turn()
    enc.end_turn()
    notes = enc.start_turn()
    assert foes[0].hp == 200 - (6 + 2) and any("grip" in n for n in notes)
    enc, me, foes = wrestling(srd, rocco, [1])
    enc.end_turn()
    enc.end_turn()
    enc.end_turn()
    add_condition(me, "stunned")
    enc.start_turn()
    assert foes[0].hp == 200


def test_grab_and_knock_down_with_one_punch(srd, rocco):
    enc, me, foes = ring(srd, rocco(3, "Squared Circle"), [15, 5, 1, 1])
    swing(enc, srd, then=("grapple", "prone"))
    assert me.grappling == "goblin-1" and "prone" in foes[0].conditions
    enc, _, _ = ring(srd, rocco(3), [])
    with pytest.raises(ActionError, match="can't grab"):
        swing(enc, srd, then=("grapple", "prone"))


def test_a_grip_hard_to_break(srd, rocco):
    for off, rolls, points in (((), [20, 1], 1), (("bone-bender",), [20], 2)):
        enc, me, _ = wrestling(srd, rocco, [1])
        automatic(enc, me, off)
        enc.end_turn()
        enc.start_turn()
        enc.rng = FixedRng(rolls)
        r, lines = enc.escape_grapple(srd)
        assert r.success == bool(off) and left(srd, me) == points
        assert ("Disadvantage" in " ".join(lines)) == (not off)


def test_ring_training(srd, rocco):
    two = rocco(2)                                                    # already trained in Athletics
    assert "acrobatics" in rocco(3, "Squared Circle").skill_proficiencies
    assert "athletics" in level_up(srd, two, subclass="Squared Circle", skill="Athletics").expertise
    for bad in ({}, {"skill": "Stealth"}):
        with pytest.raises(CreationError, match="Athletics or Acrobatics"):
            level_up(srd, two, subclass="Squared Circle", **bad)
    with pytest.raises(CreationError):
        level_up(srd, two, subclass="Sweet Science", skill="Athletics")


# --- Street Saint --------------------------------------------------------------------------------------------------------
def test_burning_fists(srd, rocco):
    enc, me, _ = ring(srd, rocco(3, "Street Saint"), [15, 5, 3, 15, 5, 4, 2], monsters=[("zombie", "z")])
    enc.combatants["z"].hp = 90
    enc.street_blessing(srd, "fists")
    a = swing(enc, srd)
    assert ("Street Blessing", 3, "radiant") in a.extra
    enc.turns[me.id].action = True
    b = swing(enc, srd, target="z")
    assert ("Street Blessing", 6, "radiant") in b.extra
    with pytest.raises(ActionError, match="no Street Blessing"):
        enc.turns[me.id].bonus_action = True
        enc.street_blessing(srd, "grace")


def test_grace(srd, rocco):
    enc, me, _ = ring(srd, rocco(3, "Street Saint"), [10, 4])
    enc.street_blessing(srd, "grace")
    assert "necrotic" in me.resistances and not swing_extra(me)
    assert combatant_save(me, "wis", 30, enc.rng).total == 10 + me.save_bonuses["wis"] + 4


def swing_extra(me):
    return "burning-fists" in me.effects


def test_the_blessing_fades_after_a_minute(srd, rocco):
    enc, me, _ = ring(srd, rocco(3, "Street Saint"), [])
    enc.street_blessing(srd, "grace")
    for _ in range(9):
        next_turn_of(enc, me.id)
    assert "necrotic" in me.resistances
    next_turn_of(enc, me.id)
    assert "necrotic" not in me.resistances and "street-grace" not in me.effects


def test_healing_hands_is_its_own_pool(srd, rocco, paladin3):
    ch = rocco(3, "Street Saint")
    assert max_uses(srd, ch)["healing-hands"] == 9 and "lay-on-hands" not in max_uses(srd, ch)
    assert "healing-hands" not in max_uses(srd, paladin3) and "healing-hands" not in max_uses(srd, rocco(3))
    enc, me, _ = ring(srd, ch, [], hp=5)
    assert "regains 4 HP" in enc.lay_on_hands(srd, me.id, 4) and left(srd, me, "healing-hands") == 5
    enc.turns[me.id].bonus_action = True
    add_condition(me, "poisoned")
    enc.lay_on_hands(srd, me.id, 0, cure_poison=True)
    assert "poisoned" not in me.conditions and left(srd, me, "healing-hands") == 0


def test_healing_hands_in_a_plan(rocco):
    _, f, me = fight_with(replace(rocco(3, "Street Saint"), current_hp=5))
    assert "regains" in play(f, ability("healing-hands", target="Rocco")) and left_in(me) == 0


def left_in(me):
    from isekai_dm.srd import load_srd
    return left(load_srd(), me, "healing-hands")


# --- Piss and Vinegar ------------------------------------------------------------------------------------------------------
def test_bad_attitude(srd, rocco):
    ch = rocco(3, "Piss and Vinegar")
    assert "intimidation" in ch.skill_proficiencies
    assert skill_bonus(srd, ch, "intimidation") == 1 + 2 + 2           # Charisma, proficiency, Strength
    weak = replace(ch, ability_scores={**ch.ability_scores, "str": 8})
    assert skill_bonus(srd, weak, "intimidation") == 1 + 2 + 1


def test_the_insult(srd, rocco, fighter1):
    enc, me, foes = ring(srd, rocco(3, "Piss and Vinegar"), [2, 6], allies=[fighter1])
    text = enc.fighting_words(srd, "goblin-1")
    assert foes[0].hp == 200 - (6 + 3) and "DC 13" in text and not enc.turns[me.id].bonus_action
    enc.end_turn()
    enc.end_turn()
    enc.start_turn()
    enc.rng = FixedRng([10, 10, 10])
    other = next(c.id for c in enc.combatants.values() if c.side == "party" and c.id != me.id)
    a = enc.attack(srd, other, "Scimitar", within_5ft=True, ranged=False)
    assert a.context.mode is RollMode.DISADVANTAGE
    next_turn_of(enc, me.id)
    assert not enc.insults


def test_an_insult_against_me_is_a_plain_attack(srd, rocco):
    enc, me, _ = ring(srd, rocco(3, "Piss and Vinegar"), [2, 6])
    enc.fighting_words(srd, "goblin-1")
    enc.end_turn()
    enc.start_turn()
    enc.rng = FixedRng([3])
    assert enc.attack(srd, me.id, "Scimitar", within_5ft=True, ranged=False).context.mode is RollMode.NORMAL


def test_the_insult_needs_an_audience(srd, rocco):
    enc, me, foes = board_fight(srd, rocco(3, "Piss and Vinegar"), [20], LINE)
    foes[0].conditions |= {"blinded", "deafened"}
    with pytest.raises(ActionError, match="see or hear"):
        enc.fighting_words(srd, "goblin-1")
    assert enc.turns[me.id].bonus_action
    foes[0].conditions.discard("deafened")
    enc.fighting_words(srd, "goblin-1")
    assert not enc.insults                                             # it saved


# --- all of it ---------------------------------------------------------------------------------------------------------------
def test_every_entry_reads_well(srd, rocco):
    for style in ("Sweet Science", "Squared Circle", "Street Saint", "Piss and Vinegar"):
        ch = rocco(5, style)
        for a in [*abilities_for(srd, ch), *reactions_of(srd, ch)]:
            assert len(a.line) < 100, a.key


def test_old_fights_still_load(srd, rocco):
    enc, me, _ = ring(srd, rocco(5), [])
    old = pickle.loads(pickle.dumps(enc))
    for gone in ("insults", "blessed", "dug_in"):
        old.__dict__.pop(gone, None)
    old = pickle.loads(pickle.dumps(old))
    next_turn_of(old, me.id)


def test_other_classes_are_untouched(srd, fighter1, lin):
    for ch in (fighter1, lin):
        assert "moxie" not in max_uses(srd, ch) and not from_character(srd, ch).sheathed
