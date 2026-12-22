"""Dog and Hound: a dog that fights beside its owner (Plan 11c, Tasks 4 to 6)."""
import pickle
import random
from dataclasses import replace

import pytest
from test_bot_abilities import SRD, ability, attack, first

from isekai_dm.bot.fights import FightError, check_steps, end_fight, resolve_round, start_fight
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hound import from_hound
from isekai_dm.combat.hp import apply_damage, heal
from isekai_dm.gifts.library import find
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import uses_left, wild_shape_forms
from isekai_dm.rules.hound import hound_max_hp, new_hound, revive
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.rest import long_rest, short_rest

DOG = "Rocco's hound"


@pytest.fixture
def owner(rocco):
    def at(level=3, **kw):
        return replace(rocco(level, "Dog and Hound"), **kw)
    return at


def fight(ch, *squares, allies=(), start=("A4", "A6", "A8"), graduated=False, monster="Goblin Warrior", tough=True,
          kind="tutorial", seed=5, terrain=None):
    """A fight with the hound's owner first; `allies` join them. Enemies have 90 HP unless `tough` is off."""
    store = SqliteStore()
    party = [ch, *allies]
    for i, c in enumerate(party):
        store.save_character("g", f"u{i + 1}", c)
        if graduated:
            change_profile(store, "g", c.name, lambda p: p.update(graduated=True))
        if i == 0:
            create_party(store, "g", "u1", "Lanterns")
        else:
            invite(store, "g", "u1", f"u{i + 1}")
            join(store, "g", f"u{i + 1}", "Lanterns")
        here(store, "g", f"u{i + 1}", 0.0)
    squares = squares or ("C4",)
    spec = {"enemies": [{"monster": monster, "count": len(squares), "squares": list(squares)}], "size": [8, 8],
            "terrain": terrain or {}, "party_start": list(start), "light": "bright", "surprise": "none", "reason": "!"}
    f = start_fight(SRD, store, "g", "Lanterns", spec, random.Random(seed), 1.0, kind=kind)
    first(f, ch.name)
    if tough:
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.hp = c.max_hp = 90
    return store, f, f.enc.combatants[ch.name], f.enc.hound_of(ch.name)


def turn(f, *steps):
    """The owner's turn only: the lines."""
    from isekai_dm.bot.fights import _fighter_turn, _hound_turn
    f.enc.start_turn()
    f.plans["Rocco"] = check_steps(f, "u1", list(steps)) if steps else []
    return "\n".join([*_fighter_turn(f, SRD, f.enc.actor), *_hound_turn(f, SRD)])


# --- Task 4: a hound at your side --------------------------------------------------------------------------------
@pytest.mark.parametrize(("level", "pb", "hp"), [(3, 2, 20), (4, 2, 25), (5, 3, 30)])
def test_the_hounds_numbers(owner, level, pb, hp):
    ch = replace(owner(level), ability_scores={**owner(level).ability_scores, "con": 16})
    dog = from_hound(SRD, ch, protected=False)
    assert (dog.id, dog.name, dog.owner, dog.side) == (DOG, "Biscuit", "Rocco", "party")
    assert (dog.ac, dog.max_hp, dog.hp, dog.speed) == (15, hp, hp, 40)
    assert dog.ability_scores == {"str": 14, "dex": 14, "con": 15, "int": 3, "wis": 12, "cha": 13}
    want = {a: m + pb for a, m in {"str": 2, "dex": 2, "con": 3, "int": -4, "wis": 1, "cha": 1}.items()}
    assert dog.save_bonuses == want and dog.check_bonuses == want and dog.grip_dc == 11 + pb
    [bite] = dog.attacks
    assert (bite["name"], bite["attack_bonus"], bite["damage"][0]["damage_dice"]) == ("Bite", 3 + pb, "2d4+5")
    assert bite["damage"][0]["damage_type"]["index"] == "piercing"


def test_the_record_is_found_but_never_listed(owner):
    record = SRD.monster(from_hound(SRD, owner(), protected=False).monster_index)
    assert record["type"] == "beast" and record["size"] == "Medium" and record["senses"]["darkvision"] == "60 ft."
    assert record["index"] not in {m["index"] for m in SRD.monsters()} | wild_shape_forms(SRD, 5)
    with pytest.raises(FightError, match="isn't an enemy"):
        fight(owner(), monster=record["name"])


def test_it_starts_beside_its_owner(owner):
    from isekai_dm.bot.fights import opening_text
    _, f, me, dog = fight(owner(), terrain={"wall": ["A3", "B3"]})
    at = f.enc.board.positions
    assert f.enc.board.distance(at[me.id], at[dog.id]) == 5 and str(at[dog.id]) not in ("A3", "B3")
    assert dog.id not in f.enc.order and dog.id not in f.enc.initiative and "Biscuit" not in opening_text(f)


