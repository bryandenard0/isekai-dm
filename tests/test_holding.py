"""Spells that hold someone: Sleep, Entangle, Command and Spiritual Weapon, from either side (Plan 12, Task 4)."""
import random
from dataclasses import replace

import pytest
from helpers import board_fight
from test_bot_abilities import attack, fight_with, play
from test_monster_casting import SRD, foe_fight, saves

from isekai_dm.bot.fights import (
    FightError,
    can_plan,
    check_steps,
    end_fight,
    everyone_planned,
    resolve_round,
    round_prompt,
    waiting,
)
from isekai_dm.combat import ActionError, holding, spells
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import apply_hit
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.present.board_text import render_board_text
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError, slots_left

GOBS = [("goblin-warrior", "goblin-1"), ("goblin-warrior", "goblin-2")]
SPELLS = ("sleep", "entangle", "command", "spiritual-weapon", "bless")


def party_fight(ch, allies=(), g1="E4", g2="F5", dice=3):
    layout = {"size": [12, 8], "party_start": ["B4", "B5", "B6"], "terrain": {},
              "positions": {"goblin-1": g1, "goblin-2": g2}}
    enc, me, foes = board_fight(SRD, replace(ch, prepared_spells=SPELLS), [dice] * 400, layout, allies=allies,
                                monsters=GOBS)
    for f in foes:
        f.hp = f.max_hp = 90
    return enc, me, foes


def turn_of(enc, who):
    """Play on, with nobody doing anything, until `who` starts a turn. Returns that turn's opening lines."""
    while True:
        enc.end_turn()
        notes = enc.start_turn()
        if enc.current == who:
            return notes


# --- Sleep -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fails", [True, False])
def test_sleep_in_two_steps(wizard3, monkeypatch, fails):
    saves(monkeypatch, False)
    enc, _, (gob, other) = party_fight(wizard3)
    enc.cast(SRD, "sleep", at="E4", targets=["goblin-1"])
    assert "incapacitated" in gob.conditions and "drowsy" in gob.effects and "unconscious" not in gob.conditions
    assert not other.effects
    turn_of(enc, "goblin-1")
    enc.rng = FixedRng([1 if fails else 20, *[3] * 50])
    enc.end_turn()
    text = " ".join(enc.end_turn_notes)
    if fails:
        assert "asleep" in gob.effects and "unconscious" in gob.conditions and "falls asleep" in text
        enc.end_concentration("Rin")
    assert not {"asleep", "drowsy"} & gob.effects and not {"unconscious", "incapacitated"} & gob.conditions
    assert fails or "shakes off the Sleep" in text


def test_a_monsters_sleep(kaito, monkeypatch):
    saves(monkeypatch, False)
    monkeypatch.setattr(holding, "combatant_save", spells.combatant_save)        # the second save fails too
    enc, _, (me,) = foe_fight("Dust Mephit", [replace(kaito, species_index="human")])
    enc.monster_cast(SRD, "sleep", targets=["Kaito"], at="B4")
    turn_of(enc, "Kaito")
    enc.end_turn()
    assert "asleep" in me.effects and enc.is_over() is None


def asleep(enc, caster, *who):
    """Put creatures to sleep under `caster`'s spell, past the second save."""
    from isekai_dm.combat.encounter import Concentration
    conc = enc.concentration[caster] = Concentration(caster, "sleep", "Sleep", [], "wis", 13)
    for w in who:
        enc._fall_asleep(conc, enc.combatants[w])


def test_what_wakes_a_sleeper(wizard3, mira):
    enc, _, (gob, _) = party_fight(wizard3, [mira])
    asleep(enc, "Rin", "goblin-1")
    notes = enc.after_damage("goblin-1", apply_hit(gob, [(3, "slashing")]))
    assert "☀️ Goblin Warrior wakes." in notes and gob.conscious and "Rin" not in enc.concentration
    enc.concentration.clear()
    asleep(enc, "goblin-1", "Mira")
    asleep_too = enc.combatants["Mira"]
    with pytest.raises(ActionError, match="isn't asleep"):
        enc.shake_awake("goblin-2")
    assert enc.turns["Rin"].action
    assert enc.shake_awake("Mira") == "☀️ Rin shakes Mira awake." and asleep_too.conscious
    assert not enc.turns["Rin"].action


def test_a_sleeper_felled_stays_down(wizard3, mira):
    enc, _, _ = party_fight(wizard3, [mira])
    asleep(enc, "goblin-1", "Mira")
    who = enc.combatants["Mira"]
    enc.after_damage("Mira", apply_hit(who, [(who.hp, "slashing")]))
    assert "asleep" not in who.effects and "unconscious" in who.conditions and not who.conscious


