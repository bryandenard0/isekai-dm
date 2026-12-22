"""The registry of class abilities (Plan 10b, Tasks 1-3)."""
import copy
import random
from dataclasses import replace

import pytest
from helpers import board_fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for, check_ability, find_ability, run_ability
from isekai_dm.gifts.library import find
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.spellcasting import SpellError

LAYOUT = {"size": [8, 8], "positions": {"goblin-1": "B4", "goblin-2": "B5"}, "party_start": ["A4", "A5"]}


def names(srd, ch):
    return [a.key for a in abilities_for(srd, ch)]


def arena(srd, ch, allies=(), monsters=None, layout=LAYOUT):

    enc, hero, foes = board_fight(srd, ch, [], layout, allies=allies, monsters=monsters)
    enc.rng = random.Random(3)
    enc.start_turn()
    return enc, hero, foes


def step(name, **kw):
    return {"kind": "ability", "name": name, **kw}


@pytest.mark.parametrize(("fixture", "expected"), [
    ("barbarian1", ["rage", "off-hand-attack"]),
    ("barbarian3", ["rage", "reckless-attack"]),
    ("mei1", ["bardic-inspiration"]),
    ("cleric1", []),
    ("cleric3", ["divine-spark", "turn-undead", "preserve-life"]),
    ("hana", []),
    ("hana2", ["wild-shape", "leave-wild-shape"]),
    ("hana3", ["wild-shape", "leave-wild-shape", "lands-aid"]),
    ("fighter1", ["second-wind"]),
    ("fighter3", ["second-wind", "action-surge"]),
    ("lin", ["unarmed-strike"]),
    ("lin3", ["unarmed-strike", "flurry-of-blows", "patient-defense", "step-of-the-wind"]),
    ("paladin1", ["lay-on-hands"]),
    ("paladin3", ["lay-on-hands", "divine-smite", "divine-sense", "sacred-weapon"]),
    ("ranger1", ["move-hunters-mark"]),
    ("ranger3", ["move-hunters-mark"]),
    ("rogue1", []),
    ("rogue3", ["cunning-action", "steady-aim"]),
    ("ren", ["innate-sorcery"]),
    ("ren2", ["innate-sorcery", "create-spell-slot", "convert-spell-slot", "quickened", "transmuted"]),
    ("akira", ["move-hex"]),
    ("akira3", ["fiendish-vigor", "move-hex"]),
    ("wizard3", []),
])
def test_each_class_sees_its_own_abilities(srd, request, fixture, expected):
    got = names(srd, request.getfixturevalue(fixture))
    assert [k for k in got if k not in ("off-hand-attack", "cleave")] == [
        k for k in expected if k not in ("off-hand-attack", "cleave")]


def test_two_light_weapons_and_a_cleaving_one(srd, rogue1, barbarian1):
    assert "off-hand-attack" in names(srd, replace(rogue1, weapons=("Kunai", "shortsword")))
    assert "off-hand-attack" not in names(srd, rogue1)
    greataxe = replace(barbarian1, weapons=("greataxe",), weapon_masteries=("greataxe",))
    assert "cleave" in names(srd, greataxe)
    assert "horde-breaker" not in names(srd, barbarian1)


def test_every_line_is_plain_and_short(srd, request):
    from isekai_dm.combat.abilities import _CLASS, _INVOKED, _META_LINES
    from isekai_dm.combat.reactions import REACTIONS
    from isekai_dm.rules.sorcery import METAMAGIC
    lines = [a.line for a in _CLASS] + [x[1] for x in _INVOKED.values()] + [*_META_LINES.values()]
    lines += [r.line for r in REACTIONS]
    assert set(_META_LINES) == set(METAMAGIC)
    assert all(0 < len(x) < 100 for x in lines), [x for x in lines if len(x) >= 100]