def test_a_hound_with_no_room_beside_it_starts_farther_off(owner):
    ring = ["A3", "B3", "A5", "B5"]
    _, f, _me, dog = fight(owner(), "B4", "H8", terrain={"wall": ring})
    assert dog.id in f.enc.board.positions and str(f.enc.board.positions[dog.id]) not in (*ring, "B4", "A4")


def test_it_follows_and_dodges_without_orders(owner):
    _, f, _me, dog = fight(owner(), "E4")
    text = turn(f, {"kind": "move", "square": "D4"}, attack())
    assert "Biscuit" in text and "Dodge" in text
    assert f.enc.board.distance_between(dog.id, "goblin-warrior-1") == 5 and f.enc.turns[dog.id].dodging
    assert not f.enc.turns[dog.id].action


def test_with_no_foe_to_follow_it_stays_with_its_owner(owner):
    _, f, me, dog = fight(owner(), "H8")
    turn(f, {"kind": "move", "square": "A8"})
    assert f.enc.board.distance_between(dog.id, me.id) == 5


def test_it_makes_opportunity_attacks(owner):
    _, f, me, dog = fight(owner(), "C4", start=("A4",))
    enc = f.enc
    enc.board.positions[dog.id], enc.current = enc.board.square("B4"), "goblin-warrior-1"
    enc.board.positions[me.id] = enc.board.square("A8")
    r = enc.move(SRD, "H4", confirm=True)
    assert [a.attacker_id for a in r.attacks] == [dog.id] and not enc.turns[dog.id].reaction


def test_it_fights_on_when_its_owner_is_held(owner, rocco):
    _, f, me, _dog = fight(owner(), "C4")
    add_condition(me, "paralyzed")
    f.enc.start_turn()
    from isekai_dm.bot.fights import _hound_turn
    assert "Biscuit attacks Goblin Warrior 1 with Bite" in "\n".join(_hound_turn(f, SRD))
    ally = replace(rocco(3), name="Nell")
    _, f, me, _dog = fight(owner(), "C4", allies=(ally,))
    apply_damage(me, 999, "fire")
    assert me.down and f.enc.is_over() is None
    f.plans = {"Nell": [{"kind": "dodge"}]}
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Biscuit attacks Goblin Warrior 1 with Bite" in text and f.enc.round == 2


def test_the_hound_alone_loses_the_fight(owner):
    _, f, me, dog = fight(owner())
    apply_damage(me, 999, "fire")
    assert dog.conscious and f.enc.is_over() == "enemy"
    assert resolve_round(f, SRD).over == "enemy"


def test_it_leaves_when_its_owner_dies(owner, rocco):
    ally = replace(rocco(3), name="Nell")
    store, f, me, dog = fight(owner(), "H8", allies=(ally,), graduated=True)
    apply_damage(me, 999, "fire")
    assert me.dead
    f.plans = {"Nell": [{"kind": "dodge"}]}
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Biscuit" in text and dog.id not in f.enc.board.positions and f.enc.hound_of(me.id) is None
    from isekai_dm.bot.fights import board_image, board_text
    assert "Biscuit" not in board_text(f) and (board_image(f) or True)
    f.plans = {"Nell": [{"kind": "dodge"}]}
    resolve_round(f, SRD)                                    # and the fight goes on without it
    end_fight(store, "g", f)
    assert not store.character_of("g", "u1").hound["fallen"]


def test_turn_effects_end_for_the_hound(owner):
    from isekai_dm.combat.encounter import Concentration
    _, f, me, dog = fight(owner(), "H8")
    enc = f.enc
    add_condition(dog, "prone")
    turn(f)
    assert "prone" not in dog.conditions
    dog.effects |= {"addled", "sapped"}
    enc.saps[dog.id] = me.id                               # whatever lasts until its owner's next turn
    add_condition(dog, "paralyzed")
    enc.concentration["goblin-warrior-1"] = Concentration("goblin-warrior-1", "hold-person", "Hold Person",
                                                          [(dog.id, "paralyzed")], "wis", 1, True)
    enc.end_turn()
    assert "paralyzed" not in dog.conditions and any("Biscuit repeats the save" in n for n in enc.end_turn_notes)
    while enc.current != me.id:
        enc.start_turn()
        enc.end_turn()
    enc.turns[dog.id].reaction = False
    enc.start_turn()
    assert not dog.effects & {"addled", "sapped"} and enc.turns[dog.id].reaction


