from dataclasses import replace

import pytest

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import find
from isekai_dm.present.gift_explain import offer_lines
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import Character
from isekai_dm.rules.gift_uses import gift_max_uses, gift_uses_left, spend_gift_use
from isekai_dm.rules.rest import long_rest, short_rest


def _with(ch, name, **kw):
    return replace(ch, gift_id=find(name).id, **kw)


def test_character_quest_flag_round_trips(kaito):
    ch = _with(kaito, "Second Heartbeat", gift_quest_done=True)
    assert Character.from_dict(ch.to_dict()) == ch
    old = kaito.to_dict()
    old.pop("gift_quest_done")
    assert Character.from_dict(old).gift_quest_done is False


def test_gift_uses(kaito):
    ch = _with(kaito, "Second Heartbeat")
    assert [gift_max_uses(replace(ch, level=lv)) for lv in (1, 3, 5)] == [1, 2, 3]
    assert gift_max_uses(_with(kaito, "Hound's Nose")) is None
    assert gift_max_uses(kaito) is None and gift_uses_left(kaito) is None
    spent = spend_gift_use(ch)
    assert gift_uses_left(spent) == 0
    with pytest.raises(GiftError, match="Second Heartbeat has no uses left until a Long Rest"):
        spend_gift_use(spent)


def test_rests_restore_gift_uses(srd, kaito):
    import random
    heart = spend_gift_use(_with(kaito, "Second Heartbeat"))
    assert gift_uses_left(short_rest(srd, heart, 0, random.Random(1)).character) == 0
    rested = long_rest(heart)
    assert gift_uses_left(rested.character) == 1
    assert any("Second Heartbeat" in n for n in rested.notes)
    short_id = next(g for g in __import__("isekai_dm.gifts.library", fromlist=["x"]).load_library().gifts
                    if g.trigger.endswith("short"))
    quick = spend_gift_use(replace(kaito, gift_id=short_id.id))
    after = short_rest(srd, quick, 0, random.Random(1))
    assert gift_uses_left(after.character) == 1
    assert any(short_id.name in n for n in after.notes)


def test_status_shows_gift(srd, kaito):
    text = render_status(srd, _with(kaito, "Ember Veins"))
    lines = text.splitlines()
    assert "🌀 Gift: Ember Veins (B)" in lines and "   house rule · 2/2 per Long Rest" in lines
    assert "+2d6 fire" in text
    flat = " ".join(line.strip() for line in lines)
    assert "Drawback: Disadvantage on saving throws against cold damage." in flat
    assert "🌀" not in render_status(srd, kaito)
    eye = render_status(srd, _with(kaito, "Stillwater Eye", gift_quest_done=True))
    eye_flat = " ".join(line.strip() for line in eye.splitlines())
    assert "(lessened by your quest)" in eye_flat and "Some factions hunt S-rank holders." in eye_flat
    from isekai_dm.present.status import WIDTH, _width
    assert all(_width(line) <= WIDTH for line in eye.splitlines())  # 🌀 counts as two columns


def test_offer_card():
    lines = offer_lines(find("Stillwater Eye"), number=2)
    text = "\n".join(lines)
    assert lines[0] == "🌀 Offer 2 · Stillwater Eye · Rank S (story-defining)"
    for needle in ("For one breath", "Power: As a Reaction when an attack would hit you", "the attack misses",
                   "Drawback: After each use, roll a d20", "Quest:", "Story heat:"):
        assert needle in text, needle
    plain = "\n".join(offer_lines(find("Ember Veins")))
    assert "Quest:" not in plain and plain.startswith("🌀 Ember Veins · Rank B (a useful trick)")
