"""Level 3 spells and the casters' level 5 features in a fight (Plan 11, Task 6)."""
from dataclasses import replace

import pytest
from helpers import board_fight, next_turn_of
from test_bot_abilities import SRD, ability, fight_with, play

from isekai_dm.bot.fights import FightError
from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import combatant_save as real_save
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.rest import long_rest, short_rest
from isekai_dm.rules.spellcasting import SpellError, slots_left
from isekai_dm.srd.spell_profiles import damage_dice, spell_profile

pytestmark = pytest.mark.usefixtures("no_feats")
GOBS = [("goblin-warrior", "goblin-1"), ("goblin-warrior", "goblin-2"), ("goblin-warrior", "goblin-3")]
SPELLS = ("fireball", "lightning-bolt", "call-lightning", "spirit-guardians", "mass-healing-word", "vampiric-touch",
          "fear", "hypnotic-pattern", "slow", "counterspell", "revivify")


def at5(ch, **kw):
    return replace(ch, level=5, prepared_spells=SPELLS, **kw)


def lay(g1="E4", g2="F4", g3="L8", party=("B4",)):
    return {"size": [12, 8], "party_start": list(party), "terrain": {},
            "positions": {"goblin-1": g1, "goblin-2": g2, "goblin-3": g3}}


def battle(ch, layout=None, allies=(), dice=1):
    enc, me, gobs = board_fight(SRD, ch, [dice] * 400, layout or lay(), allies=allies, monsters=GOBS)
    for g in gobs:
        g.hp = g.max_hp = 90
    return enc, me, gobs


def saves(monkeypatch, ok):
    def fixed(c, a, dc, rng, **kw):
        return replace(real_save(c, a, dc, rng, **kw), success=ok, auto_fail=False)
    for m in ("spells", "encounter", "lasting", "cleric"):
        monkeypatch.setattr(f"isekai_dm.combat.{m}.combatant_save", fixed)


def slots(c):
    return slots_left(SRD, c.character)


def test_fireball_and_lightning_bolt():
    for name, shape in (("fireball", ("sphere", 20)), ("lightning-bolt", ("line", 100))):
        p = spell_profile(SRD, name)
        assert (p.save_ability, p.half_on_success, p.area) == ("dex", True, shape)
        assert [damage_dice(p, slot_level=n, character_level=7) for n in (3, 4)] == ["8d6", "9d6"]


def test_fireball_catches_and_costs(wizard3, monkeypatch):
    saves(monkeypatch, False)
    enc, me, gobs = battle(at5(wizard3))
    enc.cast(SRD, "fireball", at="H4")
    assert [90 - g.hp for g in gobs] == [8, 8, 8] and slots(me)[3] == 1


def test_call_lightning_strikes_again_without_a_slot(hana3, monkeypatch):
    saves(monkeypatch, False)
    enc, me, gobs = battle(at5(hana3))
    r = enc.cast(SRD, "call-lightning", at="F4")
    assert [90 - g.hp for g in gobs] == [3, 3, 0] and r.concentration_started and slots(me)[3] == 1
    with pytest.raises(ActionError):
        enc.cast(SRD, "call-lightning", at="F4")               # it takes an action each time
    next_turn_of(enc, me.id)
    r = enc.cast(SRD, "call-lightning", at="L8")
    assert [90 - g.hp for g in gobs] == [3, 3, 3] and slots(me)[3] == 1 and r.again
    assert enc.concentration[me.id].spell == "call-lightning"


def test_call_lightning_keeps_its_slot_level(hana3, monkeypatch):
    saves(monkeypatch, True)
    enc, me, gobs = battle(replace(at5(hana3), level=7))
    enc.cast(SRD, "call-lightning", at="F4", slot_level=4)
    assert 90 - gobs[0].hp == 2                                # 4d10 of ones, halved
    next_turn_of(enc, me.id)
    enc.cast(SRD, "call-lightning", at="F4")
    assert 90 - gobs[0].hp == 4 and slots(me)[4] == 0


def test_vampiric_touch_heals_half_and_repeats(wizard3):
    enc, me, gobs = battle(at5(wizard3), lay("C4"), dice=6)
    me.hp = 5
    gobs[0].ac = 1
    enc.cast(SRD, "vampiric-touch", targets=["goblin-1"])
    assert gobs[0].hp == 90 - 18 and me.hp == 14
    next_turn_of(enc, me.id)
    me.hp = 5
    left = slots(me)
    enc.cast(SRD, "vampiric-touch", targets=["goblin-1"])
    assert me.hp == 14 and slots(me) == left
    next_turn_of(enc, me.id)
    with pytest.raises(SpellError, match="range"):
        enc.cast(SRD, "vampiric-touch", targets=["goblin-3"])


