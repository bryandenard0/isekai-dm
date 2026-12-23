"""How a monster chooses its spells: six rules in a fixed order (Plan 12, Task 5)."""
import random
from dataclasses import replace

import pytest
from test_monster_casting import SRD, foe_fight, saves

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import Square, board_from_layout
from isekai_dm.combat.casting import _entries, monster_spells
from isekai_dm.combat.casting_tactics import CastPlan, choose_action_spell, choose_bonus_spell
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.holding import why_idle
from isekai_dm.combat.lasting import SLOW
from isekai_dm.combat.tactics import _approach, _squares_near, attack_text, enemy_turn

CASTERS = {"cultist-fanatic", "druid", "dryad", "imp", "dust-mephit", "priest-acolyte", "priest", "quasit", "sprite"}
DONT_CAST = {"ice-mephit", "sea-hag", "giant-owl"}         # what they have is Fog Cloud, a disguise and senses


def text(enc):
    return "\n".join(enemy_turn(enc, SRD))


def spent(c, **left):
    c.spell_uses = {k.replace("_", " ") if k[0].isupper() else k.replace("_", "-"): v for k, v in left.items()}


# --- rule 1: a Bonus Action first ----------------------------------------------------------------------------------
def test_healing_word_comes_first(kaito):
    enc, _, _ = foe_fight("Priest Acolyte", [kaito], friends=(("guard", "F4"), ("guard", "F5")))
    one, two = enc.combatants["ally-1"], enc.combatants["ally-2"]
    one.hp, two.hp = one.max_hp // 2, 1
    assert choose_bonus_spell(enc, SRD, enc.actor) == CastPlan("healing-word", ("ally-2",))
    out = text(enc)
    assert out.index("casts Healing Word") < len(out) and two.hp > 1
    assert "casts Bless" not in out                                    # one Bonus Action, one use a day


def test_bless_for_its_friends(kaito):
    friends = (("guard", "F4"), ("guard", "F5"), ("guard", "G4"))
    enc, _, _ = foe_fight("Priest Acolyte", [kaito], friends=friends)
    assert choose_bonus_spell(enc, SRD, enc.actor) == CastPlan("bless", ("caster", "ally-1", "ally-2"))
    enc, _, _ = foe_fight("Priest Acolyte", [kaito])
    assert choose_bonus_spell(enc, SRD, enc.actor) is None              # nobody to bless with
    enc, priest, _ = foe_fight("Priest", [kaito], friends=friends)
    assert choose_bonus_spell(enc, SRD, priest) is None                 # Spirit Guardians is worth more
    spent(priest, spirit_guardians=0, Divine_Aid=3)
    assert choose_bonus_spell(enc, SRD, priest).spell == "bless"


# --- rule 2: areas ---------------------------------------------------------------------------------------------------
def test_entangle_takes_two(kaito, mira, rin):
    enc, _, _ = foe_fight("Dryad", [kaito, mira], at="J4")
    plan = choose_action_spell(enc, SRD, enc.actor)
    assert plan.spell == "entangle" and plan.at
    enc, _, _ = foe_fight("Dryad", [kaito, mira, rin], at="J4", starts=("A1", "L8", "A8"))
    assert choose_action_spell(enc, SRD, enc.actor) is None             # no square catches two
    enc, _, _ = foe_fight("Dryad", [kaito], at="J4")
    assert choose_action_spell(enc, SRD, enc.actor).spell == "entangle"  # the only foe


def test_no_area_over_a_friend(kaito, mira):
    enc, _, _ = foe_fight("Dryad", [kaito, mira], at="J4", starts=("B4", "B5"),
                          friends=(("guard", "C4"), ("guard", "C5"), ("guard", "A4"), ("guard", "A5")))
    assert choose_action_spell(enc, SRD, enc.actor) is None


