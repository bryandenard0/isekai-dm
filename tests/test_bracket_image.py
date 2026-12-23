"""The tournament bracket as a picture."""
import random

import pytest
from PIL import ImageDraw
from test_bot_portraits import opened
from test_bot_tournament import party, tourney
from test_house_art import hang

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.tournament import Division, Tournament, bracket_text, match_over, save_tournament
from isekai_dm.present import house_art
from isekai_dm.present.bracket_image import DIM, GOLD, LINE, boxes, bracket_image, fit
from isekai_dm.srd import load_srd

SRD = load_srd()


@pytest.fixture
def arena(tmp_path, monkeypatch):
    monkeypatch.setattr(house_art, "FOLDER", tmp_path)
    hang(tmp_path, "arena", (190, 180, 150))
    return tmp_path


def test_without_art():
    assert bracket_image(tourney(), 0) is None


def column(d, n):
    return [b for b in boxes(d) if b.round == n]


def test_the_boxes():
    t = tourney("team")
    d = t.divisions[0]
    assert [b.name for b in column(d, 0)] == d.seats and {b.state for b in column(d, 0)} == {"waiting"}
    assert [len(column(d, n)) for n in range(5)] == [16, 8, 4, 2, 1] and all(not b.name for b in column(d, 1))
    match_over(t, True)
    first, second = column(d, 0), column(d, 1)
    assert [b.name for b in second] == [d.seats[s] for s in d.winners[0]]
    for i, b in enumerate(first):
        assert b.state == ("won" if i in d.winners[0] else "lost")
    assert first[0].ours and second[0].ours and not first[1].ours
    for _ in range(3):
        match_over(t, True)
    [champion] = column(d, 4)
    assert champion.name == d.seats[0] and champion.state == "won"


def test_a_round_half_played():
    d = Division("Lanterns", ["u1"], [f"Fighter {i}" for i in range(16)], results={"2": 3})
    assert column(d, 1)[1].name == "Fighter 3" and [b.state for b in column(d, 0)[:4]] == ["waiting", "waiting", "lost", "won"]
    assert column(d, 1)[0].name == ""


@pytest.mark.parametrize("seats", [8, 16])
def test_every_name_fits(arena, seats):
    names = [f"{i:02d} {'Alexandria of the Long Northern Road x'[:37]}" for i in range(seats)]
    assert len(names[0]) == 40
    t = Tournament("Lanterns", "the Ember Cup", "Saltmere", fmt="team", divisions=[Division("Lanterns", ["u1"], names)])
    img = opened(bracket_image(t, 0))
    draw = ImageDraw.Draw(img)
    for b in boxes(t.divisions[0]):
        assert 0 <= b.x0 < b.x1 <= img.width and 0 <= b.y0 < b.y1 <= img.height
        text, font = fit(draw, b.name, b.x1 - b.x0 - 12)
        assert text == b.name and draw.textlength(text, font=font) <= b.x1 - b.x0 - 12
    text, font = fit(draw, "W" * 40, 200)
    assert draw.textlength(text, font=font) <= 200 and text.endswith("…")


def test_winners_are_gold_and_losers_dim(arena):
    t = tourney("team")
    match_over(t, True)
    img = opened(bracket_image(t, 0)).convert("RGB")
    edge = {b.state: img.getpixel((b.x0 + 20, b.y0)) for b in boxes(t.divisions[0]) if b.round == 0 and not b.ours}
    assert edge["won"] == GOLD and edge["lost"] == DIM
    assert img.getpixel((column(t.divisions[0], 1)[1].x0 + 20, column(t.divisions[0], 1)[1].y0)) == LINE
    assert bracket_image(t, 0) == bracket_image(t, 0)


def cup(fmt):
    core = BotCore(party(), SRD, Settings(), clock=lambda: 10.0, rng=random.Random(1), senpai=())
    core.thread_created("g", "Lanterns", "t1")
    save_tournament(core.store, "g", tourney(fmt))
    return core


@pytest.mark.parametrize("fmt,count", [("team", 1), ("rivals", 1), ("alone", 2)])
def test_the_words_stay(arena, fmt, count):
    core = cup(fmt)
    out = core.command("g", "u1", "bracket")
    assert "\n".join(r.text for r in out if r.text) == bracket_text(tourney(fmt)) and all(r.ephemeral for r in out)
    assert sum(r.image is not None for r in out) == count and len({r.image for r in out if r.image}) == count
    core.command("g", "u1", "session_start")
    out = core.tick(["g"])
    assert sum(r.image_name == "bracket.png" and r.channel == "t1" for r in out) == count


def test_no_picture_no_change():
    core = cup("alone")
    assert all(r.image is None for r in core.command("g", "u1", "bracket"))