def test_a_held_hound_does_nothing(owner):
    _, f, _me, dog = fight(owner(), "C4")
    add_condition(dog, "paralyzed")
    assert "Biscuit" in turn(f) and not f.enc.turns[dog.id].dodging


HELPERS = [                                              # who can do something for an ally, and the plan's step
    ("mei1", ability("bardic-inspiration", target="Biscuit")), ("cleric3", ability("divine-spark", target="Biscuit")),
    ("cleric3", ability("preserve-life")), ("paladin3", ability("lay-on-hands", target="Biscuit")),
    ("hana3", ability("lands-aid", target="Goblin Warrior 1")),
]


@pytest.mark.parametrize(("fixture", "step"), HELPERS)
def test_allies_can_use_everything_on_a_hound(owner, request, fixture, step):
    ally = replace(request.getfixturevalue(fixture))
    _, f, _me, dog = fight(owner(), "H8", allies=(ally,), start=("A4", "B5"))
    friend = f.enc.combatants[ally.name]
    dog.hp = 5
    f.enc.board.positions[friend.id] = _around(f.enc.board, dog.id)[0]
    if step["name"] == "lands-aid":
        f.enc.board.positions["goblin-warrior-1"] = _around(f.enc.board, dog.id)[0]
    f.enc._index = f.enc.order.index(friend.id)
    f.enc.current = friend.id
    f.enc.start_turn()
    steps = check_steps(f, "u2", [step])
    from isekai_dm.bot.fights import _fighter_turn
    f.plans[friend.id] = steps
    text = "\n".join(_fighter_turn(f, SRD, friend))
    assert "⛔" not in text and "Biscuit" in text
    assert dog.hp > 5 or dog.id in f.enc.inspiration


def _around(board, cid):
    from isekai_dm.gifts.tricks.common import free_squares

    class Enc:
        pass
    e = Enc()
    e.board = board
    return free_squares(e, board.positions[cid], 5)


def test_inspiration_helps_a_hound(owner):
    from isekai_dm.combat.attack import monster_attack
    _, f, _me, dog = fight(owner(), "C4")
    foe = f.enc.combatants["goblin-warrior-1"]
    r = monster_attack(SRD, dog, foe, "Bite", within_5ft=True, ranged=False, rng=FixedRng([9, 6, 2, 2]), rescue_die="1d6")
    assert foe.ac == 15 and r.hit and r.rescue == 6 and r.attack_bonus == dog.attacks[0]["attack_bonus"] + 6
    f.enc.inspiration[dog.id] = ("Mei", "1d6")
    f.enc.rng = FixedRng([10, 4])
    check = f.enc._skill_check(SRD, dog, "str", "athletics", 18)
    assert check.success and check.total == 18 and dog.id not in f.enc.inspiration


def test_revivify_brings_back_a_hound_but_not_one_that_ran_off(owner):
    from isekai_dm.combat.hp import revivify
    store, f, me, dog = fight(owner(), graduated=True)
    apply_damage(dog, 99, "fire")
    f.enc._record_deaths()
    revivify(dog, f.enc.round, diamond=True)
    assert dog.hp == 1 and f.enc.hound_of(me.id) is dog
    apply_damage(me, 999, "fire")
    f.enc._record_deaths()
    with pytest.raises(ActionError, match="run off"):
        revivify(dog, f.enc.round, diamond=True)
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").hound["hp"] == 1


def test_a_foe_bitten_as_it_leaves_stops_where_it_falls(owner):
    _, f, me, dog = fight(owner(), "C4", start=("A4",))
    enc, foe = f.enc, f.enc.combatants["goblin-warrior-1"]
    enc.board.positions |= {dog.id: enc.board.square("B4"), me.id: enc.board.square("A8")}
    enc.current, foe.ac, foe.save_bonuses["str"] = foe.id, 1, -30
    enc.rng = FixedRng([12, 1, 1, 10])
    r = enc.move(SRD, "H4", confirm=True)
    assert "prone" in foe.conditions and str(enc.board.positions[foe.id]) == "C4" and r.attacks[0].hit


HEALS = ["Cure Wounds", "Healing Word", "Mass Healing Word"]


@pytest.mark.parametrize("spell", HEALS)
def test_healing_spells_reach_a_hound(owner, cleric3, spell):
    from isekai_dm.bot.fights import _step
    cleric = replace(cleric3, level=5, prepared_spells=("cure-wounds", "healing-word", "mass-healing-word"),
                     slots_expended={})
    _, f, _me, dog = fight(owner(), "H8", allies=(cleric,), start=("A4", "B5"))
    friend = f.enc.combatants[cleric.name]
    f.enc._index, f.enc.current = f.enc.order.index(friend.id), friend.id
    f.enc.board.positions[friend.id] = _around(f.enc.board, dog.id)[0]
    dog.hp = 5
    f.enc.start_turn()
    _step(f, SRD, friend, {"kind": "cast", "spell": spell, "target": dog.id})
    assert dog.hp > 5


