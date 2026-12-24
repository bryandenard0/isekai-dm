"""What a raid's fights are made of (Plan 18): the boss, its followers, its numbers, and the guards before it."""
import random
from dataclasses import replace

import pytest
import raidkit
from raidkit import RAIDERS, called, here
from test_bot_quests import G
from test_quest_play import opened, status

from isekai_dm.bot.fights import FightError, board_image, load_fight, resolve_round, start_boss_fight, start_fight
from isekai_dm.combat.tactics import _actions
from isekai_dm.rules.quests import limits
from isekai_dm.rules.raids import BOSSES, FOLLOWERS, boss_for, boss_numbers, boss_speed, followers

core, clock = raidkit.core, raidkit.clock          # its fixtures
SQUARES = [f"{c}{r}" for r in (1, 2) for c in "ABCDEFGH"]
SPEC = {"reason": "The king of the quarry wakes.", "boss_square": "F10", "terrain": [], "light": "bright",
        "follower_squares": ["D11", "E11", "G11", "H11", "I11"], "party_start": SQUARES}
GUARDS = {"reason": "Guards.", "enemies": [{"monster": "Goblin Warrior", "count": 3, "squares": ["A9", "B9", "C9"]}],
          "size": [12, 12], "terrain": [], "party_start": SQUARES, "light": "bright", "surprise": "none"}


def under_way(core, count=5, **kw):
    """A raid of this many level 3 graduates, in its thread."""
    for p in RAIDERS[:count]:
        core.store.update_character(G, p, lambda ch: replace(ch, level=max(ch.level, 3)))
    n, out = called(core, count, **kw)
    out = here(core, n, *RAIDERS[1:count])
    opened(core, out)
    assert status(core, n)[0] == "on"
    return n


def boss_fight(core, n, **more):
    return start_boss_fight(core.srd, core.store, G, f"❖{n}", {**SPEC, **more}, random.Random(3), core.clock(),
                            set(core.store.load_party(G, f"❖{n}")["members"]))


def guards(core, n, **more):
    return start_fight(core.srd, core.store, G, f"❖{n}", {**GUARDS, **more}, random.Random(3), core.clock(),
                       players=set(core.store.load_party(G, f"❖{n}")["members"]))


# --- the numbers -----------------------------------------------------------------------------------------------------
def test_the_bosses_exist(srd):
    assert set(BOSSES) == set(FOLLOWERS) and all(len(three) == 3 for three in BOSSES.values())
    from isekai_dm.combat.combatant import from_monster
    for name in [*(m for three in BOSSES.values() for m in three), *FOLLOWERS.values()]:
        melee, ranged = _actions(srd, from_monster(srd, name, combatant_id="x"))
        assert melee or ranged, name


@pytest.mark.parametrize(("levels", "at"), [([3, 3, 3, 4, 5], 0), ([4, 4, 4, 4, 5], 1), ([5] * 6, 2), ([1, 2], 0),
                                            ([9, 9], 2)])
def test_boss_for(levels, at):
    assert boss_for("giant", levels) == BOSSES["giant"][at]


@pytest.mark.parametrize(("raiders", "numbers"), [(2, (1, 0.6)), (3, (1, 0.6)), (4, (1, 0.8)), (5, (2, 1.0)),
                                                  (6, (2, 1.2)), (7, (3, 1.4)), (8, (3, 1.6))])
def test_boss_numbers(raiders, numbers):
    uses, hp = boss_numbers(raiders)
    assert (uses, round(hp, 2)) == numbers


def test_a_boss_moves_as_it_does_best(srd):
    assert [boss_speed(srd, m) for m in ("Wraith", "Merrow", "Ogre")] == [60, 40, 40]


def test_followers(srd):
    assert followers(srd, "giant", 1125, 5) == 2          # a tenth of the budget, in goblins of 50 XP
    assert followers(srd, "giant", 100, 5) == 1 and followers(srd, "outlaw", 9000, 8) == 5


def test_a_raids_limits():
    raid = {"kind": "raid", "difficulty": "hard", "fights": 0}
    one = limits(raid, 2000, 6)
    assert (one.budget, one.fights, one.enemies) == (700, 2, 6)
    assert limits({**raid, "fights": 2}, 2000, 6).fights == 0


