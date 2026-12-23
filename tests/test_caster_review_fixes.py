"""Fixes from the review of the enemy casters (Plan 12)."""
import random
from dataclasses import replace

import pytest
from test_bot_abilities import SRD, attack, fight_with
from test_caster_round import two_against

from isekai_dm.bot.fights import FightError, check_steps, everyone_planned, resolve_round, round_prompt
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Concentration
from isekai_dm.rules.dice import FixedRng


def grown(*party):
    return [replace(ch, level=5, species_index="human", gift_id=None) for ch in party]


# --- one dangerous caster a fight ------------------------------------------------------------------------------------
@pytest.mark.parametrize("foes", [("Cultist Fanatic", "Cultist Fanatic"), ("Dryad", "Priest Acolyte"), ("Imp", "Druid")])
def test_only_one_dangerous_caster_a_fight(kaito, mira, foes):
    with pytest.raises(FightError, match="Only one of these casters"):
        two_against(grown(kaito, mira), list(zip(foes, ("F3", "F6"), strict=True)), ("B4", "B5"))


def test_small_casters_come_in_groups(kaito, mira):
    _, f = two_against(grown(kaito, mira), [("Priest Acolyte", "F3"), ("Sprite", "F4"), ("Sprite", "F6"),
                                            ("Dust Mephit", "G2"), ("Dust Mephit", "G6")], ("B4", "B5"))
    assert len(f.enc.combatants) == 7


# --- a player's spells pick the right people ---------------------------------------------------------------------------
def test_a_players_sleep_spares_allies(rin, kaito):
    caster = replace(rin, prepared_spells=(*rin.prepared_spells, "sleep"))
    _, f = two_against([caster, kaito], [("Goblin Warrior", "G4"), ("Goblin Warrior", "G5")], ("B4", "F5"))
    enc = f.enc
    enc.order = [caster.name, "Kaito", "goblin-warrior-1", "goblin-warrior-2"]
    enc._index, enc.current = 0, caster.name
    enc.start_turn()
    enc.rng = FixedRng([1] * 50)
    r = enc.cast(SRD, "sleep", at="G4")
    assert {o.target_id for o in r.outcomes} == {"goblin-warrior-1", "goblin-warrior-2"}


def test_bless_with_one_name_fills_the_other_places(cleric3, kaito, mira):
    sora = replace(cleric3, prepared_spells=("bless",))
    _, f = two_against([sora, kaito, mira], [("Goblin Warrior", "J8")], ("B4", "B5", "B6"))
    f.enc.order.sort(key=lambda n: n != sora.name)
    f.enc._index, f.enc.current = 0, sora.name
    f.plans[sora.name] = check_steps(f, "u1", [{"kind": "cast", "spell": "Bless", "target": "Kaito"}])
    text = "\n".join(resolve_round(f, SRD).lines)
    assert f"🙏 Kaito, {sora.name} and Mira are blessed" in text


# --- freed in time to act ------------------------------------------------------------------------------------------------
def held(f, me):
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    add_condition(me, "paralyzed")
    f.enc.concentration[foe.id] = Concentration(foe.id, "hold-person", "Hold Person", [(me.id, "paralyzed")], "wis", 99,
                                                True)
    return foe


def test_a_plan_in_case_you_are_freed(kaito, mira):
    _, f = two_against(grown(kaito, mira), [("Goblin Warrior", "C5")], ("B4", "B5"))
    enc, me = f.enc, f.enc.combatants["Mira"]
    foe = held(f, me)
    foe.hp = foe.max_hp = 90
    assert "Mira can still post a plan, in case someone frees them first." in round_prompt(f)
    f.plans["Kaito"] = check_steps(f, "u1", [{"kind": "dodge"}])
    assert everyone_planned(f)                                             # nobody waits for Mira's
    f.plans["Mira"] = check_steps(f, "u2", [attack("Goblin Warrior 1")])
    enc.order = ["Kaito", "Mira", foe.id]
    enc._index, enc.current = 0, "Kaito"
    real = enc.start_turn

    def start():
        if enc.current == "Mira":
            enc.end_concentration(foe.id)
        return real()
    enc.start_turn = start
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Mira attacks Goblin Warrior 1" in text and "comes to and takes the Dodge" not in text


def test_no_invitation_when_nobody_can_help(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    held(f, me)
    assert "in case someone frees" not in round_prompt(f)


def test_breaking_free_of_vines_that_are_gone(fighter1):
    from test_bot_abilities import play
    _, f, me = fight_with(fighter1, "H8")
    text = play(f, {"kind": "escape"})
    assert f"🌿 {me.name} is already free." in text and "Grappled by anyone" not in text


# --- a hold that holds no one --------------------------------------------------------------------------------------------
def test_shaking_off_a_hold_ends_the_concentration(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    foe = held(f, me)
    f.enc.concentration[foe.id].dc = 1
    f.enc.rng = random.Random(1)
    f.enc._repeat_saves(me.id)
    assert "paralyzed" not in me.conditions and foe.id not in f.enc.concentration


def test_waking_the_last_sleeper_ends_the_concentration(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    conc = f.enc.concentration[foe.id] = Concentration(foe.id, "sleep", "Sleep", [], "wis", 13)
    f.enc._fall_asleep(conc, me)
    f.enc._wakes(me)
    assert me.conscious and foe.id not in f.enc.concentration


# --- what the narrator hears ----------------------------------------------------------------------------------------------
def test_the_narrator_knows_a_sleeper_is_not_down(fighter1):
    from isekai_dm.bot.fights import fighter_line
    _, f, me = fight_with(fighter1, "H8")
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    conc = f.enc.concentration[foe.id] = Concentration(foe.id, "sleep", "Sleep", [], "wis", 13)
    f.enc._fall_asleep(conc, me)
    assert fighter_line(me) == f"{me.name}: {me.hp}/{me.max_hp} HP (asleep)"
    me.hp = 0
    assert fighter_line(me).endswith("HP (down)")