def test_an_area_spell_catches_the_hound(owner, wizard3):
    caster = replace(wizard3, level=5, prepared_spells=("fireball", "thunderwave", "slow", "fear", "web", "sleep",
                                                           "shatter", "hypnotic-pattern"), slots_expended={})
    for spell in ("Fireball", "Shatter", "Hypnotic Pattern"):
        _, f, me, dog = fight(owner(), "D4", allies=(caster,), start=("A4", "A8"))
        enc, friend = f.enc, f.enc.combatants[caster.name]
        enc._index, enc.current = enc.order.index(friend.id), friend.id
        dog.hp = dog.max_hp = 200
        enc.start_turn()
        r = enc.cast(SRD, spell, at=str(enc.board.positions[dog.id]))
        assert dog.id in {o.target_id for o in r.outcomes}, spell
        enc.end_turn()
        while enc.current != me.id:
            enc.start_turn()
            enc.end_turn()
        turn(f)
        enc.end_turn()


ALLY_GIFTS = ["Changing Places", "Red String", "Borrowed Second", "Kindled Blade", "Captain's Breath", "Heart's Exchange",
              "Loud Heart"]


@pytest.mark.parametrize("name", ALLY_GIFTS)
def test_fight_gifts_work_on_a_hound_or_say_why_not(owner, rocco, name):
    ally = replace(rocco(5), name="Nell", gift_id=find(name).id)
    _, f, _me, dog = fight(owner(), "C4", allies=(ally,), start=("A4", "A6"))
    enc = f.enc
    enc._index, enc.current = enc.order.index("Nell"), "Nell"
    enc.board.positions[dog.id] = enc.board.square("D4")
    enc.board.positions["Nell"] = enc.board.square("E4" if name != "Red String" else "H4")
    dog.hp = 8
    if name == "Loud Heart":
        add_condition(dog, "frightened")
    enc.start_turn()
    if name == "Borrowed Second":
        with pytest.raises(ActionError, match="no turn of its own"):
            enc.use_gift(SRD, dog.id)
        return
    lines = enc.use_gift(SRD, dog.id)
    assert "Biscuit" in "\n".join(lines if isinstance(lines, list) else [lines])


def test_answering_gifts_cover_a_hound(owner, rocco):
    for name in ("Returning Tide", "Debt of Ash", "Traded Fate", "Loaned Courage", "Green Hour", "Marching Song"):
        ally = replace(rocco(5), name="Nell", gift_id=find(name).id)
        for seed in range(4):
            _, f, _me, dog = fight(owner(), "C4", "C5", allies=(ally,), start=("A4", "A5"), seed=seed)
            dog.hp = 3
            for _ in range(2):
                f.plans = {n: [attack_step(f)] for n in f.fighters.values()}
                if resolve_round(f, SRD).over:
                    break


def attack_step(f):
    return {"kind": "attack", "target": "goblin-warrior-1", "weapon": "Unarmed Strike"}


def test_willing_is_its_owners_word(owner, rocco):
    ally = replace(rocco(5), name="Nell", gift_id=find("Red String").id)
    _, f, _me, dog = fight(owner(), "H8", allies=(ally,), start=("A4", "E4"))
    f.enc.auto_reactions["Rocco"] = ["allies-gifts"]
    f.enc.current = "Nell"
    with pytest.raises(ActionError, match="switched Allies' Gifts off"):
        f.enc.use_gift(SRD, dog.id)


def test_a_protected_owners_hound_wakes(owner):
    store, f, _me, dog = fight(owner())
    apply_damage(dog, 999, "fire")
    assert dog.down and not dog.dead
    assert heal(dog, 3) == 3 and dog.conscious               # it can be healed like anyone who falls
    apply_damage(dog, 999, "fire")
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").hound == {"name": "Biscuit", "hp": 1, "dice_spent": 0, "fallen": False}


def test_a_tournament_hound_is_knocked_out(owner):
    store, f, _me, dog = fight(owner(), kind="tournament", graduated=True)
    apply_damage(dog, 999, "fire", nonlethal=f.enc.nonlethal)
    assert dog.down and not dog.dead
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").hound["hp"] == 1