def test_thunderwave_is_aimed(kaito, mira):
    enc, druid, _ = foe_fight("Druid", [kaito, mira], at="C4", starts=("B4", "B5"))
    spent(druid, entangle=0, thunderwave=1)
    plan = choose_action_spell(enc, SRD, druid)
    assert plan.spell == "thunderwave" and plan.aim in ("W", "SW") and plan.at is None
    spent(druid, entangle=0, thunderwave=0)
    assert choose_action_spell(enc, SRD, druid) is None


def test_sleep_leaves_out_those_who_dont(kaito, lin3):
    human = replace(kaito, species_index="human")
    enc, _, _ = foe_fight("Dust Mephit", [human], at="D4")
    assert choose_action_spell(enc, SRD, enc.actor).targets == ("Kaito",)
    enc, _, _ = foe_fight("Dust Mephit", [replace(kaito, species_index="elf")], at="D4")
    assert choose_action_spell(enc, SRD, enc.actor) is None


def test_spirit_guardians_walks_in(kaito, mira):
    enc, priest, _ = foe_fight("Priest", [kaito, mira], at="H4", starts=("B4", "B5"))
    assert choose_action_spell(enc, SRD, priest) is None                  # it holds this back until it is Bloodied
    priest.hp = priest.max_hp // 2
    spent(priest, spirit_guardians=1, Divine_Aid=0)                        # or it would heal itself first
    plan = choose_action_spell(enc, SRD, priest)
    assert plan.spell == "spirit-guardians" and plan.move == "E4"        # the nearest square 15 ft from both
    out = text(enc)
    assert enc.position("caster") == "E4" and "casts Spirit Guardians" in out
    enc, priest, _ = foe_fight("Priest", [kaito, mira], at="L4", starts=("A4", "A5"))
    priest.hp = 1
    assert choose_action_spell(enc, SRD, priest) is None                  # too far to matter this turn


# --- rule 3: Hold Person ----------------------------------------------------------------------------------------------
def test_hold_person_picks_the_weakest_will(kaito, mira):
    enc, _, (a, b) = foe_fight("Cultist Fanatic", [kaito, mira], starts=("B4", "B8"))
    a.save_bonuses = {**a.save_bonuses, "wis": 3}
    b.save_bonuses = {**b.save_bonuses, "wis": 0}
    assert choose_action_spell(enc, SRD, enc.actor) == CastPlan("hold-person", ("Mira",))
    a.save_bonuses = {**a.save_bonuses, "wis": 0}
    assert choose_action_spell(enc, SRD, enc.actor) == CastPlan("hold-person", ("Kaito",))     # the nearer
    enc.hide_totals["Kaito"] = 99
    assert choose_action_spell(enc, SRD, enc.actor).targets == ("Mira",)
    assert enc.actor.spell_uses is None                                    # choosing spends nothing


def test_it_keeps_what_it_concentrates_on(kaito, mira, monkeypatch):
    saves(monkeypatch, False)
    enc, _, _ = foe_fight("Cultist Fanatic", [kaito, mira], at="C4", starts=("B4", "B8"))
    out = text(enc)
    assert "casts Hold Person" in out and "Spiritual Weapon" not in out
    enc.turns["caster"].action = enc.turns["caster"].bonus_action = True
    out = text(enc)
    assert " attacks " in out and "Spiritual Weapon" not in out and enc.concentration["caster"].spell == "hold-person"


def test_a_spell_that_holds_no_one_is_let_go(kaito, mira, monkeypatch):
    """Everyone resisted Hold Person, or shook it off later: the caster is free for its next spell."""
    saves(monkeypatch, True)
    enc, _, _ = foe_fight("Cultist Fanatic", [kaito, mira], at="C4", starts=("B4", "B8"))
    out = text(enc)
    assert "casts Hold Person" in out and "concentrating on Hold Person" not in out
    assert "casts Spiritual Weapon" in out                                  # the same turn, as a Bonus Action
    saves(monkeypatch, False)
    enc, _, _ = foe_fight("Cultist Fanatic", [kaito, mira], at="C4", starts=("B4", "B8"))
    text(enc)
    assert enc.concentration["caster"].effects
    for held, cond in list(enc.concentration["caster"].effects):            # the later save works
        enc.combatants[held].conditions.discard(cond)
    enc.concentration["caster"].effects.clear()
    enc.turns["caster"].action = enc.turns["caster"].bonus_action = True
    assert "casts Spiritual Weapon" in text(enc)


