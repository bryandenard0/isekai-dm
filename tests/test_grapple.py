"""Grappling and shoving, for characters and monsters alike (Plan 11b, SRD 5.2.1 Unarmed Strike and Grappled)."""
import pickle
import random
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import ability, attack, fight_with, play

from isekai_dm.ai.fight_ai import ACTION_SCHEMA
from isekai_dm.bot.fights import FightError, check_steps, plan_text
from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition, effective_speed
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.feats import take_feat
from isekai_dm.srd import load_srd

SRD = load_srd()
OPEN = {"size": [8, 8], "terrain": {}, "party_start": ["B4"], "light": "bright",
        "positions": {"goblin-1": "C4", "goblin-2": "G7"}}


def layout(**kw):
    return {**OPEN, **kw}


def held(srd, ch, rolls=(1,), **kw):
    """The hero has already grappled goblin-1 (its save is the first roll)."""
    enc, hero, foes = board_fight(srd, ch, rolls, layout(**kw))
    enc.grapple(srd, "goblin-1")
    return enc, hero, foes


def test_a_failed_save_means_grappled(srd, barbarian1):
    enc, hero, foes = board_fight(srd, barbarian1, [1], layout())
    lines = enc.grapple(srd, "goblin-1")
    gob = foes[0]
    assert "grappled" in gob.conditions and hero.grappling == "goblin-1"
    assert effective_speed(gob, gob.speed) == 0
    dc = 8 + (barbarian1.ability_scores["str"] - 10) // 2 + 2
    assert f"DC {dc}" in lines[0] and enc.grapple_dc(srd, hero) == dc
    assert not enc.turns[hero.id].action                       # it took the place of the attack


def test_a_good_save_holds_it_off(srd, barbarian1):
    enc, hero, foes = board_fight(srd, barbarian1, [20], layout())
    enc.grapple(srd, "goblin-1")
    assert "grappled" not in foes[0].conditions and hero.grappling is None and not enc.turns[hero.id].action


def test_the_target_uses_its_better_save(srd, barbarian1):
    enc, _, foes = board_fight(srd, barbarian1, [10], layout())
    foes[0].save_bonuses.update(str=-5, dex=9)
    assert "Dexterity" in enc.grapple(srd, "goblin-1")[0] and "grappled" not in foes[0].conditions


@pytest.mark.parametrize("monster, ok", [("ogre", True), ("hill-giant", False)])
def test_at_most_one_size_larger(srd, barbarian1, monster, ok):
    for act in ("grapple", "shove"):
        enc, hero, _ = board_fight(srd, barbarian1, [1], layout(positions={"m": "C4"}), monsters=[(monster, "m")])
        if ok:
            getattr(enc, act)(srd, "m")
            continue
        with pytest.raises(ActionError, match="too big"):
            getattr(enc, act)(srd, "m")
        assert enc.turns[hero.id].action


def test_grappling_needs_a_free_hand(srd, fighter1):
    full = replace(fighter1, shield=True, weapons=("longsword",))
    enc, hero, _ = board_fight(srd, full, [1, 1], layout())
    with pytest.raises(ActionError, match="free hand"):
        enc.grapple(srd, "goblin-1")
    enc.shove(srd, "goblin-1", "prone")                        # a shove needs no hand
    enc, hero, _ = held(srd, replace(fighter1, shield=False, weapons=("greatsword",)))
    enc.turns[hero.id].action = True
    with pytest.raises(ActionError, match="two hands"):
        enc.attack(srd, "goblin-1", "greatsword")
    assert enc.turns[hero.id].action


def test_what_cant_be_grappled(srd, barbarian1):
    enc, hero, foes = board_fight(srd, barbarian1, [1], layout())
    with pytest.raises(ActionError, match="ft away"):
        enc.grapple(srd, "goblin-2")
    foes[0].condition_immunities = frozenset({"grappled", "prone"})
    with pytest.raises(ActionError, match="can't be Grappled"):
        enc.grapple(srd, "goblin-1")
    with pytest.raises(ActionError, match="can't be knocked Prone"):
        enc.shove(srd, "goblin-1", "prone")
    with pytest.raises(ActionError, match="yourself"):
        enc.grapple(srd, hero.id)
    assert enc.turns[hero.id].action