def test_a_graduates_hound_dies(owner):
    store, f, me, dog = fight(owner(), graduated=True)
    report = apply_damage(dog, 25, "fire")
    assert dog.dead and report.died
    from isekai_dm.combat.tactics import attack_text
    r = f.enc._resolve_attack(SRD, f.enc.combatants["goblin-warrior-1"], me, "Scimitar", within_5ft=True, ranged=False)
    line = attack_text(f.enc, replace(r, target_id=dog.id, damage=report, hit=True))
    assert "Biscuit has fallen." in "\n".join(line)
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").hound == {"name": "Biscuit", "hp": 0, "dice_spent": 0, "fallen": True}


def test_the_hounds_hp_is_kept_after_a_fight(owner):
    store, f, _me, dog = fight(owner())
    dog.temp_hp = 4
    apply_damage(dog, 11, "fire")
    end_fight(store, "g", f)
    kept = store.character_of("g", "u1").hound
    assert kept["hp"] == 13 and not kept["fallen"]
    assert from_hound(SRD, store.character_of("g", "u1"), protected=True).hp == 13


def test_rests_heal_the_hound(owner):
    ch = owner(3)
    hurt = replace(ch, hound={**ch.hound, "hp": 4})
    r = short_rest(SRD, hurt, 3, FixedRng([5, 6]))
    assert r.character.hound["hp"] == 20 and r.character.hound["dice_spent"] == 2 and not r.rolls
    assert any("Biscuit" in n for n in r.notes)
    saved = short_rest(SRD, replace(ch, hound={**ch.hound, "hp": 17}), 3, FixedRng([]), keep_below=4)
    assert saved.character.hound["hp"] == 17                 # a die isn't wasted on a scratch
    last = short_rest(SRD, replace(ch, hound={**ch.hound, "hp": 1, "dice_spent": 2}), 3, FixedRng([1]))
    assert last.character.hound == {**ch.hound, "hp": 5, "dice_spent": 3}
    assert long_rest(last.character).character.hound == new_hound(ch, "Biscuit")


def test_a_fallen_hound(owner):
    ch = owner(3)
    down = replace(ch, hound={**ch.hound, "hp": 0, "fallen": True})
    up = revive(SRD, down)
    assert up.hound == new_hound(ch, "Biscuit") and uses_left(SRD, up)["moxie"] == uses_left(SRD, down)["moxie"] - 2
    spent = replace(down, resources_spent={"moxie": uses_left(SRD, down)["moxie"] - 1})
    for bad, why in ((spent, "Moxie"), (ch, "Biscuit is"), (owner(3, hound=None), "hound"),
                     (short_rest(SRD, down, 0, FixedRng([])).character, "too late")):
        with pytest.raises(ActionError, match=why):
            revive(SRD, bad)
    rested = long_rest(replace(down, hound={**down.hound, "name": "Moss"})).character
    assert rested.hound == new_hound(ch, "Moss")


def test_a_fallen_hound_stays_out_of_fights(owner):
    ch = owner()
    _, f, _me, dog = fight(replace(ch, hound={**ch.hound, "hp": 0, "fallen": True}))
    assert dog is None and len(f.enc.combatants) == 2


def test_its_max_hp_grows_with_a_level(owner):
    ch = owner(3)
    assert ch.hound == {"name": "Biscuit", "hp": 20, "dice_spent": 0, "fallen": False}
    up = level_up(SRD, replace(ch, hound={**ch.hound, "hp": 7}), increase={"con": 2})
    assert hound_max_hp(up) == 25 and up.hound["hp"] == 12
    fallen = level_up(SRD, replace(ch, hound={**ch.hound, "hp": 0, "fallen": True}), increase={"con": 2})
    assert fallen.hound["hp"] == 0


def test_only_dog_and_hound_has_one(rocco):
    assert rocco(3).hound is None
    with pytest.raises(CreationError, match="hound"):
        level_up(SRD, rocco(2), subclass="Sweet Science", hound_name="Rex")
    assert level_up(SRD, rocco(2), subclass="Dog and Hound", hound_name="Rex").hound["name"] == "Rex"


def test_an_older_fight_and_character_load_without_a_hound(rocco, owner):
    d = rocco(3).to_dict()
    del d["hound"]
    assert Character.from_dict(d).hound is None
    assert Character.from_dict(owner().to_dict()) == owner()
    _, f, _me, _ = fight(rocco(3))
    for c in f.enc.combatants.values():
        for name in ("owner", "attacks", "check_bonuses", "grip_dc", "left"):
            c.__dict__.pop(name, None)
    enc = pickle.loads(pickle.dumps(f.enc))
    assert isinstance(enc, Encounter) and all(isinstance(c, Combatant) for c in enc.combatants.values())
    f.enc = enc
    f.plans = {"Rocco": [{"kind": "dodge"}]}
    assert resolve_round(f, SRD).lines and enc.hound_of("Rocco") is None


