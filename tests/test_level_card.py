"""The level-up card: a portrait, the new level, and what's worth celebrating."""
import io
from dataclasses import replace

import pytest
from PIL import Image

from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.present.level_card import (
    GOLD,
    LEFT,
    MARK,
    RIGHT,
    TIMES,
    VIOLET,
    H,
    W,
    cut,
    highlights,
    level_card,
    party_cards,
    plain,
)
from isekai_dm.srd import load_srd

SRD = load_srd()


def step(key, to):
    """(before, after) for this ready-made character reaching level `to`."""
    ch = build_pregen(SRD, key)
    while ch.level < to:
        before = ch
        ch, _ = apply_level_up(SRD, ch)
    return before, ch


def opened(png):
    return Image.open(io.BytesIO(png)).convert("RGB")


def small(png):
    """Back on the card's own grid."""
    return opened(png).resize((W, H), Image.Resampling.NEAREST)


def texts(key, to, gift=None):
    return [text for _, text in highlights(SRD, *step(key, to), gift)]


def face(color=(10, 200, 30)):
    out = io.BytesIO()
    Image.new("RGB", (128, 128), color).save(out, "PNG")
    return out.getvalue()


def test_highlights_are_the_big_things_first():
    assert texts("kaito", 2) == ["Cunning Action"]
    assert texts("kaito", 3) == ["Thief", "Steady Aim"]
    assert texts("mira", 4) == ["STR 17 → 18", "CON 15 → 16"]
    assert "Extra Attack" in texts("mira", 5)


def test_a_gift_always_has_a_line():
    assert texts("mira", 4, "Ember Veins") == ["STR 17 → 18", "CON 15 → 16", "Ember Veins awakens"]
    five = texts("mira", 5, "Ember Veins")
    assert len(five) <= 3 and five[-1] == "Ember Veins awakens"
    assert texts("mira", 5, "Merchant's Ghost of Ash")[-1] == "Merchant's Ghost of Ash"     # no room for more


@pytest.mark.parametrize("key", ["goro", "kaito", "mei", "mira", "rin", "sora"])
@pytest.mark.parametrize("to", [2, 3, 4, 5])
def test_every_level_has_something_to_show(key, to):
    lines = texts(key, to)
    assert 1 <= len(lines) <= 3 and not any("Subclass" in t or "Ability Score" in t or "Memorize" in t for t in lines)


def test_the_card_shows_the_portrait():
    png = level_card(SRD, *step("mira", 4), face())
    assert opened(png).size == (W * TIMES, H * TIMES) and small(png).getpixel((70, 70)) == (10, 200, 30)
    assert png == level_card(SRD, *step("mira", 4), face())                 # the same every time


def test_an_awakening_changes_the_frame():
    def colors(gift):
        return {c for _, c in small(level_card(SRD, *step("mira", 4), face(), gift)).getcolors(9999)}
    assert VIOLET not in colors(None) and GOLD in colors(None) and VIOLET in colors("Ember Veins")


@pytest.mark.parametrize("picture", [None, b"not a picture"])
def test_a_letter_without_a_portrait(picture):
    before, after = step("mira", 2)
    kaito = replace(before, name="Kaito"), replace(after, name="Kaito")
    m, k = (small(level_card(SRD, *who, picture)).crop((10, 10, 138, 138)) for who in ((before, after), kaito))
    assert m.tobytes() != k.tobytes()


@pytest.mark.parametrize("name", ["Zoë", "Łucja", "カイト", "W" * 60, "Ann’s Shadow"])
def test_any_name_stays_on_the_card(name):
    before, after = step("mira", 4)
    img = small(level_card(SRD, replace(before, name=name), replace(after, name=name), None, "Ember Veins"))
    edge = {img.getpixel((W - 5, y)) for y in range(20, H - 20)}
    assert len(edge) == 1                                                  # nothing runs into the border


def test_letters_the_font_lacks():
    """No boxes: the plain letter where there is one, otherwise nothing."""
    assert [plain(n) for n in ("Zoë", "Łucja", "Ağış", "カイト", "Ann’s", "Mira カ")] == [
        "Zoë", "Lucja", "Agis", "", "Ann's", "Mira"]


def test_feature_names_fit():
    assert not any(cut(name, RIGHT - LEFT - MARK) != name for name in ("Font of Inspiration", "Cunning Action"))
    assert cut("Merchant's Ghost of Ash", 60).endswith("...")


def test_the_partys_cards_two_to_a_row():
    cards = [level_card(SRD, *step(k, 2)) for k in ("kaito", "mira", "rin")]
    w, h = W * TIMES, H * TIMES
    assert party_cards(cards[:1]) == cards[0]
    two, three = opened(party_cards(cards[:2])), opened(party_cards(cards))
    assert two.width > 2 * w and h <= two.height < 2 * h
    assert three.width == two.width and three.height > 2 * h
    assert two.crop((0, 0, w, h)).tobytes() == opened(cards[0]).tobytes()