def test_a_sleeping_side_is_still_in_the_fight(wizard3):
    enc, rin, gobs = party_fight(wizard3)
    asleep(enc, "goblin-1", "Rin")
    assert enc.is_over() is None
    asleep(enc, "Rin", "goblin-1", "goblin-2")
    assert enc.is_over() is None
    for g in gobs:
        g.knocked_out = True
        g.effects.discard("asleep")
    assert enc.is_over() == "party"
    rin.hp = 0
    gobs[0].knocked_out, gobs[0].conditions = False, set()
    assert enc.is_over() == "enemy"


def test_a_foe_goes_for_a_sleeper_only_when_no_one_else_is_up(wizard3, mira):
    enc, _, _ = party_fight(wizard3, [mira], g1="C4")
    asleep(enc, "goblin-2", "Rin")
    enc.current, enc._index = "goblin-1", 2
    assert any("attacks Mira" in line for line in enemy_turn(enc, SRD))
    asleep(enc, "goblin-2", "Rin", "Mira")
    enc.turns["goblin-1"].action = True
    assert any(" attacks " in line for line in enemy_turn(enc, SRD))


# --- Entangle --------------------------------------------------------------------------------------------------
def test_entangle(hana3, monkeypatch):
    saves(monkeypatch, False)
    enc, hana, (gob, other) = party_fight(replace(hana3, wild_forms=()), g2="L8")
    enc.cast(SRD, "entangle", at="B3")                                          # the caster stands in it too
    enc.concentration.clear(), enc.zones.clear()
    assert "restrained" not in hana.conditions
    enc.turns["Hana"].action = True
    enc._slot_spent.clear()
    r = enc.cast(SRD, "entangle", at="D3")
    assert [o.target_id for o in r.outcomes] == ["goblin-1"] and "restrained" in gob.conditions
    assert not other.conditions
    vines = next(z for z in enc.zones if z.kind == "vines")
    assert len(vines.squares) == 16 and enc.board.rough == vines.squares
    assert "vines" in render_board_text(enc, {})
    turn_of(enc, "goblin-1")
    enc.rng = FixedRng([1, *[3] * 9])
    assert "still caught" in " ".join(enc.escape_grapple(SRD)[1]) and "restrained" in gob.conditions
    enc.turns["goblin-1"].action = True
    enc.rng = FixedRng([20, *[3] * 9])
    result, lines = enc.escape_grapple(SRD)
    assert result.skill == "athletics" and result.dc == enc.concentration["Hana"].dc
    assert "breaks out of the vines" in " ".join(lines) and "restrained" not in gob.conditions
    assert enc.turns["goblin-1"].movement == gob.speed
    enc.end_concentration("Hana")
    assert not enc.zones and not enc.board.rough


def test_a_dryads_entangle(kaito, mira, monkeypatch):
    saves(monkeypatch, False)
    enc, _, heroes = foe_fight("Dryad", [kaito, mira], at="H4")
    enc.monster_cast(SRD, "entangle", at="A3")
    assert all("restrained" in h.conditions and "vines" in h.effects for h in heroes) and enc.board.rough
    enc.after_damage("caster", apply_hit(enc.combatants["caster"], [(200, "fire")]))
    assert not any(h.conditions for h in heroes) and not enc.board.rough


def test_a_tangled_foe_tears_free(hana3, monkeypatch):
    saves(monkeypatch, False)
    enc, _, (gob, _) = party_fight(replace(hana3, wild_forms=()))
    enc.cast(SRD, "entangle", at="D3")
    gob.attacks = [a for a in SRD.monster("goblin-warrior")["actions"] if a["name"] == "Scimitar"]
    turn_of(enc, "goblin-1")
    assert any("the vines" in line for line in enemy_turn(enc, SRD))


# --- Command ---------------------------------------------------------------------------------------------------
def test_command_is_grovel(cleric3, monkeypatch):
    saves(monkeypatch, False)
    enc, _, (gob, _) = party_fight(cleric3)
    r = enc.cast(SRD, "command", targets=["goblin-1"])
    assert "groveling" in gob.effects and "prone" not in gob.conditions and "Sora" not in enc.concentration
    assert any("will grovel" in n for n in r.notes)
    notes = turn_of(enc, "goblin-1")
    assert "prone" in gob.conditions and any("grovels" in n for n in notes)
    assert enc.turns["goblin-1"].movement == 0
    with pytest.raises(ActionError, match="grovels"):
        enc.use("action")
    assert enemy_turn(enc, SRD) == []
    enc.end_turn()
    assert "groveling" not in gob.effects
    turn_of(enc, "goblin-1")
    assert enc.turns["goblin-1"].action and enc.turns["goblin-1"].movement


def test_a_monsters_command(kaito, monkeypatch):
    saves(monkeypatch, False)
    enc, _, (me,) = foe_fight("Cultist Fanatic", [kaito], at="C4")
    enc.monster_cast(SRD, "command", targets=["Kaito"])
    turn_of(enc, "Kaito")
    assert "prone" in me.conditions and not enc.turns["Kaito"].action