def test_a_fight_with_a_hound_is_saved_and_loaded(owner):
    from isekai_dm.bot.fights import Fight
    _, f, _me, _dog = fight(owner())
    again = Fight.from_doc(f.to_doc())
    assert again.enc.hound_of("Rocco").name == "Biscuit"


def test_whole_fights_play_out(owner, rocco, cleric3):
    """Many rounds with a hound in the middle: nothing raises, and the round always ends."""
    from isekai_dm.bot.fights import next_round
    for seed in range(12):
        store, f, _me, _dog = fight(owner(5), "C4", "D5", "E6", allies=(cleric3,), graduated=seed % 2 == 0, seed=seed,
                                  tough=seed % 3 == 0)
        for _ in range(8):
            for p, n in f.fighters.items():
                if f.enc.combatants[n].conscious:
                    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy" and not c.down)
                    steps = [attack(foe.name)] if seed % 4 else [{"kind": "dodge"}]
                    f.plans[n] = check_steps(f, p, steps)
            r = resolve_round(f, SRD)
            assert not any(x in "\n".join(r.lines) for x in ("something went wrong", "hesitates"))
            if r.over:
                end_fight(store, "g", f)
                break
            next_round(store, "g", f, 1.0)



# --- Task 5: orders ----------------------------------------------------------------------------------------------
def rigged(f, *rolls):
    f.enc.rng = FixedRng(list(rolls))
    return f.enc


def ready(owner_ch, *squares, dog="B4", me="A4", **kw):
    """A fight at the start of the owner's turn, with the hound on `dog`."""
    _, f, o, d = fight(owner_ch, *squares, **kw)
    f.enc.board.positions |= {o.id: f.enc.board.square("H8"), d.id: f.enc.board.square("H7")}
    f.enc.board.positions[d.id] = f.enc.board.square(dog)
    f.enc.board.positions[o.id] = f.enc.board.square(me)
    f.enc.start_turn()
    return f, o, d, f.enc.combatants["goblin-warrior-1"] if "goblin-warrior-1" in f.enc.combatants else next(
        c for c in f.enc.combatants.values() if c.side == "enemy")


@pytest.mark.parametrize("what", ["bite", "dash", "disengage", "help"])
def test_each_order(owner, what):
    f, me, dog, foe = ready(owner(), "F4")
    enc = f.enc
    text = "\n".join(enc.order_hound(SRD, what, foe.id))
    assert "Biscuit" in text
    assert not enc.turns[me.id].bonus_action and enc.turns[me.id].action and not enc.turns[dog.id].action
    near = enc.board.distance_between(dog.id, foe.id) <= 5
    if what == "bite":
        assert near and "Biscuit attacks Goblin Warrior 1 with Bite" in text
    elif what == "help":
        assert near and enc.help_marks == {foe.id: dog.id}
        r = enc.attack(SRD, foe.id, "Unarmed Strike") if enc.board.distance_between(me.id, foe.id) <= 5 else None
        assert r is None
    elif what == "dash":
        assert enc.turns[dog.id].movement == 80
    else:
        assert enc.turns[dog.id].disengaged
    after = "\n".join(enc.hound_turn(SRD))
    assert "Dodges" not in after and not enc.turns[dog.id].dodging
    assert enc.board.distance_between(dog.id, foe.id) <= 5            # sent to the foe named


def test_orders_out_of_reach_cost_nothing(owner):
    f, me, dog, foe = ready(owner(), "H8", dog="A3", me="A4")
    add_condition(dog, "prone")
    enc = f.enc
    for what in ("bite", "help"):
        with pytest.raises(ActionError, match="reach"):
            enc.order_hound(SRD, what, foe.id)
    with pytest.raises(ActionError, match="reach"):
        enc.hounds_bite(SRD, foe.id)
    for bad in ({"what": "bite"}, {"what": "help", "target_id": me.id}, {"what": "sing"},
                {"what": "bite", "target_id": foe.id, "then": "lick"}, {"what": "bite", "target_id": me.id}):
        with pytest.raises(ActionError):
            enc.order_hound(SRD, **bad)
    assert enc.turns[me.id].bonus_action and enc.turns[me.id].action and "prone" in dog.conditions
    assert enc.turns[dog.id].action and enc.board.positions[dog.id] == enc.board.square("A3")


