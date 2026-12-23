"""Pictures of things: /item look, treasure and prizes."""
import io
import random

import pytest
from PIL import Image
from test_bot_loot import _rich, finish
from test_bot_portraits import opened
from test_bot_prizes import old, past  # noqa: F401 - old is a fixture
from test_house_art import hang

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.store import SqliteStore
from isekai_dm.present import house_art
from isekai_dm.present.item_image import FRAMES, item_strip
from isekai_dm.rules import gear
from isekai_dm.rules.items import Item
from isekai_dm.srd import load_srd

SRD = load_srd()
RED, TAN = (200, 40, 40), (180, 150, 90)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(house_art, "FOLDER", tmp_path)
    return tmp_path


@pytest.fixture
def core():
    c = BotCore(SqliteStore(), SRD, Settings(), clock=lambda: 10.0, rng=random.Random(1), senpai=())
    ch = build_pregen(SRD, "kaito")
    for item in (Item("", "ring-of-protection"), Item("", "spell-scroll", spell="fireball"),
                 Item("", "weapon-1", base="longsword"), Item("", "potion-of-healing"), Item("", "backpack")):
        ch = gear.add(SRD, ch, item)
    c.store.save_character("g", "u1", ch)
    return c


# --- the strip ------------------------------------------------------------------------------------------------
def test_the_strip(folder):
    assert item_strip(SRD, []) is None and item_strip(SRD, [Item("1", "ring-of-protection")]) is None
    hang(folder, "item/ring-of-protection", RED)
    hang(folder, "item/potion-of-healing", TAN)
    ring, potion, bare = Item("1", "ring-of-protection"), Item("2", "potion-of-healing"), Item("3", "diamond")
    img = opened(item_strip(SRD, [ring, bare, potion])).convert("RGB")
    one = opened(item_strip(SRD, [ring])).convert("RGB")
    assert one.getpixel((2, 40)) == FRAMES["Rare"] and one.getpixel((one.width // 2, one.height // 2)) == RED
    assert img.width > 2 * one.width - 1 and img.width < 3 * one.width                   # the diamond has no picture
    assert img.getpixel((img.width - 3, 40)) == FRAMES["Common"]
    assert opened(item_strip(SRD, [ring] * 9)).width == opened(item_strip(SRD, [ring] * 5)).width


# --- /item look -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,key,says", [
    ("Ring of Protection", "item/ring-of-protection", ("Rare", "+1 to AC and saving throws", "4,000 gp")),
    ("Scroll of Fireball", "item/spell-scroll", ("Uncommon", "Fireball", "300 gp")),
    ("Longsword +1", "item/longsword", ("Uncommon", "+1 to attack and damage", "415 gp")),
    ("Backpack", None, ("2 gp",)),
])
def test_look(folder, core, name, key, says):
    [plain] = core.command("g", "u1", "item_look", item=name)
    assert plain.image is None and plain.ephemeral and name.split(" of ")[0] in plain.text
    for part in says:
        assert part in plain.text, plain.text
    hang(folder, key or "item/something-else", RED)
    [r] = core.command("g", "u1", "item_look", item=name)
    assert r.text == plain.text and (r.image is not None) == (key is not None)


def test_look_at_nothing(core):
    [r] = core.command("g", "u1", "item_look", item="moon")
    assert "no moon" in r.text and r.ephemeral


# --- treasure and prizes ------------------------------------------------------------------------------------------
from test_bot_core import core as party_core  # noqa: F401 - a fixture


@pytest.mark.parametrize("painted", [False, True])
def test_treasure(folder, party_core, painted):  # noqa: F811
    if painted:
        hang(folder, "item/ring-of-protection", RED)
    _rich(party_core)
    out = finish(party_core, "Kaito")
    [treasure] = [r for r in out if "💰" in r.text]
    assert "Ring of Protection" in treasure.text and (treasure.image is not None) == painted
    assert sum(r.image_name == "treasure.png" for r in out) == painted


@pytest.mark.parametrize("painted", [False, True])
def test_a_prize(folder, old, painted):  # noqa: F811
    if painted:
        for p in house_art.pictures(SRD, ()):
            if p.key.startswith("item/"):
                hang(folder, p.key, RED)
    past(old.store)
    out = old.command("g", "u1", "session_start")
    [prize] = [r for r in out if "🎁" in r.text]
    assert (prize.image is not None) == painted


def test_a_new_prize(folder, party_core):  # noqa: F811
    from test_bot_core import _cup, _end_match
    for p in house_art.pictures(SRD, ()):
        if p.key.startswith("item/"):
            hang(folder, p.key, RED)
    seen = []
    real = party_core._fight_over
    party_core._fight_over = lambda *a: (seen.append(real(*a)), seen[-1])[1]
    _cup(party_core, solo=True)
    for _ in range(4):
        _end_match(party_core)
    [prize] = [r for out in seen for r in out if "🎁" in r.text]
    assert prize.image and prize.image_name == "treasure.png"


def test_a_picture_is_small_enough_for_discord(folder):
    hang(folder, "item/ring-of-protection", RED)
    data = item_strip(SRD, [Item("1", "ring-of-protection")] * 5)
    assert len(data) < 8_000_000 and Image.open(io.BytesIO(data)).width <= 2000
