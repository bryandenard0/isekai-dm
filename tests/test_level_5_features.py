"""What level 5 adds to a fight for each class (Plan 11, Tasks 5 and 6)."""
import pickle
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import SRD, ability, attack, fight_with, first, play

from isekai_dm.bot.fights import FightError, warning
from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.rules.derived import speed
from isekai_dm.rules.features import uses_left

pytestmark = pytest.mark.usefixtures("no_feats")


def at5(ch, **kw):
    return replace(ch, level=5, **kw)


def saves(monkeypatch, ok, *modules):
    """Every saving throw succeeds or fails, without a die."""
    from isekai_dm.combat.combatant import combatant_save as real

    def fixed(c, ability_, dc, rng, **kw):
        r = real(c, ability_, dc, rng, **kw)
        return replace(r, success=ok, auto_fail=False)
    for m in modules:
        monkeypatch.setattr(f"isekai_dm.combat.{m}.combatant_save", fixed)


# --- Monk: Stunning Strike ------------------------------------------------------------------------------
def strike(enc, target="goblin-1", weapon="Unarmed Strike"):
    enc.combatants[target].hp = enc.combatants[target].max_hp = 60
    enc.combatants[target].ac = 1
    return enc.attack(SRD, target, weapon, within_5ft=True, ranged=False)


def test_stunning_strike_stuns_until_the_monks_next_turn(lin3, monkeypatch):
    saves(monkeypatch, False, "monk")
    enc, monk, gobs = fight(SRD, at5(lin3), [6] * 60)
    strike(enc)
    text = enc.stunning_strike(SRD)
    assert "Stunned" in text and "stunned" in gobs[0].conditions and uses_left(SRD, monk.character)["focus"] == 4
    strike(enc)
    with pytest.raises(ActionError, match="once per turn"):
        enc.stunning_strike(SRD)
    enc.end_turn()
    enc.start_turn()
    assert "stunned" in gobs[0].conditions
    next_turn_of(enc, monk.id)
    assert not gobs[0].conditions & {"stunned", "incapacitated"}


def test_stunning_strike_resisted(lin3, monkeypatch):
    saves(monkeypatch, True, "monk")
    enc, monk, gobs = fight(SRD, at5(lin3), [6] * 60)
    strike(enc)
    enc.stunning_strike(SRD)
    assert "stunned" not in gobs[0].conditions and effective_speed(gobs[0], 30) == 15
    assert any("Stunning Strike" in r for r in strike(enc).context.reasons)
    assert not any("Stunning Strike" in r for r in enc.bonus_unarmed_strike(SRD, "goblin-1").context.reasons)
    next_turn_of(enc, monk.id)
    assert effective_speed(gobs[0], 30) == 30


def test_stunning_strike_needs_a_hit_and_focus(lin3):
    enc, _, _ = fight(SRD, at5(lin3), [6] * 20)
    with pytest.raises(ActionError, match="hit"):
        enc.stunning_strike(SRD)
    enc, _, _ = fight(SRD, at5(lin3, resources_spent={"focus": 5}), [6] * 20)
    strike(enc)
    with pytest.raises(ActionError, match="Focus"):
        enc.stunning_strike(SRD)


def test_a_stun_ends_even_if_the_monk_dies(lin3, monkeypatch):
    saves(monkeypatch, False, "monk")
    enc, monk, gobs = fight(SRD, at5(lin3), [6] * 60)
    strike(enc)
    enc.stunning_strike(SRD)
    monk.hp, monk.dead = 0, True
    for _ in range(3):
        enc.end_turn()
        enc.start_turn()
    assert "stunned" not in gobs[0].conditions


def test_a_stunned_enemy_loses_its_turn(lin3, monkeypatch):
    saves(monkeypatch, False, "monk")
    _, f, _ = fight_with(at5(lin3))
    text = play(f, attack(weapon="Unarmed Strike"), ability("stunning-strike"), ac=1)
    assert "is Stunned" in text and "Goblin Warrior 1 is Incapacitated" in text and f.enc.round == 2
    assert f.used["Lin"] == ["stunning-strike"]


# --- Rogue: Cunning Strike and Uncanny Dodge -------------------------------------------------------------
def sneak(enc, option=None, target="goblin-1"):
    enc.combatants[target].hp = enc.combatants[target].max_hp = 90
    return enc.attack(SRD, target, "Dagger", within_5ft=True, ranged=False, ally_adjacent=True, cunning_strike=option)


def test_cunning_strike_trips_for_one_die(rogue3, monkeypatch):
    for ok in (False, True):
        saves(monkeypatch, ok, "rogue")
        enc, _, gobs = fight(SRD, at5(rogue3), [19] + [3] * 30)
        a = sneak(enc, "trip")
        assert a.hit and {x: n for x, n, _ in a.extra}["Sneak Attack"] == 6        # two dice, not three
        assert ("prone" in gobs[0].conditions) is not ok and any("Trip" in n for n in a.notes)