def test_a_dashing_or_leaving_hound_without_a_target(owner):
    f, me, dog, _ = ready(owner(), "C4")
    f.enc.board.positions[me.id] = f.enc.board.square("A8")
    f.enc.order_hound(SRD, "disengage")
    f.enc.hound_turn(SRD)
    assert f.enc.board.distance_between(dog.id, me.id) <= 5


@pytest.mark.parametrize("then", ["prone", "grapple", "push"])
def test_the_bites_save(owner, then):
    def bitten(save, index="goblin-warrior"):
        f, _, dog, foe = ready(owner(), "C4")
        foe.monster_index = index
        foe.ac, foe.save_bonuses["str"] = 1, 0
        rigged(f, 12, 1, 1, *([save] if save else []))
        text = "\n".join(f.enc.order_hound(SRD, "bite", foe.id, then))
        return f, dog, foe, text
    f, dog, foe, _ = bitten(2)
    at = str(f.enc.board.positions[foe.id])
    assert ("prone" in foe.conditions, dog.grappling == foe.id, at == "D4") == (
        then == "prone", then == "grapple", then == "push")
    for f, dog, foe, _ in (bitten(20), bitten(None, "adult-red-dragon")):
        assert "prone" not in foe.conditions and dog.grappling is None and str(f.enc.board.positions[foe.id]) == "C4"


def test_a_bite_takes_one_attack(owner):
    _, f, me, _ = fight(owner(5), "B4")
    text = turn(f, ability("hounds-bite", target="Goblin Warrior 1"), attack())
    assert text.count("Biscuit attacks") == 1 and text.count("Rocco attacks") == 1
    _, f, me, _ = fight(owner(5), "B4")
    text = turn(f, attack(), ability("Hound's Bite"))
    assert text.count("Biscuit attacks") == 1 and text.count("Rocco attacks") == 1
    _, f, me, _ = fight(owner(5), "B4")
    text = turn(f, ability("hounds-bite", target="Goblin Warrior 1"))         # the second attack is still theirs
    assert text.count("Biscuit attacks") == 1 and text.count("Rocco attacks") == 1
    assert not f.enc.turns[me.id].action and f.enc.turns[me.id].bonus_action
    _, f, me, _ = fight(owner(3), "B4")
    text = turn(f, attack(), ability("hounds-bite"))
    assert text.count("Biscuit attacks") == 0 and "already used your action" in text


def test_two_orders_in_one_turn(owner):
    _, f, me, _ = fight(owner(5), "B4")
    text = turn(f, attack(), ability("hounds-bite"), ability("hound", option="bite"))
    assert text.count("Biscuit attacks") == 2 and text.count("Rocco attacks") == 1
    assert not f.enc.turns[me.id].bonus_action and not f.enc.turns[me.id].action


def test_orders_in_a_plan(owner):
    _, f, _, _ = fight(owner(), "B4")
    s = check_steps(f, "u1", [attack(), ability("hound", option="help")])
    assert s[1]["target"] == "goblin-warrior-1"
    assert "target" not in check_steps(f, "u1", [ability("hound", option="dash")])[0]
    with pytest.raises(FightError, match="Who"):
        check_steps(f, "u1", [ability("hound", option="help")])
    with pytest.raises(FightError, match="options"):
        check_steps(f, "u1", [attack(), ability("hound", option="sing")])


def test_a_hound_that_holds_a_foe(owner):
    f, me, dog, foe = ready(owner(), "C4")
    foe.ac, foe.save_bonuses["str"] = 1, -30
    enc = f.enc
    enc.order_hound(SRD, "bite", foe.id, "grapple")
    assert dog.grappling == foe.id
    enc.turns[dog.id].attacks_made = 0
    enc.hound_turn(SRD)
    assert dog.grappling == foe.id and str(enc.board.positions[foe.id]) == "C4"       # it holds on where it is
    enc.board.positions[dog.id] = enc.board.square("A1")
    assert any("free of Biscuit" in n for n in enc._grapple_lapses()) and dog.grappling is None
    enc.board.positions[dog.id] = enc.board.square("B4")
    enc.turns[me.id].bonus_action = True
    enc.order_hound(SRD, "bite", foe.id, "grapple")
    apply_damage(dog, 999, "fire")
    enc._grapple_lapses()
    assert dog.grappling is None and "grappled" not in foe.conditions


def test_no_hound_no_orders(owner):
    f, me, dog, foe = ready(owner(), "C4")
    apply_damage(dog, 999, "fire")
    for call in (lambda: f.enc.order_hound(SRD, "bite", foe.id), lambda: f.enc.hounds_bite(SRD, foe.id)):
        with pytest.raises(ActionError, match="Biscuit"):
            call()
    with pytest.raises(FightError, match="Biscuit"):
        check_steps(f, "u1", [ability("hound", option="bite", target="Goblin Warrior 1")])
    assert f.enc.turns[me.id].bonus_action and f.enc.turns[me.id].action


