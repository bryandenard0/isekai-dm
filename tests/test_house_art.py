"""The pictures made once: which there are, painting them, and who shows them."""
import io
import random

import pytest
from PIL import Image
from test_bot_portraits import Table, labels
from test_bot_senpai import CAST, lanterns

from isekai_dm import cli_art
from isekai_dm.ai.painter import STYLE, FakePainter, PainterError
from isekai_dm.bot.config import Settings
from isekai_dm.bot.profiles import PREGEN_LOOKS, PREGEN_THREADS, load_profile
from isekai_dm.bot.senpai import load_cast
from isekai_dm.bot.store import SqliteStore
from isekai_dm.present import house_art
from isekai_dm.present.house_art import FLOOR_KEYS, house, item_key, pictures, senpai_key
from isekai_dm.present.pixels import enlarge, pixelate
from isekai_dm.rules.items import CATALOGUE, Item
from isekai_dm.rules.reskins import RESKINS
from isekai_dm.srd import load_srd

SRD = load_srd()
ALL = pictures(SRD, CAST)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(house_art, "FOLDER", tmp_path / "house")
    return tmp_path / "house"


def hang(folder, key, color=(200, 80, 40)):
    img = Image.new("RGB", (256, 256), color)
    out = io.BytesIO()
    img.save(out, format="PNG")
    path = folder / f"{key}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pixelate(out.getvalue()))
    house.cache_clear()
    return path.read_bytes()


# --- the list ---------------------------------------------------------------------------------------------
def test_the_list():
    keys = [p.key for p in ALL]
    assert len(keys) == len(set(keys)) == 105
    kinds = {k: sum(key.split("/")[0] == k for key in keys) for k in ("senpai", "pregen", "item", "tile", "arena")}
    assert kinds == {"senpai": 10, "pregen": 6, "item": 82, "tile": 6, "arena": 1}
    assert {p.grid for p in ALL if p.key.startswith("tile/")} == {64}
    assert {p.grid for p in ALL if not p.key.startswith("tile/")} == {128}
    for p in ALL:
        assert (house_art.TILE_STYLE if p.key.startswith("tile/") else STYLE) in p.prompt and len(p.prompt) < 1600, p.key
    assert {senpai_key(s) for s in CAST} <= set(keys) and {f"tile/{k}" for k in FLOOR_KEYS} <= set(keys)


def test_tiles_are_lit_evenly():
    """A brighter corner would show as a grid of patches across the board."""
    for p in ALL:
        if p.key.startswith("tile/"):
            assert "upper left" not in p.prompt and "even light" in p.prompt and "No text, letters" in p.prompt, p.key


def test_the_ready_made_are_painted_as_who_they_are():
    prompts = {p.key: p.prompt for p in ALL}
    assert "feminine" in prompts["pregen/mira"] and " masculine" in prompts["pregen/goro"]


def test_every_item_has_a_picture():
    keys = {p.key for p in ALL}
    gear = [r["index"] for r in SRD.equipment_records()
            if {c["index"] for c in r.get("equipment_categories", [])} & {"weapons", "armor"}
            and r["index"] not in ("unarmed-strike", "improvised-weapon")]
    for index in (*gear, *RESKINS):
        assert item_key(Item("1", index)) in keys, index
    for key, m in CATALOGUE.items():
        base = {"weapon": "Katana", "armor": "chain-mail"}.get(m.base)
        assert item_key(Item("1", key, base=base)) in keys, key
    assert item_key(Item("1", "weapon-1", base="Katana")) == item_key(Item("2", "katana"))
    assert item_key(Item("1", "rope-hempen-50-feet")) not in keys                # and it's drawn without one


def test_a_katana_shows_the_iai_blade():
    keys = {p.key for p in ALL}
    assert item_key(Item("1", "katana")) == item_key(Item("2", "weapon-1", base="Katana")) == "item/iai-blade"
    assert "item/iai-blade" in keys and "item/katana" not in keys


def test_the_looks_are_used():
    prompts = {p.key: p.prompt for p in ALL}
    assert "moss-green hooded cloak" in prompts["senpai/hayate"]
    assert set(PREGEN_LOOKS) == set(PREGEN_THREADS)
    assert all(len(v.split()) <= 80 and v in prompts[f"pregen/{k}"] for k, v in PREGEN_LOOKS.items())


def test_a_file_without_looks(tmp_path):
    import re
    from pathlib import Path
    text = re.sub(r"^- Look:.*\n", "", Path("lore/senpai.md").read_text(encoding="utf-8"), flags=re.MULTILINE)
    f = tmp_path / "old.md"
    f.write_text(text, encoding="utf-8")
    cast = load_cast(f, SRD)
    assert all(s.look == "" for s in cast) and all(s.look for s in CAST)
    old = {p.key: p.prompt for p in pictures(SRD, cast)}
    assert len(old) == 105 and cast[0].personality in old["senpai/hayate"]       # so they still get a face


# --- painting them ------------------------------------------------------------------------------------------
def run(*argv, painter=None):
    return cli_art.art(list(argv), SRD, CAST, Settings(), painter)


