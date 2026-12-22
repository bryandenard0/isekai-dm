"""Extra Attack (Plan 11, Task 4)."""
import pickle
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import SRD, ability, attack, fight_with, play

from isekai_dm.combat import ActionError
from isekai_dm.combat.class_features import attacks_per_action
from isekai_dm.combat.combatant import from_character

pytestmark = pytest.mark.usefixtures("no_feats")


def at5(ch, **kw):
    return replace(ch, level=5, **kw)


def swing(enc, target="goblin-1", weapon="Katana"):
    return enc.attack(SRD, target, weapon, within_5ft=True, ranged=False)


def test_who_attacks_twice(fighter3, barbarian3, paladin3, ranger3, lin3, rogue3, hana3):
    def n(ch, weapon="Katana"):
        return attacks_per_action(SRD, from_character(SRD, ch), weapon)
    assert [n(at5(c)) for c in (fighter3, barbarian3, paladin3, ranger3, lin3)] == [2] * 5
    assert [n(at5(c)) for c in (rogue3, hana3)] == [1, 1] and n(replace(fighter3, level=4)) == 1


def test_two_attacks_for_one_action(fighter3):
    enc, hero, _ = fight(SRD, at5(fighter3), [2, 2, 2, 2])
    swing(enc)
    assert enc.turns[hero.id].extra_attacks == 1 and not enc.turns[hero.id].action
    swing(enc, "goblin-2")
    with pytest.raises(ActionError, match="already used your action"):
        swing(enc)
    enc.action_surge(SRD)
    swing(enc)
    swing(enc)
    with pytest.raises(ActionError, match="already used your action"):
        swing(enc)


def test_level_4_attacks_once(fighter3):
    enc, _, _ = fight(SRD, replace(fighter3, level=4), [2, 2])
    swing(enc)
    with pytest.raises(ActionError):
        swing(enc)


def test_the_extra_attack_ends_with_the_turn(fighter3):
    enc, hero, _ = fight(SRD, at5(fighter3), [2])
    swing(enc)
    next_turn_of(enc, hero.id)
    assert enc.turns[hero.id].extra_attacks == 0


def test_a_reaction_attack_is_one(fighter3):
    enc, hero, _ = fight(SRD, at5(fighter3), [2, 2])
    enc.end_turn()
    enc.start_turn()
    enc.attack(SRD, "goblin-1", "Katana", within_5ft=True, ranged=False, attacker_id=hero.id, reaction=True)
    assert enc.turns[hero.id].extra_attacks == 0


def test_thirsting_blade(akira3):
    ch = at5(akira3, invocations=(*akira3.invocations, "thirsting-blade"), weapons=("Katana", "Dagger"))
    me = from_character(SRD, ch)
    assert attacks_per_action(SRD, me, "Katana") == 2 and attacks_per_action(SRD, me, "Dagger") == 1
    enc, _, _ = fight(SRD, ch, [2, 2])
    swing(enc)
    with pytest.raises(ActionError, match="pact weapon"):
        swing(enc, weapon="Dagger")
    swing(enc)


def test_a_loading_weapon_fires_once_an_action(fighter3):
    enc, _, _ = fight(SRD, at5(fighter3, weapons=("light-crossbow", "Katana")), [2, 2])
    enc.attack(SRD, "goblin-1", "light-crossbow", within_5ft=False, ranged=True)
    with pytest.raises(ActionError, match="Loading"):
        enc.attack(SRD, "goblin-1", "light-crossbow", within_5ft=False, ranged=True)
    swing(enc)


def test_moving_between_the_attacks(fighter3):
    layout = {"size": [8, 8], "party_start": ["A4"], "positions": {"goblin-1": "B4", "goblin-2": "E4"}}
    enc, _hero, _ = board_fight(SRD, at5(fighter3), [2, 2, 2, 2, 2, 2], layout)
    enc.attack(SRD, "goblin-1", "Katana")
    enc.combatants["goblin-1"].hp = 0
    enc.combatants["goblin-1"].dead = True
    enc.move(SRD, "D4", confirm=True)
    enc.attack(SRD, "goblin-2", "Katana")


def test_an_old_saved_turn_has_no_extra_attacks(fighter3):
    enc, hero, _ = fight(SRD, fighter3, [2])
    state = enc.turns[hero.id]
    del state.__dict__["extra_attacks"]
    assert pickle.loads(pickle.dumps(state)).extra_attacks == 0


# --- in a Discord round ---------------------------------------------------------------------------------
def swings(text, name="Mira"):
    return [line for line in text.split("\n") if line.startswith(f"⚔️ {name} attacks ")]


def test_one_planned_attack_swings_twice(fighter3):
    _, f, _ = fight_with(at5(fighter3))
    text = play(f, attack())
    assert len(swings(text)) == 2 and all("Goblin Warrior 1" in s for s in swings(text)) and "⛔" not in text