def test_a_held_hound_takes_no_orders(owner):
    f, me, dog, foe = ready(owner(), "C4")
    add_condition(dog, "paralyzed")
    with pytest.raises(ActionError, match="Biscuit"):
        f.enc.order_hound(SRD, "bite", foe.id)
    assert f.enc.turns[me.id].bonus_action


# --- Task 6: shared Moxie ----------------------------------------------------------------------------------------
def moxie(me):
    return uses_left(SRD, me.character)["moxie"]


def test_brace_up_covers_both(owner):
    f, me, dog, _ = ready(owner(), "C4")
    text = "\n".join(turn_lines(f, ability("brace-up")))
    assert me.temp_hp == dog.temp_hp > 0 and "Biscuit" in text and moxie(me) == 1
    f, me, dog, _ = ready(owner(), "C4")
    dog.temp_hp = 50
    turn_lines(f, ability("brace-up"))
    assert dog.temp_hp == 50 and 0 < me.temp_hp < 50


def turn_lines(f, *steps):
    from isekai_dm.bot.fights import _fighter_turn
    f.plans["Rocco"] = check_steps(f, "u1", list(steps))
    return _fighter_turn(f, SRD, f.enc.actor)


@pytest.mark.parametrize(("option", "punches", "bites"), [("one-bite", 1, 1), ("two-bites", 0, 2), (None, 2, 0)])
def test_one_two_punch_with_bites(owner, option, punches, bites):
    f, me, _dog, foe = ready(owner(), "B5")
    foe.ac = 1
    step = ability("one-two-punch", target="Goblin Warrior 1", **({"option": option} if option else {}))
    text = "\n".join(turn_lines(f, step))
    assert (text.count("Rocco attacks"), text.count("Biscuit attacks")) == (punches, bites)
    assert moxie(me) == 1 and not f.enc.turns[me.id].bonus_action and f.enc.turns[me.id].action


def test_two_bites_reach_a_foe_the_owner_cant(owner):
    f, me, _, foe = ready(owner(), "F4")
    with pytest.raises(ActionError):
        f.enc.one_two_punch(SRD, [foe.id], "one-bite")
    assert moxie(me) == 2 and f.enc.turns[me.id].bonus_action
    r = f.enc.one_two_punch(SRD, [foe.id], "two-bites")
    assert sum("Biscuit attacks" in str(x) for x in r) == 2


def test_the_bite_options_are_offered_with_a_hound(owner, rocco):
    from isekai_dm.combat.abilities import abilities_for

    def options(ch):
        return next(a.options for a in abilities_for(SRD, ch) if a.key == "one-two-punch")
    assert options(owner(3)) == ("grapple", "push", "prone", "one-bite", "two-bites")
    assert "one-bite" not in options(rocco(5))


@pytest.mark.parametrize("how", ["dash", "disengage"])
def test_stick_and_move_frees_the_hound(owner, how):
    f, me, dog, foe = ready(owner(), "B5")
    text = "\n".join(turn_lines(f, ability("stick-and-move", target="Goblin Warrior 1", option=how)))
    assert f.enc.help_marks == {foe.id: dog.id} and "Biscuit" in text and not f.enc.turns[dog.id].action
    f, me, dog, foe = ready(owner(), "B5", dog="H1")
    turn_lines(f, ability("stick-and-move", target="Goblin Warrior 1", option=how))
    assert f.enc.turns[dog.id].movement == 80 and not f.enc.help_marks and moxie(me) == 1
    f.enc.hound_turn(SRD)
    assert f.enc.board.distance_between(dog.id, foe.id) <= 5


def test_a_fallen_hound_shares_nothing(owner):
    for step in (ability("brace-up"), ability("one-two-punch", target="Goblin Warrior 1"),
                 ability("stick-and-move", target="Goblin Warrior 1", option="dash")):
        f, me, dog, _ = ready(owner(), "B5")
        apply_damage(dog, 999, "fire")
        text = "\n".join(turn_lines(f, step))
        assert "Biscuit" not in text and "⛔" not in text and moxie(me) == 1 and dog.temp_hp == 0
    f, me, dog, _ = ready(owner(), "B5")
    apply_damage(dog, 999, "fire")
    with pytest.raises(FightError, match="Biscuit"):
        check_steps(f, "u1", [ability("one-two-punch", target="Goblin Warrior 1", option="one-bite")])
