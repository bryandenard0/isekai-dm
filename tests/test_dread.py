"""The Hand of Dread: Black Magic and the Dread Hand (Plan 11c)."""
import pickle
from dataclasses import replace

import pytest
from helpers import board_fight, fight, next_turn_of
from test_bot_abilities import SRD, ability, attack, fight_with, play

from isekai_dm.bot.fights import FightError
from isekai_dm.combat import ActionError
from isekai_dm.combat.reactions import attack_with_reactions
from isekai_dm.gifts.library import find
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.levelup import level_up, level_up_summary
from isekai_dm.rules.rest import long_rest, short_rest
from isekai_dm.rules.spellcasting import SpellError, casting_ability, spell_ability, spell_attack_bonus, spell_save_dc

DARK = ("Eldritch Blast", "Chill Touch", "Hex")


@pytest.fixture
def dread(srd, rocco):
    def at(level=3, spells=DARK, **kw):
        ch = level_up(srd, rocco(2), subclass="Hand of Dread", dark_spells=spells)
        if level >= 4:
            ch = level_up(srd, ch, increase={"con": 2})
        return replace(level_up(srd, ch) if level >= 5 else ch, **kw)
    return at


# --- Black Magic --------------------------------------------------------------------------------------------
def test_dark_spells_use_constitution(srd, dread, akira3):
    ch = dread()
    assert ch.dark_spells == ("eldritch-blast", "chill-touch", "hex") and ch.ability_scores["con"] == 16
    assert spell_attack_bonus(srd, ch, "hex") == 5 and spell_save_dc(srd, ch, "hex") == 13
    assert spell_ability(srd, ch, "hex") == "con" and spell_ability(srd, akira3, "hex") == "cha"
    assert casting_ability(srd, ch) is None                              # the class still isn't a spellcaster
    enc, _, foes = fight(srd, ch, [12, 7])
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])
    assert r.outcomes[0].attack_bonus == 5 and foes[0].hp == foes[0].max_hp - 7


def test_a_dark_spell_with_a_save(srd, dread):
    enc, _, _ = fight(srd, dread(spells=("Eldritch Blast", "Minor Illusion", "Hideous Laughter")), [5])
    assert enc.cast(srd, "Hideous Laughter", targets=["goblin-1"], free=True).dc == 13


def test_the_dark_spell_is_free_once_per_long_rest(srd, dread):
    enc, me, _ = fight(srd, dread(), [])
    enc.cast(srd, "Hex", targets=["goblin-1"], free=True)
    assert uses_left(srd, me.character)["black-magic"] == 0
    next_turn_of(enc, me.id)
    for free in (True, False):
        with pytest.raises(SpellError, match="back after a Long Rest"):
            enc.cast(srd, "Hex", targets=["goblin-2"], free=free)
    tired = me.character
    assert uses_left(srd, short_rest(srd, tired, 0, FixedRng([])).character)["black-magic"] == 0
    assert uses_left(srd, long_rest(tired).character)["black-magic"] == 1


def test_the_free_casting_in_a_plan(srd, dread):
    _, f, me = fight_with(dread())
    text = play(f, {"kind": "cast", "spell": "Hex", "target": "Goblin Warrior 1"})
    assert "casts Hex" in text and uses_left(srd, me.character)["black-magic"] == 0
    assert "casts Hex (no slot)" in text and "level 1 slot" not in text


@pytest.mark.parametrize("spells, why", [
    ((), "two cantrips"), (("Eldritch Blast", "Hex"), "two cantrips"),
    (("Eldritch Blast", "Chill Touch", "Minor Illusion"), "two cantrips"),
    (("Eldritch Blast", "Fire Bolt", "Hex"), "Warlock"), (("Eldritch Blast", "Chill Touch", "Hold Person"), "level 1"),
    (("Eldritch Blast", "eldritch blast", "Hex"), "twice"),
    (("Eldritch Blast", "Chill Touch", "Hellish Rebuke"), "reaction"), (("Eldritch Blast", "Chill Touch", "Nope"), "Nope")])