def test_the_second_swing_finds_another_foe(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4", "B5", "H8")
    f.enc.combatants[next(i for i, n in f.names.items() if n == "Goblin Warrior 1")].hp = 1
    text = play(f, attack(), ac=1)
    first, second = swings(text)
    assert "Goblin Warrior 1" in first and "Goblin Warrior 2" in second


def test_no_one_left_in_reach(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4", "H8")
    f.enc.combatants[next(i for i, n in f.names.items() if n == "Goblin Warrior 1")].hp = 1
    text = play(f, attack(), ac=1)
    assert len(swings(text)) == 1 and "⛔" not in text


def test_the_fight_ends_on_the_first_swing(fighter3):
    _, f, _ = fight_with(at5(fighter3), tough=False)
    f.enc.combatants[next(i for i, n in f.names.items() if n == "Goblin Warrior 1")].hp = 1
    text = play(f, attack(), ac=1)
    assert len(swings(text)) == 1 and "⛔" not in text and f.enc.is_over() == "party"


def test_two_planned_attacks_are_two(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4", "B5")
    text = play(f, attack("Goblin Warrior 1"), attack("Goblin Warrior 2"))
    assert ["1" in s for s in swings(text)] == [True, False] and "⛔" not in text


def test_two_attacks_planned_on_a_foe_that_falls(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4", "B5")
    f.enc.combatants[next(i for i, n in f.names.items() if n == "Goblin Warrior 1")].hp = 1
    text = play(f, attack("Goblin Warrior 1"), attack("Goblin Warrior 1"), ac=1)
    assert "Goblin Warrior 2" in swings(text)[1] and "⛔" not in text


def test_action_surge_makes_four(fighter3):
    _, f, _ = fight_with(at5(fighter3))
    text = play(f, attack(), ability("action-surge"), attack())
    assert len(swings(text)) == 4 and text.index("surges") > text.index(swings(text)[1])


def test_attack_then_move_away(fighter3):
    _, f, _ = fight_with(at5(fighter3), "B4")
    text = play(f, attack(), {"kind": "move", "square": "A6"})
    assert len(swings(text)) == 2 and "⛔" not in text


def _scripted(monkeypatch, *hits):
    """Each swing's d20: a 15 for a hit on AC 12, a 2 for a miss (every later d20 is a 2)."""
    from isekai_dm.rules import resolve
    left = list(hits)
    real = resolve._d20

    class Fixed:
        def __init__(self, n):
            self.n = n

        def randint(self, a, b):
            return self.n
    monkeypatch.setattr(resolve, "_d20", lambda rng, mode: real(Fixed(15 if left and left.pop(0) else 2), mode))


@pytest.mark.parametrize(("hits", "smite_after"), [((True, True), 1), ((False, True), 2)])
def test_the_smite_waits_for_the_swing_that_lands(paladin3, monkeypatch, hits, smite_after):
    _, f, _ = fight_with(at5(paladin3))
    _scripted(monkeypatch, *hits)
    text = play(f, attack(), ability("divine-smite"), ac=12)
    assert text.count("Aria smites") == 1 and len(swings(text, "Aria")) == 2
    assert len(swings(text[:text.index("Aria smites")], "Aria")) == smite_after


def test_a_smite_that_never_lands(paladin3, monkeypatch):
    _, f, _ = fight_with(at5(paladin3))
    _scripted(monkeypatch, False, False)
    text = play(f, attack(), ability("divine-smite"), ac=12)
    assert text.count("so nothing was spent") == 1 and "Aria smites" not in text


def test_the_attacker_dropping_stops_it(fighter3):
    _, f, me = fight_with(at5(fighter3))
    enc, real = f.enc, f.enc.attack

    def fall(*a, **kw):
        r = real(*a, **kw)
        me.hp = 0
        me.conditions.add("unconscious")
        return r
    enc.attack = fall
    f.plans["Mira"] = [{"kind": "attack", "target": next(i for i, n in f.names.items() if n == "Goblin Warrior 1"),
                        "weapon": "Katana"}]
    from isekai_dm.bot.fights import _fighter_turn
    enc.start_turn()
    assert len(swings("\n".join(_fighter_turn(f, SRD, me)))) == 1


def _named(f, name):
    return f.enc.combatants[next(i for i, n in f.names.items() if n == name)]


def test_a_knocked_out_foe_is_left_alone(fighter3):
    """A tournament match knocks out: 1 HP and Unconscious."""
    for steps in ([attack()], [attack("Goblin Warrior 1"), attack("Goblin Warrior 1")]):
        _, f, _ = fight_with(at5(fighter3), "B4", "B5")
        f.enc.nonlethal = True
        _named(f, "Goblin Warrior 1").hp = 1
        first, second = swings(play(f, *steps, ac=1))
        assert _named(f, "Goblin Warrior 1").knocked_out
        assert "Goblin Warrior 1" in first and "Goblin Warrior 2" in second


def test_stunning_strike_isnt_spent_on_a_knocked_out_foe(lin3):
    _, f, me = fight_with(at5(lin3))
    f.enc.nonlethal = True
    _named(f, "Goblin Warrior 1").hp = 1
    play(f, attack(weapon="Unarmed Strike"), ability("Stunning Strike"), ac=1)
    assert _named(f, "Goblin Warrior 1").knocked_out and not me.character.resources_spent.get("focus")


@pytest.mark.parametrize("how", ["hypnotized", "turned"])
def test_the_second_swing_doesnt_wake_a_dazed_foe(fighter3, how):
    _, f, me = fight_with(at5(fighter3), "B4", "B5")
    _named(f, "Goblin Warrior 1").hp = 1
    dazed = _named(f, "Goblin Warrior 2")
    if how == "hypnotized":
        dazed.effects.add("hypnotized")
    else:
        f.enc.turned[dazed.id] = me.id
    assert len(swings(play(f, attack(), ac=1))) == 1