def test_mass_healing_word(cleric3, fighter3, rogue3):
    enc, me, _ = battle(at5(cleric3), lay(party=("B4", "B5", "B6")), allies=(fighter3, rogue3))
    for c in (me, enc.combatants["Mira"], enc.combatants["Kaito"]):
        c.hp = 1
    r = enc.cast(SRD, "mass-healing-word", targets=[me.id, "Mira", "Kaito"])
    assert len(r.outcomes) == 3 and enc.turns[me.id].action and not enc.turns[me.id].bonus_action


def test_fear_frightens_and_drives_away(wizard3, monkeypatch):
    saves(monkeypatch, False)
    enc, me, gobs = battle(at5(wizard3), lay("C4", "D4"))
    enc.cast(SRD, "fear", aim="E")
    assert all("frightened" in g.conditions for g in gobs[:2]) and "frightened" not in gobs[2].conditions
    enc.end_turn()
    enc.start_turn()
    before = enc.board.distance_between(me.id, "goblin-1")
    text = "\n".join(enemy_turn(enc, SRD))
    assert "flees" in text and "attacks" not in text and enc.board.distance_between(me.id, "goblin-1") > before
    assert not enc.turns["goblin-1"].action


def test_fear_ends_only_out_of_sight(wizard3, monkeypatch):
    saves(monkeypatch, False)
    enc, _, gobs = battle(at5(wizard3), lay("C4", "D4"))
    enc.cast(SRD, "fear", aim="E")
    saves(monkeypatch, True)
    enc.end_turn()
    enc.start_turn()
    enc.end_turn()                                            # in plain sight: no save
    assert "frightened" in gobs[0].conditions
    enc.start_turn()
    monkeypatch.setattr("isekai_dm.combat.lasting.can_see", lambda *a: False)
    enc.end_turn()
    assert "frightened" not in gobs[1].conditions


def test_hypnotic_pattern(wizard3, monkeypatch):
    saves(monkeypatch, False)
    enc, me, gobs = battle(at5(wizard3))
    enc.cast(SRD, "hypnotic-pattern", at="E4")
    assert all({"charmed", "incapacitated"} <= g.conditions for g in gobs[:2])
    enc.end_turn()
    enc.start_turn()
    assert enc.turns["goblin-1"].movement == 0 and "Incapacitated" in "\n".join(enemy_turn(enc, SRD))
    next_turn_of(enc, me.id)
    from isekai_dm.combat.hp import apply_hit
    enc.after_damage("goblin-1", apply_hit(gobs[0], [(1, "fire")]))
    assert not gobs[0].conditions & {"charmed", "incapacitated"} and "charmed" in gobs[1].conditions
    enc.end_concentration(me.id)
    assert not gobs[1].conditions & {"charmed", "incapacitated"} and not gobs[1].effects


def test_slow(wizard3, monkeypatch):
    saves(monkeypatch, False)
    enc, me, gobs = battle(at5(wizard3))
    ac, dex = gobs[0].ac, gobs[0].save_bonuses["dex"]
    enc.cast(SRD, "slow", at="D2")
    assert (gobs[0].ac, gobs[0].save_bonuses["dex"]) == (ac - 2, dex - 2) and not enc.turns["goblin-1"].reaction
    enc.end_turn()
    enc.start_turn()
    t = enc.turns["goblin-1"]
    assert t.movement == 15 and not t.reaction
    enc.use("action")
    assert not t.bonus_action
    enc.end_turn()                                            # the save fails again
    assert gobs[0].ac == ac - 2
    saves(monkeypatch, True)
    enc.start_turn()
    enc.end_turn()
    assert gobs[1].ac == ac and "slow-spell" not in gobs[1].effects
    enc.end_concentration(me.id)
    assert (gobs[0].ac, gobs[0].save_bonuses["dex"]) == (ac, dex)


def test_slow_spares_the_party(wizard3, fighter3, monkeypatch):
    saves(monkeypatch, False)
    enc, _, gobs = battle(at5(wizard3), lay(party=("B4", "D4")), allies=(fighter3,))
    r = enc.cast(SRD, "slow", at="D2")
    assert {o.target_id for o in r.outcomes} == {"goblin-1", "goblin-2"} and gobs[0].effects