def test_shove_pushes_or_knocks_prone(srd, barbarian1):
    enc, _, foes = board_fight(srd, barbarian1, [1], layout())
    lines = enc.shove(srd, "goblin-1", "push")
    assert enc.position("goblin-1") == "D4" and "pushed to D4" in " ".join(lines)
    enc, _, foes = board_fight(srd, barbarian1, [1], layout())
    enc.shove(srd, "goblin-1", "prone")
    assert "prone" in foes[0].conditions and enc.position("goblin-1") == "C4"


def test_a_monk_grapples_with_dexterity(srd, lin):
    enc, monk, _ = fight(srd, lin, [])
    best = max((lin.ability_scores[a] - 10) // 2 for a in ("str", "dex"))
    assert enc.grapple_dc(srd, monk) == 8 + best + 2


def test_disadvantage_against_anyone_but_the_grappler(srd, barbarian1, fighter1):
    enc, hero, _ = board_fight(srd, barbarian1, [1, 2, 2, 2, 2], layout(party_start=["B4", "C3"]), allies=[fighter1])
    enc.grapple(srd, "goblin-1")
    enc.end_turn()
    enc.end_turn()
    assert enc.current == "goblin-1"
    enc.start_turn()
    other = next(c.id for c in enc.combatants.values() if c.side == "party" and c.id != hero.id)
    a = enc.attack(srd, other, "Scimitar")
    assert any("isn't attacking the grappler" in r for r in a.context.reasons)
    enc.turns["goblin-1"].action = True
    a = enc.attack(srd, hero.id, "Scimitar")
    assert not any("grappler" in r for r in a.context.reasons)


def test_escaping_is_an_action_against_the_same_dc(srd, barbarian1):
    enc, hero, foes = held(srd, barbarian1, [1, 1, 20])
    enc.end_turn()
    enc.start_turn()
    assert enc.turns["goblin-1"].movement == 0
    r, _ = enc.escape_grapple(srd)
    assert not r.success and r.dc == enc.grapple_dc(srd, hero) and "grappled" in foes[0].conditions
    enc.turns["goblin-1"].action = True
    r, _ = enc.escape_grapple(srd)
    assert r.success and "grappled" not in foes[0].conditions and hero.grappling is None
    assert enc.turns["goblin-1"].movement == 30               # free again, and it can move this turn
    with pytest.raises(ActionError, match="isn't Grappled"):
        enc.escape_grapple(srd)


def test_dragging_costs_double(srd, barbarian1):
    enc, hero, _ = held(srd, barbarian1)
    before = enc.turns[hero.id].movement
    with pytest.raises(ActionError, match="movement left"):
        enc.move(srd, "B8" if before < 40 else "H8")
    r = enc.move(srd, "B6")
    assert r.moved and r.cost == 20 and enc.turns[hero.id].movement == before - 20
    assert enc.board.distance_between(hero.id, "goblin-1") <= 5 and hero.grappling == "goblin-1"
    assert "dragging" in r.notes[0]


def test_dragging_someone_tiny_costs_nothing_extra(srd, barbarian1):
    enc, _, _ = board_fight(srd, barbarian1, [1], layout(positions={"r": "C4"}), monsters=[("rat", "r")])
    enc.grapple(srd, "r")
    assert enc.move(srd, "B6").cost == 10


def test_dragging_through_an_ally_ends_on_a_free_square(srd, barbarian1, fighter1):
    enc, hero, _ = board_fight(srd, barbarian1, [1], layout(party_start=["B4", "B5"]), allies=[fighter1])
    enc.grapple(srd, "goblin-1")
    enc.move(srd, "B6")
    squares = [str(s) for s in enc.board.positions.values()]
    assert len(set(squares)) == len(squares) and enc.board.distance_between(hero.id, "goblin-1") <= 5


def test_letting_go_is_free(srd, barbarian1):
    enc, hero, foes = held(srd, barbarian1)
    assert "lets go" in enc.let_go()
    assert "grappled" not in foes[0].conditions and hero.grappling is None
    with pytest.raises(ActionError, match="isn't holding"):
        enc.let_go()


def test_the_grapple_ends_when_the_grappler_is_incapacitated(srd, barbarian1):
    enc, hero, foes = held(srd, barbarian1)
    add_condition(hero, "stunned")
    enc.end_turn()
    enc.start_turn()
    assert "grappled" not in foes[0].conditions and hero.grappling is None and enc.turns["goblin-1"].movement == 30


def test_the_grapple_ends_when_the_grappler_falls_or_is_moved_away(srd, barbarian1):
    enc, hero, foes = held(srd, barbarian1, [1, 19, 6, 6, 6])
    hero.hp = 1
    enc.end_turn()
    enc.start_turn()
    enc.attack(srd, hero.id, "Scimitar")
    assert hero.hp == 0 and "grappled" not in foes[0].conditions
    enc, hero, foes = held(srd, barbarian1)
    enc.push("goblin-1", hero.id, 10)
    assert "grappled" not in foes[0].conditions and hero.grappling is None


def test_a_dead_creature_isnt_held(srd, barbarian1):
    enc, hero, foes = held(srd, barbarian1, [1, 19, 6, 6, 6])
    foes[0].hp = 1
    enc.turns[hero.id].action = True
    enc.attack(srd, "goblin-1", "Unarmed Strike")
    assert foes[0].dead and hero.grappling is None


def test_one_at_a_time(srd, barbarian1):
    enc, hero, _ = board_fight(srd, barbarian1, [1, 1], layout(positions={"goblin-1": "C4", "goblin-2": "C5"}))
    enc.grapple(srd, "goblin-1")
    enc.turns[hero.id].action = True
    for again, why in (("goblin-1", "already"), ("goblin-2", "let go first")):
        with pytest.raises(ActionError, match=why):
            enc.grapple(srd, again)
    assert enc.turns[hero.id].action


def test_a_grapple_is_one_of_two_attacks(srd, barbarian1):
    from isekai_dm.combat.combatant import from_character
    enc, hero, _ = held(srd, barbarian1, [1, 10, 10])
    assert enc.turns[hero.id].extra_attacks == 0
    enc, hero, _ = board_fight(srd, barbarian1, [1, 10, 10], layout())
    hero.features = from_character(srd, barbarian1).features | {"barbarian-extra-attack"}
    enc.grapple(srd, "goblin-1")
    assert enc.turns[hero.id].extra_attacks == 1
    enc.attack(srd, "goblin-1", "Unarmed Strike")


def test_monsters_can_grapple_too(srd, barbarian1):
    enc, hero, foes = board_fight(srd, barbarian1, [1, 20], layout())
    enc.end_turn()
    enc.start_turn()
    enc.grapple(srd, hero.id)
    assert foes[0].grappling == hero.id and "grappled" in hero.conditions
    assert enc.grapple_dc(srd, foes[0]) == 8 - 1 + 2
    next_turn_of(enc, hero.id)
    with pytest.raises(ActionError, match="can't move"):
        enc.move(srd, "B6")
    assert enc.escape_grapple(srd)[0].success


def test_a_held_monster_attacks_its_grappler_or_escapes(srd, barbarian1, fighter1):
    enc, hero, foes = board_fight(srd, barbarian1, [1, 2, 2], layout(party_start=["B4", "D4"]),
                                  allies=[replace(fighter1, current_hp=1)])
    enc.grapple(srd, "goblin-1")
    enc.end_turn()
    enc.end_turn()
    enc.start_turn()
    assert f"attacks {hero.name}" in "\n".join(enemy_turn(enc, srd))         # not the weaker one, at Disadvantage
    enc, hero, foes = held(srd, barbarian1, [1, 20])
    enc.end_turn()
    enc.start_turn()
    add_condition(foes[0], "blinded")                          # it can't see anyone to attack
    assert "breaks free" in "\n".join(enemy_turn(enc, srd)) and "grappled" not in foes[0].conditions


def test_grappling_survives_saving(srd, barbarian1):
    enc, hero, _ = held(srd, barbarian1)
    again = pickle.loads(pickle.dumps(enc))
    assert again.combatants[hero.id].grappling == "goblin-1"
    old = pickle.loads(pickle.dumps(enc))
    for c in old.combatants.values():
        c.__dict__.pop("grappling", None)                      # saved before this version
        c.conditions.discard("grappled")
    old = pickle.loads(pickle.dumps(old))
    assert old.combatants[hero.id].grappling is None
    old.end_turn()
    old.start_turn()


# --- the Grappler feat ------------------------------------------------------------------------------------
def test_the_grappler_feat(srd, barbarian3):
    four = replace(barbarian3, level=4)
    ch = take_feat(srd, four, "Grappler")
    raised = {a for a in ("str", "dex") if ch.ability_scores[a] == four.ability_scores[a] + 1}
    assert "grappler" in ch.feats and len(raised) == 1
    with pytest.raises(CreationError, match="13"):
        take_feat(srd, replace(four, ability_scores={**four.ability_scores, "str": 12, "dex": 12}), "Grappler")
    enc, hero, _ = board_fight(srd, ch, [1, 10, 10, 1], layout())
    enc.grapple(srd, "goblin-1")
    enc.turns[hero.id].action = True
    assert any("Grappler" in r for r in enc.attack(srd, "goblin-1", "Unarmed Strike").context.reasons)
    assert enc.move(srd, "B5").cost == 5                       # Fast Wrestler: no extra cost


def test_punch_and_grab_works_once_a_turn(srd, barbarian3):
    ch = take_feat(srd, replace(barbarian3, level=4), "Grappler")
    enc, hero, foes = board_fight(srd, ch, [15, 1, 15, 1], layout())
    foes[0].hp = foes[0].max_hp = 50
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", then=("grapple",))
    assert a.hit and a.damage.taken and hero.grappling == "goblin-1" and any("Grappled" in n for n in a.notes)
    enc.let_go()
    enc.turns[hero.id].action = True
    with pytest.raises(ActionError, match="once per turn"):
        enc.attack(srd, "goblin-1", "Unarmed Strike", then=("grapple",))
    with pytest.raises(ActionError, match="Unarmed Strike"):
        enc.attack(srd, "goblin-1", "greataxe", then=("grapple",))


def test_no_grabbing_after_a_hit_without_the_feat(srd, barbarian1):
    enc, hero, _ = board_fight(srd, barbarian1, [15], layout())
    with pytest.raises(ActionError, match="can't grab"):
        enc.attack(srd, "goblin-1", "Unarmed Strike", then=("grapple",))
    assert enc.turns[hero.id].action


# --- in Discord -------------------------------------------------------------------------------------------
def foe(f):
    return next(c for c in f.enc.combatants.values() if c.side == "enemy")


def step(kind, **kw):
    return {"kind": kind, **kw}


def test_plans_grapple_shove_escape_and_let_go(barbarian3):
    _, f, _ = fight_with(barbarian3)
    steps = check_steps(f, "u1", [step("grapple", target="goblin warrior 1"), step("release"), step("escape")])
    assert plan_text(f, steps) == "grapple Goblin Warrior 1, then let go, then break free"
    push, prone = (check_steps(f, "u1", [step("shove", target="Goblin Warrior 1", option=o)]) for o in (None, "prone"))
    assert plan_text(f, push) == "shove Goblin Warrior 1 back" and plan_text(f, prone) == "knock Goblin Warrior 1 down"
    with pytest.raises(FightError, match="target"):
        check_steps(f, "u1", [step("grapple")])
    foe(f).save_bonuses.update(str=-30, dex=-30)
    assert "Grappled" in play(f, step("grapple", target="Goblin Warrior 1"))


def test_a_grapple_leaves_the_second_attack(barbarian3):
    _, f, me = fight_with(barbarian3)
    me.features |= {"barbarian-extra-attack"}
    foe(f).save_bonuses.update(str=-30, dex=-30)
    text = play(f, step("grapple", target="Goblin Warrior 1"))
    assert text.count("⚔️ Goro attacks") == 1
    _, f, me = fight_with(barbarian3)
    me.features |= {"barbarian-extra-attack"}
    text = play(f, attack(), step("shove", target="Goblin Warrior 1", option="prone"))
    assert text.count("⚔️ Goro attacks") == 1 and "Goro tries to knock" in text


def test_the_ai_and_do_know_the_new_steps():
    from isekai_dm.bot.discord_app import DO_ACTIONS
    kinds = ACTION_SCHEMA["properties"]["steps"]["items"]["properties"]["kind"]["enum"]
    assert {"grapple", "shove", "escape", "release"} <= set(kinds)
    assert {"grapple", "shove", "knock down", "escape", "let go"} <= set(DO_ACTIONS)


def test_do_adds_each_of_them(barbarian3):
    from isekai_dm.bot.core import do_step
    assert do_step("knock down", "X") == {"kind": "shove", "target": "X", "option": "prone"}
    assert do_step("let go", None) == {"kind": "release", "target": None}
    assert do_step("dodge", None) == {"kind": "dodge", "target": None}


def test_punch_and_grab_in_a_plan(barbarian3):
    ch = take_feat(SRD, replace(barbarian3, level=4), "Grappler")
    _, f, me = fight_with(ch)
    foe(f).save_bonuses.update(str=-30, dex=-30)
    f.enc.rng = random.Random(3)
    text = play(f, ability("punch-and-grab"), attack(weapon="Unarmed Strike"), ac=-20)
    assert "Grappled" in text and me.grappling == foe(f).id and f.used["Goro"] == ["punch-and-grab"]
