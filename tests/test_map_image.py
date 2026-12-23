import io
import sys

import pytest
from PIL import Image

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.places import KINDS, arrive
from isekai_dm.bot.store import SqliteStore
from isekai_dm.present.map_image import icon, map_image, tiles
from isekai_dm.present.map_layout import Layout, Spot
from isekai_dm.present.map_text import map_text
from isekai_dm.srd import load_srd

T = 1_799_611_200.0


def spot(key, x=0, y=0, kind="settlement", heard=False, here=False, name=None):
    return Spot(key, name or key.title(), kind, x, y, heard, here)


def picture(layout):
    return Image.open(io.BytesIO(map_image(layout))).convert("RGB")


def long_line(n, down=False):
    return [spot(f"p{i}", *((0, i * 3) if down else (i * 3, 0)), name=f"The Very Long Name of Watchtower No {i:02}")
            for i in range(n)]


SMALL = Layout("The world you know", [spot("saltmere", here=True), spot("old mill", 0, -1, "building"),
                                      spot("chapel", 2, 0, "ruin", heard=True)],
               [("old mill", "saltmere", "north", 1), ("chapel", "saltmere", "east", 2)], 0)


def test_every_kind_has_an_icon():
    icons = {k: icon(k).tobytes() for k in KINDS}
    assert len(set(icons.values())) == len(KINDS)
    assert all(icon(k).size == (16, 16) for k in KINDS)


def test_the_same_bytes_twice():
    assert map_image(SMALL) == map_image(SMALL)


@pytest.mark.parametrize("spots", [
    long_line(25), long_line(25, down=True), [spot(f"p{i}", i % 5, i // 5, name="W" * 40) for i in range(25)],
    [spot("alone")]])
def test_names_fit(spots):
    out = Layout("W" * 40, spots, [], 15)
    size, cells = tiles(out)
    assert max(size) <= 2000 and len(map_image(out)) < 8_000_000 and picture(out).size == size
    for i, a in enumerate(cells):
        assert 0 <= a.x0 and 0 <= a.y0 and a.x1 <= size[0] and a.y1 <= size[1]
        for b in cells[i + 1:]:
            assert a.x1 <= b.x0 or b.x1 <= a.x0 or a.y1 <= b.y0 or b.y1 <= a.y0
    # and nothing is drawn outside a name's own cell: taking one place away changes only its cell
    if len(spots) == 25 and size == tiles(Layout(out.title, [*spots[:12], *spots[13:]], [], 15))[0]:
        from PIL import ImageChops
        gone = picture(Layout(out.title, [*spots[:12], *spots[13:]], [], 15))
        box, cell = ImageChops.difference(picture(out), gone).getbbox(), cells[12]
        assert cell.x0 <= box[0] and cell.y0 <= box[1] and box[2] <= cell.x1 and box[3] <= cell.y1


def _colors(img):
    return {c for _, c in img.getcolors(100_000)}


def test_here_and_heard():
    def cell(**kw):
        out = Layout("t", [spot("a", **kw)], [], 0)
        c = tiles(out)[1][0]
        return picture(out).crop((c.x0, c.y0, c.x1, c.y1))
    from isekai_dm.present.map_image import GOLD
    assert GOLD in _colors(cell(here=True)) and GOLD not in _colors(cell())
    assert cell(heard=True).tobytes() != cell().tobytes()


def test_map_text():
    text = map_text(SMALL)
    assert "Saltmere (you are here): Old Mill lies north, near; Chapel lies east, far." in text
    assert "Chapel (heard of)" in text and text.startswith("🗺️ The world you know")
    assert "15 more" in map_text(Layout("t", [spot("a")], [], 15))


# --- the command ------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def srd():
    return load_srd()


@pytest.fixture
def core(srd):
    import random
    core = BotCore(SqliteStore(), srd, Settings(), clock=lambda: T, rng=random.Random(1))
    for p, n in (("u1", "Kaito"), ("u2", "Mira")):
        core.command("g", p, "pregen", name=n)
    core.command("g", "u1", "party_create", name="Lanterns")
    return core


def visit(core, name="Saltmere", party="Lanterns", **more):
    out = arrive(core.store, "g", party, {"name": name, "kind": "settlement", "look": "Grey walls.", **more}, T)
    assert not out.error


def test_the_command(core):
    [none] = core.command("g", "u1", "map")
    assert none.text == "🗺️ No places on your map yet. They appear as you travel." and none.ephemeral
    visit(core)
    visit(core, "Gull Inn", inside="Saltmere")
    [world] = core.command("g", "u1", "map")
    assert world.ephemeral and world.image and world.image_name == "map.png" and "Saltmere" in world.text
    [town] = core.command("g", "u1", "map", place="the town of saltmere")
    assert town.image and town.image != world.image
    assert core.map_choices("g", "u1", "sal") == ["Saltmere"] and core.map_choices("g", "u1", "gull") == []
    [words] = core.command("g", "u1", "map", view="text")
    assert words.image is None and "Saltmere (you are here)" in words.text and words.ephemeral


def test_a_place_with_no_inside(core):
    visit(core)
    visit(core, "Glass Tower", party="Ravens")
    [r] = core.command("g", "u1", "map", place="Saltmere")
    assert "nothing" in r.text and r.image is None and r.ephemeral
    visit(core, "Gull Inn", inside="Saltmere")
    [r] = core.command("g", "u1", "map", place="Glass Tower")          # another party's: said as if it isn't there
    assert "Saltmere" in r.text and r.image is None
    assert r.text.replace("Glass Tower", "X") == core.command("g", "u1", "map", place="Nowhere")[0].text.replace("Nowhere",
                                                                                                                 "X")


def test_without_a_party(core):
    [r] = core.command("g", "u2", "map")
    assert "not in a party" in r.text and r.ephemeral


def test_without_pillow(core, monkeypatch):
    visit(core)
    monkeypatch.setitem(sys.modules, "isekai_dm.present.map_image", None)
    [r] = core.command("g", "u1", "map")
    assert r.image is None and "Saltmere (you are here)" in r.text
