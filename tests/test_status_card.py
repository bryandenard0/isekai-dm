"""The status card: the character sheet as a picture."""
import io
from dataclasses import replace

import pytest
from PIL import Image

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.store import SqliteStore
from isekai_dm.present import status_card as sc
from isekai_dm.present.level_card import GOLD, GREEN, RED, TIMES, W
from isekai_dm.present.status import render_status, status_words
from isekai_dm.srd import load_srd

SRD = load_srd()


def who(key="mira", level=1, **changes):
    ch = build_pregen(SRD, key)
    while ch.level < level:
        ch, _ = apply_level_up(SRD, ch)
    return replace(ch, **changes)


def small(png):
    img = Image.open(io.BytesIO(png)).convert("RGB")
    return img.resize((img.width // TIMES, img.height // TIMES), Image.Resampling.NEAREST)


def bar(ch):
    """The colour the HP bar starts with, and how much of it is filled."""
    img = small(sc.status_card(SRD, ch))
    row = [img.getpixel((x, sc.BAR + 3)) for x in range(sc.LEFT + 1, sc.RIGHT)]
    return row[0], row.count(row[0]) / len(row)


def test_every_ready_made_character_fits_at_every_level():
    for key in ("goro", "kaito", "mei", "mira", "rin", "sora"):
        for level in range(1, 6):
            ch = who(key, level)
            png = sc.status_card(SRD, ch)
            assert small(png).width == W and png == sc.status_card(SRD, ch)


def test_the_bar_shows_how_hurt_they_are():
    ch = who(level=5)
    for part, color in ((1, GREEN), (0.4, GOLD), (0.2, RED)):
        hp = int(ch.max_hp * part)
        found, filled = bar(replace(ch, current_hp=hp))
        assert found == color and filled == pytest.approx(hp / ch.max_hp, abs=0.02)
    assert bar(replace(ch, current_hp=0))[0] not in (GREEN, GOLD, RED)


def test_long_lines_fold_and_nothing_is_lost():
    text = "Katana (Longsword rules), Kunai (Dagger rules), Hankyu (Shortbow rules), Tessen (Club rules)"
    lines = sc.fold(text, 120, 260)
    assert len(lines) > 1 and " ".join(lines) == text
    assert sc.mask(lines[0]).width <= 120 and all(sc.mask(x).width <= 260 for x in lines[1:])


def test_the_lines_say_what_the_sheet_says():
    for key in ("goro", "kaito", "mei", "mira", "rin", "sora"):
        ch = who(key, 3)
        sheet = " ".join(render_status(SRD, ch).split())
        for r in sc.rows(SRD, ch):
            assert r.label in sheet and (r.uses is None or f"{r.label} {r.uses[0]}/{r.uses[1]}" in sheet)
            assert not r.text or r.text in sheet


def test_the_fallen_are_grey():
    colors = small(sc.status_card(SRD, who(current_hp=0), fallen=True)).getcolors(99999)
    assert all(max(c) - min(c) <= 1 for _, c in colors)


def test_the_words_below_have_what_the_card_leaves_out():
    text = status_words(SRD, who(), duels={"won": 2, "lost": 1})
    assert "STR +5" in text and "2 won, 1 lost" in text


# --- in the bot -----------------------------------------------------------------------------------------
@pytest.fixture
def core():
    c = BotCore(SqliteStore(), SRD, Settings(), clock=lambda: 0.0)
    c.command("g", "u1", "pregen", name="Mira")
    return c


def test_status_sends_the_card_then_the_words(core):
    card, *words = core.command("g", "u1", "status")
    ch = core.store.character_of("g", "u1")
    assert card.image == sc.status_card(SRD, ch) and card.image_name == "status.png" and card.text == ""
    assert card.alt == render_status(SRD, ch)
    assert card.ephemeral and words and all(r.ephemeral for r in words)
    assert "Drawback" in "".join(r.text for r in words)


def test_without_a_picture_the_sheet_is_sent_as_before(core, monkeypatch):
    def broken(*_a, **_k):
        raise OSError("no")
    monkeypatch.setattr(sc, "status_card", broken)
    out = core.command("g", "u1", "status")
    assert out[0].code and "STATUS · Mira" in out[0].text and all(r.image is None and r.ephemeral for r in out)


def test_the_picture_carries_its_words_for_screen_readers():
    pytest.importorskip("discord")
    from isekai_dm.bot.core import Reply
    from isekai_dm.bot.discord_app import attach
    assert attach(Reply("", image=b"x", alt="a" * 3000))["file"].description == "a" * 1021 + "..."
    assert attach(Reply("", image=b"x"))["file"].description is None