def test_paint_asks_first(folder, capsys):
    fake = FakePainter()
    assert run("paint", painter=fake) == 0
    out = capsys.readouterr().out
    assert "105 pictures" in out and "$1.49" in out and "--yes" in out
    assert not fake.prompts and not folder.exists()


def test_paint(folder, capsys):
    old = hang(folder, "tile/wall")
    fake = FakePainter()
    assert run("paint", "--only", "tile/", "--yes", painter=fake) == 0
    assert len(fake.prompts) == 5 and (folder / "tile/wall.png").read_bytes() == old
    assert Image.open(folder / "tile/floor.png").size == (64, 64) and house("tile/floor")
    assert run("paint", "--only", "tile/", "--yes", painter=fake) == 0
    assert len(fake.prompts) == 5 and "Nothing to paint" in capsys.readouterr().out


def test_the_limit(folder, capsys):
    fake = FakePainter()
    assert run("paint", "--limit", "0.05", "--yes", painter=fake) == 1
    assert len(fake.prompts) == 3 and len(list(folder.rglob("*.png"))) == 3
    assert "limit" in capsys.readouterr().out


class Moody(FakePainter):
    """Fails on the calls it's told to."""

    def __init__(self, bad):
        super().__init__()
        self.bad, self.calls = bad, 0

    def paint(self, prompt, who=""):
        self.calls += 1
        if self.calls in self.bad:
            raise PainterError("The painting failed.")
        return super().paint(prompt, who)


def test_a_failure_doesnt_stop_it(folder, capsys):
    painter = Moody({2})
    assert run("paint", "--only", "tile/", "--yes", painter=painter) == 1
    assert painter.calls == 6 and len(list(folder.rglob("*.png"))) == 5
    assert "1 failed" in capsys.readouterr().out


def test_three_failures_in_a_row_do(folder):
    painter = Moody(set(range(1, 99)))
    assert run("paint", "--yes", painter=painter) == 1
    assert painter.calls == 3


def test_redo(folder, capsys):
    old = hang(folder, "senpai/hayate")
    fake = FakePainter()
    assert run("paint", "--redo", "senpai/hayate", "--yes", painter=fake) == 0
    assert len(fake.prompts) == 1 and (folder / "senpai/hayate.png").read_bytes() != old
    assert run("paint", "--redo", "senpai/nobody", "--yes", painter=fake) == 2
    assert "senpai/nobody" in capsys.readouterr().err


def test_no_key(folder, capsys):
    assert run("paint", "--yes") == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_list_and_sheet(folder, tmp_path, capsys):
    hang(folder, "arena")
    assert run("list") == 0
    out = capsys.readouterr().out
    assert "✔ arena" in out and "· senpai/hayate" in out and "1 of 105" in out
    assert run("sheet", str(tmp_path / "sheet.png")) == 0
    img = Image.open(tmp_path / "sheet.png")
    assert img.width > 1000 and img.height > 1000


# --- who shows them -----------------------------------------------------------------------------------------
def test_house_is_none_without_a_picture(folder):
    assert house("senpai/hayate") is None


def _senpai_core(store):
    from isekai_dm.bot.core import BotCore
    return BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(1), senpai=CAST[:2])


def test_the_senpai_show_their_face(folder):
    for painted in (False, True):
        faces = {s.name: hang(folder, senpai_key(s), (90 * i, 90, 40)) for i, s in enumerate(CAST[:2])} if painted else {}
        core = _senpai_core(lanterns(("u1", "kaito")))
        core.thread_created("g", "Lanterns", "t1")
        core.command("g", "u1", "here")
        out = core.command("g", "u1", "session_start")
        [intro] = [r for r in out if "will look after" in r.text]
        mine = core.store.load_party("g", "Lanterns")["senpai"]["name"]
        face = enlarge(faces[mine]) if painted else None
        assert intro.channel == "t1" and intro.image == face
        assert core.command("g", "u1", "senpai")[0].image == face
        [new] = core.command("g", "u1", "senpai", swap=True)
        other = next(s.name for s in CAST[:2] if s.name != mine)
        assert new.image == (enlarge(faces[other]) if painted else None)


def test_a_ready_made_face(folder, srd, tmp_path):
    face = hang(folder, "pregen/kaito")
    t = Table(srd, tmp_path)
    change = load_profile(SqliteStore(), "g", "Kaito")
    t.store.save_profile("g", "Kaito", change)
    assert change["appearance"] == PREGEN_LOOKS["kaito"]
    assert t.of() == face and t.record() is None
    [r] = t.portrait()
    assert r.image == enlarge(face) and labels(r) == ["Paint me", "Not now"]
    t.core.painter = None
    [r] = t.portrait()
    assert r.image == enlarge(face) and not r.buttons
    t.core.command("g", "u1", "portrait", describe="Not that face at all.")
    assert t.of() is None                                    # a different look, so not this face


def test_a_painting_replaces_the_ready_made_face(folder, srd, tmp_path):
    face = hang(folder, "pregen/kaito")
    t = Table(srd, tmp_path)
    t.store.save_profile("g", "Kaito", load_profile(SqliteStore(), "g", "Kaito"))
    t.painted()
    assert t.of() not in (None, face) and t.left() == 2