# --- rules 4 to 6 -------------------------------------------------------------------------------------------------------
def test_an_attack_then_the_weapon(kaito, mira):
    enc, fanatic, (a, b) = foe_fight("Cultist Fanatic", [kaito, mira], at="C4", starts=("B4", "B8"))
    spent(fanatic, hold_person=0, command=2, Spiritual_Weapon=1)
    a.hp = a.max_hp = b.max_hp = 60
    b.hp = 30
    out = text(enc)
    assert "attacks Kaito" in out and "casts Spiritual Weapon" in out and out.index("attacks") < out.index("Spiritual")
    assert "Command" not in out and "Mira" in out[out.index("casts Spiritual"):]     # the most hurt one in range


def test_command_when_nothing_is_in_reach(kaito, monkeypatch):
    saves(monkeypatch, False)
    enc, fanatic, (me,) = foe_fight("Cultist Fanatic", [kaito], at="L4", starts=("A4",))
    spent(fanatic, hold_person=0, command=1, Spiritual_Weapon=0)
    out = text(enc)
    assert "casts Command" in out and "groveling" in me.effects


def test_invisibility_when_nothing_is_in_reach(kaito):
    enc, imp, _ = foe_fight("Imp", [kaito], at="L4", starts=("A4",))
    assert "casts Invisibility" in text(enc) and "invisible" in imp.conditions
    enc.turns["caster"].action, enc.turns["caster"].movement = True, 0
    assert "casts Invisibility" not in text(enc)
    enc, _, _ = foe_fight("Imp", [kaito], at="C4", starts=("B4",))
    assert " attacks Kaito" in text(enc)


# --- every caster, over many fights ----------------------------------------------------------------------------------------
def test_who_casts():
    found = {m["index"] for m in SRD.monsters() if m["challenge_rating"] <= 2
             and list(_entries(SRD, from_monster(SRD, m["index"], combatant_id="m")))}
    assert found == CASTERS | DONT_CAST
    for m in found:
        assert bool(monster_spells(SRD, from_monster(SRD, m, combatant_id="m"))) == (m in CASTERS)


def hero_turn(enc):
    """Up to the nearest foe, and hit it."""
    me, spots = enc.actor, enc.board.positions
    if why_idle(me):
        return []
    enc.stand_up()
    foe = min((c for c in enc.combatants.values() if c.side == "enemy" and c.in_fight),
              key=lambda c: enc.board.distance_between(me.id, c.id))
    lines = []
    if enc.board.distance_between(me.id, foe.id) > 5:
        lines += _approach(enc, SRD, me, _squares_near(enc.board, spots[foe.id], 5))
    try:
        return lines + attack_text(enc, enc.attack(SRD, foe.id, me.character.weapons[0]))
    except ActionError:
        return lines


def fight_out(monster, party, seed, rounds=8, walls=("F1", "F2")):
    """A seeded fight, the party swinging at whoever is nearest. Returns (encounter, every line)."""
    rng = random.Random(seed)
    heroes = [from_character(SRD, c) for c in party]
    foes = [from_monster(SRD, monster, combatant_id="caster"), from_monster(SRD, "guard", combatant_id="ally-1"),
            from_monster(SRD, "guard", combatant_id="ally-2")]
    spots = rng.sample([Square(c, r) for c in range(6, 12) for r in range(8)], 3)
    starts = rng.sample([Square(c, r) for c in range(5) for r in range(8)], len(heroes))
    board = board_from_layout({"size": [12, 8], "terrain": {"wall": list(walls)} if seed % 2 else {},
                               "positions": {f.id: str(s) for f, s in zip(foes, spots, strict=True)},
                               "party_start": [str(s) for s in starts]}, [*foes, *heroes])
    enc = Encounter([*foes, *heroes], random.Random(seed), board=board)
    lines = []
    while enc.round <= rounds and enc.is_over() is None:
        lines += [n for n in enc.start_turn() if n]
        if enc.actor.in_fight and enc.is_over() is None:
            lines += enemy_turn(enc, SRD) if enc.actor.side == "enemy" else hero_turn(enc)
        enc.end_turn()
    return enc, lines