RUNS = [
    ("barbarian1", step("rage"), "enters a Rage"),
    ("mei1", step("bardic-inspiration", target="Mira"), "inspires Mira"),
    ("cleric3", step("divine-spark", target="goblin-1"), "radiant damage"),
    ("cleric3", step("divine-spark", target="Mira"), "regains"),
    ("cleric3", step("preserve-life"), "Mira regains"),
    ("hana2", step("wild-shape", option="Wolf"), "shifts into a Wolf"),
    ("hana3", step("lands-aid", target="goblin-1"), "necrotic damage"),
    ("fighter1", step("second-wind"), "regains"),
    ("lin", step("unarmed-strike", target="goblin-1"), "attacks Goblin Warrior"),
    ("lin3", step("flurry-of-blows", target="goblin-1", option="topple"), "attacks Goblin Warrior"),
    ("lin3", step("patient-defense"), "Patient Defense"),
    ("lin3", step("step-of-the-wind", option="focus"), "Step of the Wind"),
    ("paladin1", step("lay-on-hands", target="Mira"), "lays on hands"),
    ("paladin3", step("divine-sense"), "senses"),
    ("rogue3", step("steady-aim"), "Steady Aim"),
    ("rogue3", step("cunning-action", option="dash"), "dashes"),
    ("ren", step("innate-sorcery"), "Innate Sorcery"),
    ("ren2", step("create-spell-slot"), "level 1 spell slot"),
    ("akira3", step("fiendish-vigor"), "12 temporary HP"),
]


def _ready(srd, request, fixture):
    ch = request.getfixturevalue(fixture)
    mira = request.getfixturevalue("fighter1")
    enc, hero, foes = arena(srd, replace(ch, name="Hero"), allies=[mira])
    enc.combatants["Mira"].hp = 2
    hero.hp = max(1, hero.hp - 5)
    return enc, hero, foes


@pytest.mark.parametrize(("fixture", "s", "says"), RUNS)
def test_every_ability_runs(srd, request, fixture, s, says):
    enc, _hero, _ = _ready(srd, request, fixture)
    assert says in "\n".join(run_ability(enc, srd, s))


def _state(enc):
    return copy.deepcopy([(c.hp, c.temp_hp, c.character, c.effects, c.conditions) for c in enc.combatants.values()]), \
        copy.deepcopy(enc.turns), copy.deepcopy(enc._once_per_turn)


@pytest.mark.parametrize(("fixture", "s", "says"), RUNS)
def test_a_refusal_spends_nothing(srd, request, fixture, s, says):
    enc, hero, _ = _ready(srd, request, fixture)
    turn = enc.turns[hero.id]
    turn.action = turn.bonus_action = False
    before = _state(enc)
    with pytest.raises((ActionError, SpellError)):
        run_ability(enc, srd, s)
    assert _state(enc) == before


@pytest.mark.parametrize(("fixture", "s", "says"), RUNS)
def test_nothing_left_spends_nothing(srd, request, fixture, s, says):
    enc, hero, _ = _ready(srd, request, fixture)
    ch = hero.character
    a = find_ability(srd, ch, s["name"])
    if a.uses is None or s.get("option") in a.free_with:
        pytest.skip("not counted")
    hero.character = spend(srd, ch, a.uses, uses_left(srd, ch)[a.uses])
    before = _state(enc)
    with pytest.raises((ActionError, SpellError)):
        run_ability(enc, srd, s)
    assert _state(enc) == before
    with pytest.raises(ActionError, match="left"):
        check_ability(enc, srd, hero, s, lambda t: t, [])


def test_finding_a_name(srd, lin3, paladin3, fighter1):
    assert find_ability(srd, lin3, "flurry of blows").key == "flurry-of-blows"
    assert find_ability(srd, lin3, "Flurry").key == "flurry-of-blows"
    assert find_ability(srd, paladin3, "LAY ON HANDS").key == "lay-on-hands"
    assert find_ability(srd, paladin3, "smite").key == "divine-smite"
    with pytest.raises(ActionError, match=r"Mira has no Flurry\. Did you mean Second Wind"):
        find_ability(srd, fighter1, "Flurry")
    with pytest.raises(ActionError, match="Deflect Attacks is a reaction"):
        find_ability(srd, lin3, "deflect attacks")