def test_picking_dark_spells(srd, rocco, spells, why):
    with pytest.raises(CreationError, match=why):
        level_up(srd, rocco(2), subclass="Hand of Dread", dark_spells=spells)


def test_only_the_hand_picks_them(srd, rocco):
    with pytest.raises(CreationError, match="Hand of Dread"):
        level_up(srd, rocco(2), subclass="Sweet Science", dark_spells=DARK)
    assert spell_ability(srd, rocco(3), "hex") is None
    enc, _, _ = fight(srd, rocco(3), [])
    with pytest.raises(SpellError):
        enc.cast(srd, "Eldritch Blast", targets=["goblin-1"])


def test_swapping_a_dark_spell(srd, dread):
    three = dread()
    four = level_up(srd, three, increase={"con": 2}, replace_dark_spell=("Hex", "Bane"))
    assert four.dark_spells == ("eldritch-blast", "chill-touch", "bane")
    assert "Black Magic: Eldritch Blast, Chill Touch, Bane." in level_up_summary(srd, three, four)
    for swap, why in ((("Hex", "Mage Hand"), "level 1"), (("Bane", "Hex"), "isn't one of"),
                      (("Hex", "Hex"), "twice|already"), (("Chill Touch", "Fire Bolt"), "Warlock")):
        with pytest.raises(CreationError, match=why):
            level_up(srd, three, increase={"con": 2}, replace_dark_spell=swap)


def test_no_swap_while_learning_them(srd, rocco):
    with pytest.raises(CreationError, match="later level"):
        level_up(srd, rocco(2), subclass="Hand of Dread", dark_spells=DARK, replace_dark_spell=("Hex", "Bane"))


def test_a_character_saved_without_dark_spells_loads(rocco, dread):
    old = rocco(3).to_dict()
    del old["dark_spells"]
    assert Character.from_dict(old).dark_spells == ()
    assert Character.from_dict(dread().to_dict()) == dread()


# --- the Dread Hand -----------------------------------------------------------------------------------------
FIST = "Unarmed Strike"
NEAR = {"within_5ft": True, "ranged": False}


def raised(srd, ch, rolls=(), **kw):
    """A fight with the Dread Hand up, on the Pugilist's next turn, their reaction ready."""
    enc, me, foes = fight(srd, ch, [], **kw)
    for f in foes:
        f.hp = f.max_hp = 300
    enc.dread_hands[me.id] = enc.round + 10
    next_turn_of(enc, me.id)
    enc.rng = FixedRng(list(rolls))
    return enc, me, foes


def test_the_hand_rises_with_an_attack(srd, dread):
    enc, me, _ = fight(srd, dread(), [15, 3, 6])
    r = enc.attack(srd, "goblin-1", FIST, dread_hand=True, **NEAR)
    assert "monstrous" in r.notes[0] and r.damage.taken == 6 + 2          # already counts for this punch
    assert uses_left(srd, me.character)["dread-hand"] == 0 and enc.turns[me.id].bonus_action
    with pytest.raises(ActionError, match="already raised"):
        enc._dread_ready(srd, me)
    _, f, me = fight_with(dread(5))
    with pytest.raises(FightError, match="attack"):
        play(f, ability("dread-hand"), ability("bonus-punch", target="Goblin Warrior 1"))
    text = play(f, ability("dread-hand"), attack(weapon=FIST), attack(weapon=FIST), ac=1)
    assert text.count("monstrous") == 1 and uses_left(SRD, me.character)["dread-hand"] == 0
    with pytest.raises(ActionError, match="doesn't have"):
        enc2, _, _ = fight(srd, dread(subclass="sweet-science"), [])
        enc2.attack(srd, "goblin-1", FIST, dread_hand=True, **NEAR)


