"""The 120 unique Gifts as data: counts, prices, growth, and the old library still readable (Plan 11d)."""
import json
import random
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from isekai_dm.ai.checks import resolve_check
from isekai_dm.bot.levelups import awakening_text
from isekai_dm.combat.combatant import from_character, sync_to_character
from isekai_dm.gifts.library import find, gift, load_library, unique_library
from isekai_dm.gifts.model import drawback_text, max_uses, power_text, recharge, text_at
from isekai_dm.gifts.parts import DRAWBACKS
from isekai_dm.gifts.prices import price_outside
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import Character
from isekai_dm.rules.gift_uses import gift_uses_left, spend_gift_use
from isekai_dm.rules.rest import long_rest

ALL = unique_library()
ROOT = Path(__file__).parents[1]


def _with(ch, name, **kw):
    return replace(ch, gift_id=find(name).id, **kw)


def test_there_are_120_and_each_is_unique():
    assert Counter(g.rank for g in ALL) == {"C": 48, "B": 36, "A": 24, "S": 12}
    assert Counter(g.where for g in ALL) == {"fight": 70, "story": 50}
    assert [g.id for g in ALL] == [f"u-{n:03d}" for n in range(1, 121)]
    assert len({g.name for g in ALL}) == len({g.text for g in ALL}) == len({g.flavor for g in ALL}) == 120
    assert not {g.name.lower() for g in ALL} & {g.name.lower() for g in load_library().gifts}


def test_healing_is_the_smallest_group():
    heals = [g for g in ALL if re.search(r"regain|your own HP", g.text)]
    assert [g.name for g in heals] == ["Returning Tide", "Heart's Exchange", "Green Hour"]
    assert {g.rank for g in heals} == {"S"}
    assert [g.name for g in ALL if "Temporary" in g.text] == ["Iron Supper"]


def test_every_gift_has_a_price_of_its_rank():
    for g in ALL:
        if g.price == "quirk":
            assert g.rank == "C", g
        else:
            assert DRAWBACKS[g.price].rank == g.rank, g
        assert "{" not in drawback_text(g) and "None" not in drawback_text(g), g
        assert bool(g.quest) == (g.rank in "AS"), g
        assert (g.rank == "C" and (g.per == "always" or g.name == "Kind Word")) == (g.price == "quirk"), g


def test_story_prices_make_sense_outside_a_fight():
    assert not [g.name for g in ALL if g.where == "story" and g.price in ("no-hide", "slowed", "next-attack", "poisoned")]


def test_every_quirk_is_a_real_skill(srd):
    assert all(srd.skill(g.price_arg) for g in ALL if g.price == "quirk")


@pytest.mark.parametrize("g", ALL, ids=lambda g: g.name)
def test_growth_is_told(g):
    one, three, five = (power_text(g, n) for n in (1, 3, 5))
    assert "{" not in one + three + five
    if g.grows == "late":
        assert one == three != five
        assert awakening_text(g, [], 3) is None and awakening_text(g, [], 5)
    else:
        assert len({one, three, five}) == 3
        assert awakening_text(g, [], 3) and awakening_text(g, [3], 5)


def test_growth_values():
    assert text_at(find("Nail Rain"), 5).startswith("Bonus Action: 4d6 piercing")
    assert max_uses(find("Pocket Gale"), 3) == 3 and max_uses(find("Stopped Clock"), 5) == 2
    assert recharge(find("Ricochet")) == "Short Rest" and max_uses(find("Lucky Thirteen"), 5) is None
    assert power_text(find("Old Grudge")).endswith("Once a fight.")


def test_old_gifts_still_read(srd, kaito):
    assert gift("gift-0001").name == "Hound's Nose"
    card = render_status(srd, _with(kaito, "Ember Veins"))
    assert "house rule · 2/2 per Long Rest" in card and "+2d6 fire" in card


def test_status_shows_a_unique_gift(srd, kaito):
    flat = " ".join(render_status(srd, _with(kaito, "Lantern Tongue")).split())
    assert "🌀 Gift: Lantern Tongue (B)" in flat and "1/1 per Long Rest" in flat
    assert "Disadvantage on saving throws against necrotic damage." in flat
    assert "1 a fight" in render_status(srd, _with(kaito, "Old Grudge"))
    assert "always on" in render_status(srd, _with(kaito, "Map Itch"))