@pytest.mark.parametrize("monster", sorted(CASTERS))
def test_every_caster_plays(monster, kaito, mira):
    who = SRD.monster(monster)["name"]
    for seed in range(12):
        _, lines = fight_out(monster, [kaito, mira], seed, walls=[f"F{n}" for n in range(1, 8)])
        if any(line.startswith(f"✨ {who} casts") for line in lines):
            return
    pytest.fail(f"{who} never cast anything")


@pytest.mark.parametrize("part", range(4))
@pytest.mark.parametrize("monster", ["druid", "dryad", "dust-mephit", "priest"])
def test_never_its_own_side(monster, part, kaito, mira, monkeypatch):
    real, n = Encounter._area_catch, []

    def watch(self, caster, p, *a):
        got = real(self, caster, p, *a)
        n.append((self, caster.side, p, got.caught))
        return got
    cast = Encounter.monster_cast

    def monster_cast(self, srd, spell, **kw):
        n.clear()
        r = cast(self, srd, spell, **kw)
        for enc, side, p, _ in n[-1:]:
            hit = [o.target_id for o in r.outcomes]
            assert not [c for c in hit if enc.combatants[c].side == side], p.name
        return r
    monkeypatch.setattr(Encounter, "_area_catch", watch)
    monkeypatch.setattr(Encounter, "monster_cast", monster_cast)
    for seed in range(part, 52, 4):                    # 208 fights in all
        fight_out(monster, [kaito, mira], seed, rounds=4)


def test_the_same_seed_plays_the_same(kaito, mira):
    for m in ("priest", "cultist-fanatic", "druid"):
        assert fight_out(m, [kaito, mira], 5)[1] == fight_out(m, [kaito, mira], 5)[1]


# --- casters in trouble ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("monster", sorted(CASTERS))
def test_casters_in_trouble(monster, kaito, mira):
    friends = (("guard", "F4"),)
    enc, c, _ = foe_fight(monster, [kaito, mira], friends=friends)          # slowed
    c.effects.add(SLOW)
    c.hp = 1
    assert text(enc)
    enc, c, (a, _) = foe_fight(monster, [kaito, mira], at="C4", friends=friends)     # grappled
    add_condition(c, "grappled")
    a.grappling = c.id
    assert text(enc)
    for only in ("Kaito", "Mira"):                                          # All Eyes
        enc, c, _ = foe_fight(monster, [kaito, mira], friends=friends)
        enc.drawn_to = lambda foe_id, only=only: only
        out = text(enc)
        assert out and not [x for x in ("Kaito", "Mira") if x != only and f"attacks {x}" in out]
    enc, c, _ = foe_fight(monster, [kaito, mira], friends=friends)          # Darkness over the party
    enc._lay_zone("magical-darkness", "darkness", [Square(x, y) for x in range(3) for y in range(8)], "Kaito", "Darkness")
    out = text(enc)
    assert out and not [x for x in ("Hold Person", "Command", "Entangle", "Sleep") if f"casts {x}" in out]
    enc, c, _ = foe_fight(monster, [kaito, mira], friends=friends)          # fleeing
    enc.fear_source = lambda who: "Kaito" if who.id == "caster" else None
    assert "flees from" in text(enc) and c.spell_uses is None