def test_it_lasts_three_rounds(srd, dread):
    enc, me, _ = fight(srd, dread(), [10] * 400)
    enc.attack(srd, "goblin-1", FIST, dread_hand=True, **NEAR)
    for _ in range(2):
        next_turn_of(enc, me.id)
    assert me.id in enc.dread_hands
    next_turn_of(enc, me.id)
    assert me.id not in enc.dread_hands
    assert uses_left(srd, short_rest(srd, me.character, 0, FixedRng([])).character)["dread-hand"] == 1


def test_the_better_damage_roll_is_kept(srd, dread):
    enc, _, _ = raised(srd, dread(), [15, 3, 7])
    r = enc.attack(srd, "goblin-1", FIST, **NEAR)
    assert "Dread Hand: rolled 3 and 7, kept 7." in r.notes and r.damage.taken == 7 + 2
    enc, _, _ = raised(srd, dread(), [20, 1, 2, 5, 6])                     # a critical hit rolls all its dice twice
    assert enc.attack(srd, "goblin-1", FIST, **NEAR).damage.taken == 11 + 2
    enc, _, _ = raised(srd, dread(5), [15])                                # a Haymaker has nothing left to roll
    r = enc.attack(srd, "goblin-1", FIST, haymaker=True, **NEAR)
    assert r.damage.taken == 10 + 2 and not any("rolled" in n for n in r.notes)


def test_the_first_miss_each_turn_is_rolled_again(srd, dread):
    enc, me, _ = raised(srd, dread(5), [2, 16, 3, 7, 4])
    r = enc.attack(srd, "goblin-1", FIST, **NEAR)
    assert r.hit and any("2 becomes 16" in n for n in r.notes)
    assert not enc.attack(srd, "goblin-1", FIST, **NEAR).hit               # the second miss stays a miss
    enc.rng = FixedRng([10] * 40)
    next_turn_of(enc, me.id)
    enc.rng = FixedRng([5, 1])
    r = enc.attack(srd, "goblin-1", FIST, **NEAR)
    assert not r.hit and r.roll.natural == 1                               # worse, and it stands


def test_only_unarmed_strikes_benefit(srd, dread):
    enc, _, _ = raised(srd, dread(), [2])
    assert not enc.attack(srd, "goblin-1", "Club", **NEAR).hit
    enc, _, _ = raised(srd, dread(), [15, 4])
    assert enc.attack(srd, "goblin-1", "Club", **NEAR).damage.taken == 6
    enc, _, _ = raised(srd, dread(), [2])
    assert not enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]).outcomes[0].hit


def goblin_hits(srd, ch, rolls, *, off=(), hp=None, weapon="Scimitar", **near):
    enc, me, foes = raised(srd, ch)
    enc.auto_reactions = {me.id: list(off)}
    enc.end_turn()
    enc.start_turn()
    me.hp = hp or me.hp
    enc.rng = FixedRng(list(rolls))
    r = attack_with_reactions(enc, srd, me.id, weapon, **{**NEAR, **near})
    return enc, me, foes[0], r


def test_revenging_strike(srd, dread):
    enc, me, foe, r = goblin_hits(srd, dread(), [15, 3, 15, 4, 6])
    assert foe.hp == 300 - 8 and not enc.turns[me.id].reaction
    assert "↩️ Rocco strikes back." in r.notes and (me.id, "revenging-strike") in enc.reacted
    enc, me, foe, _ = goblin_hits(srd, dread(), [2])                       # a miss
    assert foe.hp == 300 and enc.turns[me.id].reaction
    _, _, foe, _ = goblin_hits(srd, dread(), [15, 3], weapon="Shortbow", within_5ft=False, ranged=True)
    assert foe.hp == 300
    _, me, foe, _ = goblin_hits(srd, dread(), [15, 3], hp=1)               # it drops them
    assert me.down and foe.hp == 300
    _, _, foe, _ = goblin_hits(srd, dread(), [15, 3], off=("revenging-strike",))
    assert foe.hp == 300