# --- Spirit Guardians --------------------------------------------------------------------------------------
def test_spirit_guardians_hurts_who_enters_or_stays(cleric3, monkeypatch):
    saves(monkeypatch, False)
    enc, _me, gobs = battle(at5(cleric3), lay("G4", "D4"))
    enc.cast(SRD, "spirit-guardians")
    assert [g.hp for g in gobs] == [90, 90, 90]                 # casting it hurts no one yet
    enc.end_turn()
    enc.start_turn()                                            # goblin-1 walks in
    r = enc.move(SRD, "E4", confirm=True)
    assert gobs[0].hp == 87 and any("Spirit Guardians" in n for n in r.notes)
    enc.end_turn()                                              # and ends its turn there: only one save a turn
    assert gobs[0].hp == 87
    enc.start_turn()
    assert enc.turns["goblin-2"].movement == 15                 # it started inside: half Speed
    enc.end_turn()
    assert gobs[1].hp == 87 and any("Spirit Guardians" in n for n in enc.end_turn_notes)


def test_spirit_guardians_moves_with_the_cleric(cleric3, fighter3, monkeypatch):
    saves(monkeypatch, True)
    enc, _me, gobs = battle(at5(cleric3), lay("H4", "L1", party=("B4", "C5")), allies=(fighter3,))
    enc.cast(SRD, "spirit-guardians")
    enc.move(SRD, "E4", confirm=True)
    assert gobs[0].hp == 89 and enc.combatants["Mira"].hp == enc.combatants["Mira"].max_hp
    enc.move(SRD, "D4", confirm=True)
    enc.move(SRD, "E4", confirm=True)
    assert gobs[0].hp == 89                                     # once a turn


def test_spirit_guardians_ends_with_concentration(cleric3):
    enc, me, gobs = battle(at5(cleric3), lay("D4"))
    enc.cast(SRD, "spirit-guardians")
    enc.end_concentration(me.id)
    enc.end_turn()
    enc.start_turn()
    enc.end_turn()
    assert gobs[0].hp == 90


# --- refusals -------------------------------------------------------------------------------------------------
def test_counterspell_and_revivify_are_refused_unspent(cleric3, wizard3, fighter3):
    enc, me, _ = battle(at5(wizard3))
    before = slots(me)
    with pytest.raises(SpellError, match="no foe casts spells yet"):
        enc.cast(SRD, "counterspell", targets=["goblin-1"])
    assert slots(me) == before and enc.turns[me.id].reaction
    enc, me, _ = battle(at5(cleric3), lay(party=("B4", "B5")), allies=(fighter3,))
    mira = enc.combatants["Mira"]
    with pytest.raises(SpellError, match="isn't dead"):
        enc.cast(SRD, "revivify", targets=["Mira"])
    mira.hp, mira.dead, mira.died_round = 0, True, 1
    with pytest.raises(SpellError, match="diamond"):
        enc.cast(SRD, "revivify", targets=["Mira"])
    enc.round = 12
    with pytest.raises(SpellError, match="Too late"):
        enc.cast(SRD, "revivify", targets=["Mira"])
    assert enc.turns[me.id].action and slots(me)[3] == 2


# --- class features ---------------------------------------------------------------------------------------------
def test_font_of_inspiration(mei3, fighter3):
    ch = replace(mei3, level=5, resources_spent={"bardic-inspiration": 3})
    assert "bardic-inspiration" not in short_rest(SRD, ch, 0, None).character.resources_spent
    assert short_rest(SRD, replace(ch, level=4), 0, None).character.resources_spent == {"bardic-inspiration": 3}
    enc, me, _ = battle(ch)
    before = uses_left(SRD, ch)["bardic-inspiration"]
    assert "Bardic Inspiration" in enc.regain_inspiration(SRD)
    assert uses_left(SRD, me.character)["bardic-inspiration"] == before + 1 and slots(me)[1] == 3
    enc, me, _ = battle(replace(ch, resources_spent={}))
    with pytest.raises(ActionError, match="every"):
        enc.regain_inspiration(SRD)


