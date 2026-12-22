"""The Iaijutsu Practitioner in a fight (Plan 11b): the draw, sheathing, breathing, and the four Iai Schools."""
import pickle
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import ability, attack, fight_with, play

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save, from_character
from isekai_dm.combat.conditions import save_context
from isekai_dm.combat.hp import apply_hit
from isekai_dm.rules.derived import armor_class, skill_bonus
from isekai_dm.rules.dice import FixedRng, RollMode

BLADE = "Iai Blade"
ROW = {"size": [8, 8], "terrain": {}, "party_start": ["B4"], "light": "bright",
       "positions": {"goblin-1": "C4", "goblin-2": "G7"}}


def row(**kw):
    return {**ROW, **kw}


def cut(enc, srd, target="goblin-1", **kw):
    return enc.attack(srd, target, BLADE, **({"within_5ft": True, "ranged": False} if enc.board is None else {}), **kw)


def tough(foes):
    for f in foes:
        f.hp = f.max_hp = 200


# --- the draw --------------------------------------------------------------------------------------------
def test_every_fight_starts_sheathed(srd, iris1, fighter1):
    _, me, _ = fight(srd, iris1, [])
    assert me.sheathed and not from_character(srd, fighter1).sheathed
    assert not from_character(srd, replace(iris1, shield=True)).sheathed        # it needs a free hand
    assert not from_character(srd, replace(iris1, weapons=("dagger",))).sheathed


def test_the_first_cut_draws_and_adds_charisma(srd, iris1):
    enc, me, foes = fight(srd, iris1, [15, 4, 15, 4, 15, 4])
    tough(foes)
    a = cut(enc, srd)
    assert ("The draw", 2, "slashing") in a.extra and a.damage.taken == 4 + 2 + 2
    assert any("+2 from the draw" in n for n in a.notes) and not me.sheathed
    enc.turns[me.id].action = True
    b = cut(enc, srd)
    assert not b.extra and b.damage.taken == 4 + 2
    enc.sheathe(srd)
    assert me.sheathed and not enc.turns[me.id].bonus_action
    enc.turns[me.id].action = True
    assert cut(enc, srd).extra


def test_a_miss_draws_too(srd, iris1):
    enc, me, _ = fight(srd, iris1, [2])
    a = cut(enc, srd)
    assert not a.hit and not me.sheathed and "from the draw" not in " ".join(a.notes)


def test_other_weapons_leave_it_sheathed(srd, iris1):
    enc, me, _ = fight(srd, iris1, [15])
    enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert me.sheathed


def test_an_opportunity_attack_draws(srd, iris1):
    enc, me, foes = fight(srd, iris1, [15, 4])
    tough(foes)
    enc.end_turn()
    enc.start_turn()
    a = cut(enc, srd, attacker_id=me.id, reaction=True)
    assert a.extra and not me.sheathed


def test_a_critical_doubles_the_dice_not_the_bonus(srd, iris1):
    enc, _, foes = fight(srd, iris1, [20, 3, 4])
    tough(foes)
    assert cut(enc, srd).damage.taken == 3 + 4 + 2 + 2


def test_level_five_has_a_d8_and_twice_the_bonus(srd, iris):
    enc, _, foes = fight(srd, iris(level=5), [15, 8])
    tough(foes)
    a = cut(enc, srd)
    assert ("The draw", 6, "slashing") in a.extra and a.damage.taken == 8 + 2 + 6


def test_a_low_charisma_never_hurts(srd, iris1):
    enc, _, foes = fight(srd, replace(iris1, ability_scores={**iris1.ability_scores, "cha": 6}), [15, 4])
    tough(foes)
    assert cut(enc, srd).damage.taken == 6


def test_a_shield_gives_no_draw(srd, iris1):
    enc, me, foes = fight(srd, replace(iris1, shield=True), [15, 4])
    tough(foes)
    assert not cut(enc, srd).extra
    with pytest.raises(ActionError, match="Shield"):
        enc.sheathe(srd)
    assert enc.turns[me.id].bonus_action


def test_sheathing_is_refused_when_it_changes_nothing(srd, iris1, fighter1):
    enc, me, _ = fight(srd, iris1, [])
    with pytest.raises(ActionError, match="already"):
        enc.sheathe(srd)
    assert enc.turns[me.id].bonus_action
    enc, _, _ = fight(srd, fighter1, [])
    with pytest.raises(ActionError, match="doesn't have"):
        enc.sheathe(srd)


def test_breathing_works_only_while_sheathed(srd, iris):
    enc, me, _ = fight(srd, iris(), [2])
    for a in ("dex", "con"):
        assert save_context(me, a).mode is RollMode.ADVANTAGE
    assert save_context(me, "wis").mode is RollMode.NORMAL
    cut(enc, srd)
    assert save_context(me, "dex").mode is RollMode.NORMAL