def test_revenging_strike_needs_the_reaction_and_reach(srd, dread):
    enc, me, foes = raised(srd, dread())
    enc.auto_reactions = {me.id: []}
    enc.end_turn()
    enc.start_turn()
    enc.turns[me.id].reaction = False
    enc.rng = FixedRng([15, 3])
    attack_with_reactions(enc, srd, me.id, "Scimitar", **NEAR)
    assert foes[0].hp == 300
    layout = {"size": [8, 8], "terrain": {}, "party_start": ["A4"], "light": "bright", "positions": {"ogre-1": "C4"}}
    enc, me, [foe] = board_fight(srd, dread(), [], layout, monsters=[("bugbear-warrior", "ogre-1")])
    enc.dread_hands[me.id] = 10
    enc.auto_reactions = {me.id: []}
    enc.end_turn()
    enc.start_turn()
    enc.rng = FixedRng([15, 3, 3, 3, 3])
    action = next(a["name"] for a in srd.monster("bugbear-warrior")["actions"] if "10 ft" in a["desc"])
    hp = foe.hp
    assert attack_with_reactions(enc, srd, me.id, action).hit
    assert foe.hp == hp and enc.turns[me.id].reaction


def test_one_reaction_per_hit(srd, dread):
    ch = dread()
    enc, me, foe, _ = goblin_hits(srd, ch, [15, 3, 15, 4, 6], hp=8)        # Bloodied, with Moxie left: the punch
    assert foe.hp == 292 and uses_left(srd, me.character)["bloodied-but-unbowed"] == 1
    assert [k for _, k in enc.reacted] == ["revenging-strike"]
    dry = replace(ch, resources_spent={"moxie": 2})
    enc, me, foe, _ = goblin_hits(srd, dry, [15, 3])                       # no Moxie: it comes back first
    assert foe.hp == 300 and uses_left(srd, me.character)["moxie"] == 2
    assert [k for _, k in enc.reacted] == ["bloodied-but-unbowed"]


def test_a_gift_that_changes_the_roll_and_the_reroll_both_work(srd, dread):
    enc, _, _ = raised(srd, dread(gift_id=find("Second Glance").id), [2, 3, 16, 4, 5])
    r = enc.attack(srd, "goblin-1", FIST, gift=True, **NEAR)
    assert r.hit and any("2 becomes 3" in n for n in r.notes) and any("3 becomes 16" in n for n in r.notes)


def test_a_fight_saved_without_dread_hands_loads(srd, dread):
    enc, _, _ = fight(srd, dread(), [])
    del enc.__dict__["dread_hands"]
    assert pickle.loads(pickle.dumps(enc)).dread_hands == {}


@pytest.mark.parametrize("off", [[], ["revenging-strike"]])
def test_out_of_reach_the_other_answer_isnt_held_back(srd, dread, off):
    """A long reach leaves no one to punch, so Bloodied But Unbowed doesn't wait for a punch that can't come."""
    layout = {"size": [8, 8], "terrain": {}, "party_start": ["A4"], "light": "bright", "positions": {"ogre-1": "C4"}}
    enc, me, _ = board_fight(srd, dread(), [], layout, monsters=[("bugbear-warrior", "ogre-1")])
    enc.dread_hands[me.id], enc.auto_reactions = 10, {me.id: off}
    enc.end_turn()
    enc.start_turn()
    me.hp, enc.rng = 11, FixedRng([15, 3, 3, 3, 3])
    long = next(a["name"] for a in srd.monster("bugbear-warrior")["actions"] if "10 ft" in a["desc"])
    attack_with_reactions(enc, srd, me.id, long)
    assert 0 < me.hp < 11 and [k for _, k in enc.reacted] == ["bloodied-but-unbowed"]