# --- the fights ------------------------------------------------------------------------------------------------------
def test_the_boss_fight(core, srd):
    n = under_way(core, 5)
    f = boss_fight(core, n)
    boss = f.enc.combatants["boss"]
    levels = [core.store.character_of(G, p).level for p in RAIDERS[:5]]
    stats = srd.monster(boss_for("giant", levels))
    assert boss.name == "Old Grist" and boss.monster_index == stats["index"]
    assert boss.speed == 40 and boss.max_hp == boss.hp == stats["hit_points"]
    assert (f.enc.boss.uses, f.enc.boss.resolve) == (2, 2)
    assert f.enc.board.width == f.enc.board.height == 12
    assert all(f.enc.combatants[name].protected for name in f.fighters.values()) and len(f.fighters) == 5
    assert core.store.load_quest(G, n)["boss_fight"] == "on" and core.store.load_quest(G, n)["fights"] == 0
    assert load_fight(core.store, G, f"❖{n}").enc.boss == f.enc.boss
    core.store.delete_fight(G, f"❖{n}")
    with pytest.raises(FightError, match="already"):
        boss_fight(core, n)


def test_a_bigger_raid_meets_a_bigger_boss(core, srd):
    n = under_way(core, 8)
    boss = boss_fight(core, n).enc.combatants["boss"]
    assert boss.max_hp == round(1.6 * srd.monster(boss.monster_index)["hit_points"])


@pytest.mark.parametrize(("change", "says"), [
    ({"follower_squares": []}, "squares"), ({"terrain": [{"kind": "wall", "squares": ["F10"]}]}, "F10"),
    ({"follower_squares": ["F10", "E11", "G11"]}, "F10"), ({"party_start": ["A1"]}, "party_start"),
    ({"boss_square": "Z99"}, "Z99"), ({"light": "purple"}, "Light")])
def test_a_layout_to_fix(core, change, says):
    n = under_way(core, 5)
    with pytest.raises(FightError, match=says):
        boss_fight(core, n, **change)
    assert core.store.load_quest(G, n).get("boss_fight") is None and load_fight(core.store, G, f"❖{n}") is None
    boss_fight(core, n)


def test_a_boss_with_a_raiders_name(core):
    n = under_way(core, 5, boss_name="Kaito")
    names = [c.name for c in boss_fight(core, n).enc.combatants.values()]
    assert len({x.casefold() for x in names}) == len(names)


def test_only_a_raid_has_a_boss(core):
    from test_quest_play import on
    n = on(core, RAIDERS[0], RAIDERS[1])
    with pytest.raises(FightError, match="raid"):
        boss_fight(core, n)


def test_guards(core):
    n = under_way(core, 5)
    many = [{"monster": "Bandit", "count": 6, "squares": [f"{c}9" for c in "ABCDEF"]}]
    with pytest.raises(FightError, match="5 enemies"):
        guards(core, n, enemies=many)
    with pytest.raises(FightError, match="XP"):
        guards(core, n, enemies=[{"monster": "Hobgoblin Warrior", "count": 5, "squares": [f"{c}9" for c in "ABCDE"]}])
    for _ in range(2):
        f = guards(core, n)
        assert all(f.enc.combatants[name].protected for name in f.fighters.values())
        core.store.delete_fight(G, f"❖{n}")
    with pytest.raises(FightError, match="no more fights"):
        guards(core, n)
    assert boss_fight(core, n).enc.boss                     # the boss isn't one of the two


def test_eight_and_their_hounds(core, rocco):
    n = under_way(core, 8)
    for p in RAIDERS[:4]:
        core.store.update_character(G, p, lambda ch: replace(rocco(5, "Dog and Hound"), name=ch.name))
    f = boss_fight(core, n, party_start=["A1", "C1", "E1", "G1", "A4", "C4", "E4", "G4"])
    kinds = [c.owner for c in f.enc.combatants.values()]
    assert sum(1 for k in kinds if k) == 4 and len(f.enc.combatants) >= 8 + 4 + 1 + 1
    assert set(f.enc.board.positions) == set(f.enc.combatants)
    png = board_image(f)
    assert png is None or png.startswith(b"\x89PNG")
    assert resolve_round(f, core.srd).lines


# --- the monsters can fight ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", BOSSES)
def test_no_boss_stands_idle(core, srd, kind):
    """Whichever level it's drawn for, the boss gets a blow in within four rounds, and nothing goes wrong on the way."""
    n = under_way(core, 5, boss=kind)
    for level, name in enumerate(BOSSES[kind], 3):
        core.store.save_quest(G, {**core.store.load_quest(G, n), "boss_fight": None})
        core.store.delete_fight(G, f"❖{n}")
        for p in RAIDERS[:5]:
            core.store.update_character(G, p, lambda ch, level=level: replace(ch, level=level))
        f, lines = boss_fight(core, n), []
        assert f.enc.combatants["boss"].monster_index == srd.monster(name)["index"]
        for _ in range(4):
            r = resolve_round(f, srd)
            lines += r.lines
            if r.over:
                break
        text = "\n".join(line for line in lines if not line.startswith("⌛"))       # the raiders have no plans
        assert "Old Grist attacks" in text and "👑" in text and "hesitates" not in text, name