def test_uses_and_rests(kaito):
    ch = spend_gift_use(_with(kaito, "Lantern Tongue"))
    assert gift_uses_left(ch) == 0 and gift_uses_left(long_rest(ch).character) == 1


def _check(srd, ch, skill, ability="cha", kind="check"):
    call = {"character": ch.name, "kind": kind, "ability": ability, "skill": skill, "dc": 10, "reason": "x"}
    return resolve_check(srd, {ch.name.lower(): (ch, True)}, call, random.Random(3))


def test_a_quirk_counts_in_and_out_of_fights(srd, kaito):
    from helpers import fight
    ch = _with(kaito, "Cat's Landing")            # Quirk: Persuasion
    assert len(_check(srd, ch, "Persuasion").check.roll.rolls) == 2
    assert len(_check(srd, ch, "Deception").check.roll.rolls) == 1
    enc, hero, _ = fight(srd, ch, [15, 3])
    assert enc._skill_check(srd, hero, "cha", "persuasion", 10).roll.total == 3


def test_a_weak_ability_counts_in_the_dms_saves(srd, kaito):
    assert len(_check(srd, _with(kaito, "Borrowed Face"), None, kind="save").check.roll.rolls) == 2


def test_the_next_check_price_waits_for_one_check(srd, kaito):
    ch, line = price_outside(_with(kaito, "Honest Coin"), random.Random(1))
    assert ch.gift_unsteady and "next ability check has Disadvantage" in line
    assert Character.from_dict(ch.to_dict()) == ch
    out = _check(srd, ch, "Deception")
    assert len(out.check.roll.rolls) == 2 and not out.character.gift_unsteady
    assert not long_rest(ch).character.gift_unsteady


def test_the_next_check_price_follows_into_a_fight(srd, kaito):
    from helpers import fight
    ch, _ = price_outside(_with(kaito, "Honest Coin"), random.Random(1))
    assert sync_to_character(from_character(srd, ch)).gift_unsteady         # not used up by the fight itself
    enc, hero, _ = fight(srd, ch, [15, 3])
    assert enc._skill_check(srd, hero, "cha", "persuasion", 10).roll.total == 3
    assert not sync_to_character(hero).gift_unsteady


def test_story_prices(kaito):
    rng = random.Random(1)
    tired, line = price_outside(_with(kaito, "Paper Road"), rng)
    assert tired.exhaustion == 1 and "Exhaustion" in line
    assert price_outside(replace(tired, exhaustion=5), rng)[0].exhaustion == 5
    bled, _ = price_outside(_with(kaito, "Unburnt Page"), rng)
    assert bled.current_hp == kaito.current_hp - 4
    assert price_outside(_with(kaito, "Unburnt Page", current_hp=2), rng)[0].current_hp == 1
    lessened, _ = price_outside(_with(kaito, "Unburnt Page", gift_quest_done=True), rng)
    assert lessened.current_hp == kaito.current_hp - 2
    deep = [price_outside(_with(kaito, "Unmade Wall"), random.Random(s))[0].exhaustion for s in range(40)]
    assert set(deep) == {1, 2}
    same, line = price_outside(_with(kaito, "Lantern Tongue"), rng)     # B prices stand all the time
    assert same == _with(kaito, "Lantern Tongue") and line == ""


def test_exhaustion_counts_in_the_dms_checks(srd, kaito):
    fresh, tired = (_check(srd, replace(kaito, exhaustion=n), "Deception").check for n in (0, 2))
    assert tired.total == fresh.total - 4


def test_no_borrowed_words():
    docs = [*ROOT.glob("572234506*.txt"), *ROOT.glob("1022388365*.txt")]
    if not docs:
        pytest.skip("the class documents are only on the author's machine")

    def runs(text):
        words = re.findall(r"[a-z']+", text.lower())
        return {tuple(words[i:i + 8]) for i in range(len(words) - 7)}
    theirs = set().union(*(runs(d.read_text(encoding="utf-8", errors="ignore")) for d in docs))
    for g in ALL:
        assert not runs(json.dumps(g.to_dict())) & theirs, g.name