def test_breathing_starts_at_level_two(srd, iris1):
    assert save_context(from_character(srd, iris1), "dex").mode is RollMode.NORMAL


def test_the_blade_survives_saving(srd, iris1):
    enc, me, _ = fight(srd, iris1, [])
    assert pickle.loads(pickle.dumps(enc)).combatants[me.id].sheathed
    old = pickle.loads(pickle.dumps(enc))
    for c in old.combatants.values():
        c.__dict__.pop("sheathed", None)
        c.__dict__.pop("focused_blow", None)
    for gone in ("focus", "_drew"):
        old.__dict__.pop(gone, None)
    old = pickle.loads(pickle.dumps(old))
    assert not old.combatants[me.id].sheathed and not old.combatants[me.id].focused_blow
    old.end_turn()
    old.start_turn()


def test_draw_strike_sheathe_in_a_plan(iris1):
    _, f, me = fight_with(iris1)
    text = play(f, attack(), ability("sheathe"), ac=1)
    assert "+2 from the draw" in text and "sheathes" in text and me.sheathed
    assert "sheathe" in f.used["Iris"]


# --- Resilience ------------------------------------------------------------------------------------------
def test_resilience_follows_the_blade(srd, iris, iris1):
    ch = iris("School of Resilience")
    plain = armor_class(srd, iris("School of Silence"))
    enc, me, _ = fight(srd, ch, [2])
    assert armor_class(srd, ch) == plain + 1 == me.ac
    cut(enc, srd)
    assert me.ac == plain
    enc.sheathe(srd)
    assert me.ac == plain + 1
    assert armor_class(srd, replace(ch, shield=True)) == plain + 2


# --- Patience --------------------------------------------------------------------------------------------
def focused(srd, iris, rolls):
    enc, me, foes = fight(srd, iris("School of Patience"), rolls)
    tough(foes)
    enc.concentrated_blow(srd)
    return enc, me, foes


def test_the_focus_takes_the_whole_turn(srd, iris):
    enc, me, _ = focused(srd, iris, [])
    t = enc.turns[me.id]
    assert me.focused_blow and me.sheathed and not t.action and not t.bonus_action and t.movement == 0 and t.reaction
    for spend in ("action", "bonus_action"):
        enc, me, _ = fight(srd, iris("School of Patience"), [])
        enc.use(spend)
        with pytest.raises(ActionError, match="whole turn"):
            enc.concentrated_blow(srd)
        assert not me.focused_blow


def test_a_focused_draw_has_advantage_and_double_damage(srd, iris):
    enc, me, _ = focused(srd, iris, [3, 15, 4])
    next_turn_of(enc, me.id)
    a = cut(enc, srd)
    assert a.context.mode is RollMode.ADVANTAGE and a.damage.taken == 2 * (4 + 2 + 2)
    assert not me.focused_blow and me.id not in enc.concentration and any("double" in n for n in a.notes)
    enc.turns[me.id].action = True
    enc.rng = FixedRng([15, 4])
    assert cut(enc, srd).damage.taken == 6


def test_a_focused_opportunity_attack(srd, iris):
    enc, me, _ = focused(srd, iris, [3, 15, 4])
    enc.end_turn()
    enc.start_turn()
    assert cut(enc, srd, attacker_id=me.id, reaction=True).damage.taken == 16


def test_the_focus_ends_unused_after_the_next_turn(srd, iris):
    enc, me, _ = focused(srd, iris, [])
    next_turn_of(enc, me.id)
    assert me.focused_blow
    enc.end_turn()
    assert not me.focused_blow and me.id not in enc.concentration and "focus" in " ".join(enc.end_turn_notes)


def test_damage_can_break_the_focus(srd, iris):
    enc, me, _ = focused(srd, iris, [2, 3])                     # Advantage (sheathed): still a failure
    enc.after_damage(me.id, apply_hit(me, [(5, "slashing")]))
    assert not me.focused_blow and me.sheathed
    enc, me, _ = focused(srd, iris, [2, 19])
    enc.after_damage(me.id, apply_hit(me, [(5, "slashing")]))
    assert me.focused_blow


def test_other_schools_cant_focus(srd, iris):
    enc, _, _ = fight(srd, iris("School of Silence"), [])
    with pytest.raises(ActionError, match="doesn't have"):
        enc.concentrated_blow(srd)


# --- Persistence ------------------------------------------------------------------------------------------
def dasher(srd, iris, rolls, **kw):
    enc, me, foes = board_fight(srd, iris("School of Persistence"), rolls, row(**kw))
    tough(foes)
    return enc, me, foes