def test_sear_undead(cleric3, monkeypatch):
    saves(monkeypatch, False)
    foes = [("zombie", "zombie-1"), ("zombie", "zombie-2")]
    layout = {"size": [12, 8], "party_start": ["B4"], "terrain": {}, "positions": {"zombie-1": "D4", "zombie-2": "E4"}}
    enc, me, dead = board_fight(SRD, at5(cleric3), [4] * 40, layout, monsters=foes)
    wis = (me.ability_scores["wis"] - 10) // 2
    hp = dead[0].hp
    text = "\n".join(enc.turn_undead(SRD, ["zombie-1", "zombie-2"]))
    assert [hp - z.hp for z in dead] == [4 * wis] * 2 and "radiant" in text.lower()
    assert all("incapacitated" in z.conditions and z.id in enc.turned for z in dead)


def test_wild_resurgence(hana3):
    spent = at5(hana3, resources_spent={"wild-shape": 2})
    enc, me, _ = battle(spent)
    enc.wild_resurgence(SRD, "wild-shape")
    assert uses_left(SRD, me.character)["wild-shape"] == 1 and slots(me)[1] == 3
    with pytest.raises(ActionError, match="no uses"):
        enc.wild_resurgence(SRD, "wild-shape")
    enc, me, _ = battle(at5(hana3))
    enc.wild_resurgence(SRD, "spell-slot")
    assert slots(me)[1] == 5 and uses_left(SRD, me.character)["wild-shape"] == 1
    with pytest.raises(ActionError, match="Long Rest"):
        enc.wild_resurgence(SRD, "spell-slot")


def test_wild_resurgence_then_wild_shape_in_one_plan(hana3):
    _, f, _me = fight_with(at5(hana3, resources_spent={"wild-shape": 2}), "F4")
    form = SRD.monster(hana3.wild_forms[0])["name"]
    with pytest.raises(FightError, match="no uses"):
        play(f, ability("wild-shape", option=form))
    text = play(f, ability("wild-resurgence", option="wild-shape"), ability("wild-shape", option=form))
    assert "shifts into" in text and "⛔" not in text


def test_regain_inspiration_then_inspire_in_one_plan(mei3):
    ch = replace(mei3, level=5, resources_spent={"bardic-inspiration": uses_left(SRD, mei3)["bardic-inspiration"]})
    _, f, _ = fight_with(ch, "F4")
    text = play(f, ability("regain-inspiration"), {"kind": "dodge"})
    assert "⛔" not in text and "one use of Bardic Inspiration" in text


def test_sorcerous_restoration(ren3):
    ch = replace(ren3, level=5, resources_spent={"sorcery-points": 4})
    r = short_rest(SRD, ch, 0, None)
    assert r.character.resources_spent == {"sorcery-points": 2, "sorcerous-restoration": 1}
    assert any("Sorcerous Restoration" in n for n in r.notes)
    again = short_rest(SRD, r.character, 0, None).character
    assert again.resources_spent["sorcery-points"] == 2
    assert long_rest(again).character.resources_spent == {}


def test_faithful_steed(paladin3):
    enc, me, _ = battle(replace(paladin3, level=5))
    enc.cast(SRD, "find-steed", free=True)
    assert slots(me)[2] == 2 and uses_left(SRD, me.character)["faithful-steed"] == 0
    next_turn_of(enc, me.id)
    with pytest.raises(SpellError, match="Faithful Steed"):
        enc.cast(SRD, "find-steed", free=True)


# --- in Discord -------------------------------------------------------------------------------------------------
def cast(spell, **kw):
    return {"kind": "cast", "spell": spell, **kw}


def test_discord_casts(cleric3, hana3, paladin3):
    _, f, me = fight_with(at5(cleric3))
    me.hp = 1
    text = play(f, cast("Mass Healing Word"))                     # no target: whoever is hurt
    assert "⛔" not in text and "regains" in text
    _, f, me = fight_with(at5(hana3), "F4")
    play(f, cast("Call Lightning", square="F4"))
    assert slots(me)[3] == 1
    if me.id in f.enc.concentration:
        text = play(f, cast("Call Lightning", square="F4"))
        assert slots(me)[3] == 1 and "no new slot" in text
    _, f, me = fight_with(replace(paladin3, level=5), "F4")
    assert "⛔" not in play(f, cast("Find Steed")) and slots(me)[2] == 2


def test_only_the_first_ray_gains_from_a_resisted_stunning_strike(wizard3):
    enc, _me, gobs = battle(replace(at5(wizard3), prepared_spells=("scorching-ray",)))
    gobs[0].effects.add("staggered")
    out = enc.cast(SRD, "scorching-ray", targets=[gobs[0].id])
    reeling = [any("reeling" in r for r in o.notes) for o in out.outcomes]
    assert reeling == [True, False, False] and "staggered" not in gobs[0].effects