# --- Spiritual Weapon --------------------------------------------------------------------------------------------
def test_spiritual_weapon_strikes_again(cleric3):
    enc, sora, _ = party_fight(cleric3, g2="L8")
    enc.cast(SRD, "spiritual-weapon", targets=["goblin-1"])
    left = slots_left(SRD, sora.character)
    turn_of(enc, "Sora")
    with pytest.raises(SpellError, match="20 feet a turn"):
        enc.cast(SRD, "spiritual-weapon", targets=["goblin-2"])
    r = enc.cast(SRD, "spiritual-weapon", targets=["goblin-1"])
    assert r.again and slots_left(SRD, sora.character) == left
    assert enc.turns["Sora"].action and not enc.turns["Sora"].bonus_action


def test_a_fanatics_weapon_strikes_again(kaito):
    enc, fanatic, _ = foe_fight("Cultist Fanatic", [kaito], at="C4")
    fanatic.spell_uses = {"Spiritual Weapon": 1, "hold-person": 0, "command": 0}
    enc.monster_cast(SRD, "spiritual-weapon", targets=["Kaito"])
    turn_of(enc, "caster")
    assert enc.monster_cast(SRD, "spiritual-weapon", targets=["Kaito"]).again          # none left, and none needed


# --- the round doesn't wait ----------------------------------------------------------------------------------------
def paralyzed(f, me):
    from isekai_dm.combat.encounter import Concentration
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    add_condition(me, "paralyzed")
    f.enc.concentration[foe.id] = Concentration(foe.id, "hold-person", "Hold Person", [(me.id, "paralyzed")], "wis", 99,
                                                True)


def test_the_round_does_not_wait(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    assert can_plan(f, me.name) and waiting(f) == [me.name] and not everyone_planned(f)
    paralyzed(f, me)
    assert not can_plan(f, me.name) and waiting(f) == [] and everyone_planned(f)
    assert f"💫 {me.name} is Paralyzed and can't act." in round_prompt(f)
    me.effects.add("groveling")
    with pytest.raises(FightError, match="grovel"):                  # that turn is lost whatever anyone does
        check_steps(f, "u1", [{"kind": "dodge"}])
    me.effects.discard("groveling")
    lines = resolve_round(f, SRD).lines
    assert lines.count(f"💫 {me.name} is Paralyzed and can't act.") == 1
    assert not any("hesitates" in line for line in lines)


def test_a_sleeping_player_is_told_and_woken_after(fighter1):
    store, f, me = fight_with(fighter1, "H8")
    asleep(f.enc, "goblin-warrior-1" if "goblin-warrior-1" in f.enc.combatants else next(
        c.id for c in f.enc.combatants.values() if c.side == "enemy"), me.id)
    assert everyone_planned(f) and f"💤 {me.name} is asleep" in round_prompt(f)
    assert end_fight(store, "g", f) == []
    assert store.character_of("g", "u1").current_hp == me.hp


def test_a_plan_made_too_late(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    f.plans[me.name] = check_steps(f, "u1", [{"kind": "move", "square": "B4"}, attack()])
    paralyzed(f, me)
    lines = resolve_round(f, SRD).lines
    assert [x for x in lines if me.name in x and "can't" in x] == [f"💫 {me.name} is Paralyzed and can't act."]


def test_help_wakes_an_ally(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    friend = replace(fighter1, name="Yuki")
    from isekai_dm.combat.combatant import from_character
    pal = from_character(SRD, friend)
    f.enc.combatants[pal.id] = pal
    f.enc.turns[pal.id] = type(f.enc.turns[me.id])(movement=30)
    f.enc.board.positions[pal.id] = f.enc.board.square("A5")
    asleep(f.enc, next(c.id for c in f.enc.combatants.values() if c.side == "enemy"), pal.id)
    text = play(f, {"kind": "help", "target": "Yuki"})
    assert f"☀️ {me.name} shakes Yuki awake." in text and pal.conscious


def test_someone_freed_before_their_turn_dodges(fighter1):
    _, f, me = fight_with(fighter1, "H8")
    f.enc.rng = random.Random(1)
    lines = _freed_mid_round(f, me)
    assert any(line == f"🛡️ {me.name} comes to and takes the Dodge action." for line in lines)


def _freed_mid_round(f, me):
    foe = next(c.id for c in f.enc.combatants.values() if c.side == "enemy")
    f.enc.order, f.enc._index, f.enc.current = [foe, me.id], 0, foe
    asleep(f.enc, foe, me.id)
    real = f.enc.start_turn

    def start():
        if f.enc.current == me.id:
            f.enc._wakes(me)
        return real()
    f.enc.start_turn = start
    return resolve_round(f, SRD).lines