def test_dash_through_another_foe_for_half_damage(srd, iris):
    enc, me, _ = dasher(srd, iris, [15, 4, 15, 4], positions={"goblin-1": "C4", "goblin-2": "B5"})
    hit = cut(enc, srd, "goblin-1")
    assert hit.damage.taken == 8
    before = enc.turns[me.id].movement
    line, a = enc.passing_cut(srd, "B6")
    bonus = skill_bonus(srd, me.character, "sleight-of-hand")
    assert a.target_id == "goblin-2" and a.damage.taken == (4 + 2) // 2 + bonus // 2
    assert "The draw" not in {x for x, _, _ in a.extra} and enc.position(me.id) == "B6" and "B6" in line
    assert enc.turns[me.id].movement == before


def test_full_damage_when_the_draw_missed(srd, iris):
    enc, me, _ = dasher(srd, iris, [2, 15, 4], positions={"goblin-1": "C4", "goblin-2": "B5"})
    cut(enc, srd, "goblin-1")
    _, a = enc.passing_cut(srd, "B6")
    assert a.damage.taken == 6 + skill_bonus(srd, me.character, "sleight-of-hand")


def test_the_foe_already_cut_isnt_cut_again(srd, iris):
    enc, me, _ = dasher(srd, iris, [15, 4])
    cut(enc, srd)
    assert len(enc.passing_cut(srd, "D4")) == 1 and enc.position(me.id) == "D4"


def test_no_opportunity_attacks(srd, iris):
    enc, me, _ = dasher(srd, iris, [2])
    cut(enc, srd)
    enc.passing_cut(srd, "B2")
    assert enc.position(me.id) == "B2" and enc.turns["goblin-1"].reaction


@pytest.mark.parametrize("where, terrain, why", [
    ("D4", {"wall": ["D4"]}, "wall"), ("B2", {"wall": ["B3"]}, "wall"), ("B7", {}, "10 feet"), ("C6", {}, "straight line"),
    ("C4", {}, "taken"), ("B4", {}, "straight line"), ("Z9", {}, "")])
def test_a_bad_dash_is_refused(srd, iris, where, terrain, why):
    enc, me, _ = dasher(srd, iris, [2, 2, 2], terrain=terrain)
    cut(enc, srd)
    with pytest.raises(ActionError, match=why):
        enc.passing_cut(srd, where)
    assert enc.position(me.id) == "B4"
    enc.passing_cut(srd, "A4")                                  # nothing was spent
    with pytest.raises(ActionError, match="draw"):
        enc.passing_cut(srd, "B4")                              # once for each draw


def test_the_dash_needs_a_draw(srd, iris):
    enc, _, _ = dasher(srd, iris, [])
    with pytest.raises(ActionError, match="draw"):
        enc.passing_cut(srd, "B2")
    enc, _, _ = fight(srd, iris("School of Persistence"), [])
    with pytest.raises(ActionError, match="board"):
        enc.passing_cut(srd, "B2")


def test_someone_held_cant_dash(srd, iris):
    enc, me, _ = dasher(srd, iris, [2])
    cut(enc, srd)
    me.conditions.add("restrained")
    with pytest.raises(ActionError, match="can't move"):
        enc.passing_cut(srd, "B2")


def test_the_dash_in_a_plan(iris):
    _, f, me = fight_with(iris("School of Persistence"), "B4", "A5")
    text = play(f, attack("Goblin Warrior 1"), ability("passing-cut", option="A6"), ability("sheathe"), ac=1)
    assert f.enc.position(me.id) == "A6" and "Goblin Warrior 2" in text and me.sheathed
    _, f, me = fight_with(iris("School of Persistence"), "B4", "A5")
    text = play(f, attack("Goblin Warrior 1"), ability("passing-cut", target="Goblin Warrior 2"), ac=1)
    assert f.enc.position(me.id) == "A6"                        # just past the foe named


# --- Silence, and training ---------------------------------------------------------------------------------
def test_silence_trains_stealth_and_hides_quickly(srd, iris):
    ch = iris("School of Silence")
    assert "stealth" in ch.skill_proficiencies and "stealth" not in iris("School of Patience").skill_proficiencies
    enc, me, _ = fight(srd, ch, [19])
    assert enc.hide(srd, concealed=True, bonus=True).success and enc.turns[me.id].action
    enc, me, _ = fight(srd, iris("School of Patience"), [19])
    with pytest.raises(ActionError, match="takes an Action"):
        enc.hide(srd, concealed=True, bonus=True)


def test_quick_hands_trains_or_doubles(srd, iris, iris1):
    five = iris(level=5)
    assert "sleight-of-hand" in five.skill_proficiencies and "sleight-of-hand" not in five.expertise
    from isekai_dm.rules.levelup import level_up
    four = iris(level=4)
    trained = replace(four, skill_proficiencies=four.skill_proficiencies | {"sleight-of-hand"})
    assert "sleight-of-hand" in level_up(srd, trained).expertise


def test_concentration_saves_use_the_breathing(srd, iris):
    enc, me, _ = fight(srd, iris(), [2, 19])
    assert combatant_save(me, "con", 15, enc.rng).success