def test_cunning_strike_without_sneak_attack(rogue3):
    enc, _, gobs = fight(SRD, at5(rogue3), [1] * 10)
    a = sneak(enc, "trip")
    assert not a.hit and any("needed a Sneak Attack" in n for n in a.notes) and "prone" not in gobs[0].conditions


def test_cunning_strike_refusals(rogue3, fighter3):
    enc, _, _ = fight(SRD, at5(rogue3), [19] * 10, monsters=[("ancient-red-dragon", "dragon")])
    with pytest.raises(ActionError, match="too big"):
        sneak(enc, "trip", "dragon")
    enc2, _, _ = fight(SRD, at5(fighter3), [19] * 10)
    with pytest.raises(ActionError, match="Cunning Strike"):
        sneak(enc2, "trip")
    assert enc.turns[enc.current].action
    _, f, _ = fight_with(at5(rogue3))
    with pytest.raises(FightError, match="Poisoner's Kit"):
        play(f, ability("cunning-strike", option="poison"), attack())


LANE = {"size": [12, 8], "party_start": ["D4"], "positions": {"goblin-1": "E4", "goblin-2": "L8"}}


def test_withdraw_moves_away_for_free(rogue3):
    enc, me, _ = board_fight(SRD, at5(rogue3), [19, 19] + [3] * 40, LANE)
    me.effects.add("steady-aim")                       # Advantage, so Sneak Attack applies
    enc.combatants["goblin-1"].hp = 90
    a = enc.attack(SRD, "goblin-1", "Dagger", cunning_strike="withdraw")
    assert any("Withdraw" in n for n in a.notes)
    before = enc.turns[me.id].movement
    r = enc.move(SRD, "B4", confirm=True)
    assert not r.attacks and enc.turns[me.id].movement == before == 30


def test_the_free_move_is_only_half(rogue3):
    enc, me, _ = board_fight(SRD, at5(rogue3), [19, 19] + [3] * 40, LANE)
    enc.turns[me.id].free_move = 15
    enc.move(SRD, "H8", confirm=True)                  # 20 feet: 15 free, 5 from the turn's movement
    assert enc.turns[me.id].movement == 25 and enc.turns[me.id].free_move == 0


def test_uncanny_dodge_halves_a_hit(rogue3):
    enc, me, _ = board_fight(SRD, at5(rogue3), [18, 5] * 10, LANE)
    enc.auto_reactions = {me.id: []}
    from isekai_dm.combat.reactions import attack_with_reactions
    me.ac, me.hp = 5, me.max_hp
    a = attack_with_reactions(enc, SRD, me.id, "Scimitar", attacker_id="goblin-1", reaction=True)
    assert a.damage.taken == 3 and any("Uncanny Dodge" in n for n in a.notes)        # 5 + 2, halved
    assert enc.reacted == [(me.id, "uncanny-dodge")] and not enc.turns[me.id].reaction


def test_uncanny_dodge_needs_to_see_the_attacker(rogue3):
    enc, me, _ = board_fight(SRD, at5(rogue3), [18, 5] * 10, LANE)
    me.conditions.add("blinded")
    with pytest.raises(ActionError, match="can't see"):
        enc._uncanny_ready(SRD, me, enc.combatants["goblin-1"])


# --- Barbarian and Fighter -------------------------------------------------------------------------------
def test_fast_movement(barbarian3):
    assert speed(SRD, barbarian3) == 30 and speed(SRD, at5(barbarian3)) == 40
    assert speed(SRD, at5(barbarian3, armor="chain-mail")) == 30


def test_tactical_shift(fighter3):
    enc, me, _ = board_fight(SRD, at5(fighter3), [5] * 40, LANE)
    me.hp = 5
    enc.second_wind(SRD)
    assert enc.turns[me.id].free_move == 15
    r = enc.move(SRD, "B4", confirm=True)
    assert not r.attacks and enc.turns[me.id].movement == 30
    enc, me, _ = board_fight(SRD, replace(fighter3, level=4), [5] * 40, LANE)
    enc.second_wind(SRD)
    assert enc.turns[me.id].free_move == 0


def test_no_warning_when_the_shift_covers_the_move(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4")
    move = {"kind": "move", "square": "A6"}
    assert "provokes" in warning(f, SRD, "u1", [move])
    assert warning(f, SRD, "u1", [ability("second-wind"), move]) == ""
    assert "provokes" not in play(f, ability("second-wind"), move)


def test_a_fight_saved_before_this_version_still_loads(fighter3):
    enc, _, _ = fight(SRD, fighter3, [2])
    for name in ("stuns", "staggers", "_hit_weapon", "_cunning"):
        del enc.__dict__[name]
    old = pickle.loads(pickle.dumps(enc))
    old.end_turn()
    old.start_turn()
    assert old.stuns == {} and first