def test_rage_again_keeps_it_burning(srd, barbarian1):
    enc, hero, _ = arena(srd, barbarian1)
    run_ability(enc, srd, step("rage"))
    enc.turns[hero.id].bonus_action = True
    assert run_ability(enc, srd, step("rage")) == ["Goro keeps the Rage burning."]


def test_defaults_for_healing(srd, paladin3, cleric3, fighter1):
    enc, hero, _ = arena(srd, paladin3, allies=[fighter1])
    mira = enc.combatants["Mira"]
    mira.hp -= 3
    run_ability(enc, srd, step("lay-on-hands", target="Mira"))
    assert mira.hp == mira.max_hp and uses_left(srd, hero.character)["lay-on-hands"] == 12
    enc, hero, _ = arena(srd, cleric3, allies=[fighter1])
    hero.hp, enc.combatants["Mira"].hp = 3, 1
    run_ability(enc, srd, step("preserve-life"))              # 15 HP: Mira first, then the Cleric
    assert enc.combatants["Mira"].hp == enc.combatants["Mira"].max_hp // 2 and hero.hp > 3


def test_turn_undead_finds_them(srd, cleric3):
    layout = {**LAYOUT, "positions": {"zombie-1": "B4", "zombie-2": "C4", "goblin-1": "B5"}}
    enc, _hero, _ = arena(srd, cleric3, layout=layout, monsters=[("zombie", "zombie-1"), ("zombie", "zombie-2"),
                                                                 ("goblin-warrior", "goblin-1")])
    assert len(run_ability(enc, srd, step("turn-undead"))) == 2
    enc, hero, _ = arena(srd, cleric3)
    with pytest.raises(ActionError, match="no Undead"):
        run_ability(enc, srd, step("turn-undead"))
    assert uses_left(srd, hero.character)["channel-divinity"] == 2


def test_horde_breaker_out_of_reach_spends_nothing(srd, ranger3):
    ch = replace(ranger3, hunters_prey="horde-breaker", weapons=("shortsword",))
    layout = {**LAYOUT, "positions": {"goblin-1": "B4", "goblin-2": "H8"}}
    enc, _hero, _ = arena(srd, ch, layout=layout)
    enc.attack(srd, "goblin-1", "shortsword")
    before = _state(enc)
    with pytest.raises(ActionError):
        run_ability(enc, srd, step("horde-breaker", target="goblin-2"))
    assert _state(enc) == before


# --- Tasks 2 and 3 ----------------------------------------------------------------------------------------
def test_a_smite_that_missed_spends_nothing(srd, paladin3):
    enc, hero, _ = arena(srd, paladin3)
    before = hero.character
    assert run_ability(enc, srd, step("divine-smite")) == [
        "Aria's Divine Smite needed a hit, so nothing was spent."]
    assert hero.character == before and enc.turns[hero.id].bonus_action
    enc._melee_hits[hero.id] = ("goblin-1", False)
    assert "smites" in run_ability(enc, srd, step("divine-smite"))[0]
    assert uses_left(srd, hero.character)["paladins-smite"] == 0 and hero.character.slots_expended == {}


def test_a_gift_on_a_hit(srd, fighter1):
    ch = replace(fighter1, gift_id=find("Ember Veins").id)
    enc, hero, _ = arena(srd, ch)
    assert find_ability(srd, ch, "gift").key == find_ability(srd, ch, "ember veins").key == "gift"
    assert "needed a hit" in run_ability(enc, srd, step("gift"))[0]
    enc._gift_hits[hero.id] = ("goblin-1", False)
    assert run_ability(enc, srd, step("gift"))[0].startswith("🌀 Ember Veins: +")
    with pytest.raises(ActionError, match="once per turn|no uses left|already down"):
        run_ability(enc, srd, step("gift"))
