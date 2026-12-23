import json
import random

import pytest

from isekai_dm.ai.painter import FakePainter, PainterError, Painting, Refused
from isekai_dm.bot import BotError
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.config import Settings
from isekai_dm.bot.death import leave_the_world
from isekai_dm.bot.gallery import GalleryError, open_gallery
from isekai_dm.bot.portraits import (
    DAY,
    ask,
    choose,
    forget_unfinished,
    next_reroll,
    paint,
    portrait_of,
    rerolls_left,
    set_look,
    touch,
)
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.store import SqliteStore

S = Settings()


class Artist:
    """The rules with a fake painter and a folder of pictures."""

    def __init__(self, srd, folder):
        self.store, self.srd = SqliteStore(), srd
        self.gallery, self.painter, self.now = open_gallery(str(folder)), FakePainter(), 1000.0
        self.new_character("u1", "Kaito")

    def new_character(self, player, name):
        take_pregen(self.srd, self.store, "g", player, name, random.Random(1))
        set_look(self.store, "g", name, "Tall, with a scar.")

    def ask(self, player="u1"):
        return ask(self.store, "g", player, S, self.now)

    def paint(self, player="u1"):
        return paint(self.store, self.gallery, self.painter, S, self.ask(player), self.now)

    def record(self, name="Kaito"):
        return load_profile(self.store, "g", name)["portrait"]

    def left(self, player="u1"):
        return rerolls_left(self.store.load_player("g", player), self.now)

    def of(self, name="Kaito"):
        return portrait_of(self.store, self.gallery, "g", name)

    def files(self):
        return sorted(p.stem for p in self.gallery._files._path.rglob("*.png"))

    def reroll_and_keep(self, new=True):
        self.paint()
        choose(self.store, self.gallery, "g", "u1", self.record()["new"], new)


@pytest.fixture
def a(srd, tmp_path):
    return Artist(srd, tmp_path)


def test_the_first_is_free(a):
    assert a.of() is None
    png = a.paint()
    assert a.of() == png and a.record()["new"] is None and a.left() == 2
    assert "Tall, with a scar." in a.painter.prompts[0] and "Human Rogue" in a.painter.prompts[0]
    [spent] = a.store.spend_since("g", 0)
    assert (spent.kind, spent.cents, spent.note) == ("image", 2, "portrait of Kaito")


def test_two_rerolls_then_thirty_days(a):
    a.paint()
    a.reroll_and_keep()
    assert a.left() == 1
    a.now += 5 * DAY
    a.reroll_and_keep()
    assert a.left() == 0
    with pytest.raises(BotError, match=rf"<t:{int(a.now + 30 * DAY)}:D>"):
        a.ask()
    assert next_reroll(a.store.load_player("g", "u1")) == a.now + 30 * DAY
    a.now += 30 * DAY
    assert a.left() == 1
    a.now += 60 * DAY
    assert a.left() == 1                              # they don't pile up
    a.reroll_and_keep()
    assert a.left() == 0


def test_by_player(a):
    a.paint()
    a.reroll_and_keep()
    a.reroll_and_keep()
    a.store.lay_to_rest("g", "u1", "retired")
    a.new_character("u1", "Mira")
    assert a.of("Mira") is None and a.paint() == a.of("Mira")
    assert a.left() == 0
    with pytest.raises(BotError):
        a.ask()
    a.new_character("u2", "Rin")
    a.paint("u2")
    assert a.left("u2") == 2


@pytest.mark.parametrize("new", [True, False])
def test_choose(a, new):
    old = a.paint()
    made = a.paint()
    assert a.of() == old and len(a.files()) == 2      # until the choice, the old one stays in use
    pending = a.record()["new"]
    choose(a.store, a.gallery, "g", "u1", pending, new)
    assert a.of() == (made if new else old) and a.files() == [a.record()["kept"]]
    with pytest.raises(BotError):                     # an old button
        choose(a.store, a.gallery, "g", "u1", pending, not new)


def test_choose_before_another(a):
    a.paint()
    a.paint()
    with pytest.raises(BotError, match="[Cc]hoose"):
        a.ask()
    assert a.left() == 1


def test_not_yours(a):
    a.paint()
    a.paint()
    a.new_character("u2", "Rin")
    with pytest.raises(BotError):
        choose(a.store, a.gallery, "g", "u2", a.record()["new"], True)
    assert a.record()["new"]


class Fails:
    def __init__(self, error):
        self.error = error

    def paint(self, prompt, who=""):
        raise self.error


@pytest.mark.parametrize("error,says", [(Refused("x"), "/portrait describe"), (PainterError("x"), "[Tt]ry again")])
def test_a_failed_painting_costs_nothing(a, error, says):
    a.paint()
    a.painter = Fails(error)
    with pytest.raises(BotError, match=says):
        a.paint()
    assert a.left() == 2 and a.record()["new"] is None and len(a.store.spend_since("g", 0)) == 1
    a.painter = FakePainter()
    a.paint()                                         # and the artist is free again


def test_what_was_charged_is_recorded_even_if_saving_fails(a, monkeypatch):
    a.paint()

    def broken(*_):
        raise GalleryError("S3")
    monkeypatch.setattr(a.gallery, "save", broken)
    with pytest.raises(BotError):
        a.paint()
    assert a.left() == 2 and len(a.store.spend_since("g", 0)) == 2


def test_a_picture_that_isnt_one(a):
    class Junk:
        def paint(self, prompt, who=""):
            return Painting(b"not a picture", FakePainter().paint("x").usage)
    a.painter = Junk()
    with pytest.raises(BotError):
        a.paint()
    assert a.of() is None and len(a.store.spend_since("g", 0)) == 1
    a.painter = FakePainter()
    a.paint()


def test_over_the_limit(a):
    a.store.record_spend("g", a.now, "image", 499, "x")
    with pytest.raises(BotError, match="month"):
        a.ask()
    assert a.store.load_player("g", "u1")["painting"] is None


def test_pressed_twice(a):
    a.paint()
    job = a.ask()
    with pytest.raises(BotError, match="already"):
        a.ask()
    assert a.left() == 1
    paint(a.store, a.gallery, a.painter, S, job, a.now)
    assert a.left() == 1


def test_after_a_restart(a):
    a.paint()
    job = a.ask()
    forget_unfinished(a.store, "g", running={job.id})
    assert a.left() == 1                              # that one is still being painted
    forget_unfinished(a.store, "g", running=set())
    assert a.left() == 2
    a.paint()


def test_dies_before_choosing(a):
    old = a.paint()
    a.paint()
    label = leave_the_world(a.store, "g", "u1", "Kaito", 0, "gone")
    a.new_character("u1", "Kaito")                    # the same name again
    assert a.of(label) == old and a.record(label)["new"] and a.record() is None
    choose(a.store, a.gallery, "g", "u1", a.record(label)["new"], True)
    assert a.of(label) != old


def test_dies_while_being_painted(a):
    job = a.ask()
    label = leave_the_world(a.store, "g", "u1", "Kaito", 0, "gone")
    a.new_character("u1", "Kaito")
    png = paint(a.store, a.gallery, a.painter, S, job, a.now)
    assert a.of(label) == png and a.record() is None


def test_no_look(a):
    change_profile(a.store, "g", "Kaito", lambda p: p.update(appearance=" "))
    with pytest.raises(BotError, match="/portrait describe"):
        a.ask()
    for bad in ("word " * 81, "x" * 601, "  "):
        with pytest.raises(BotError):
            set_look(a.store, "g", "Kaito", bad)


def test_no_character(a):
    with pytest.raises(BotError, match="character"):
        a.ask("u9")


def test_touch_once_a_day(a, monkeypatch):
    a.paint()
    writes = []
    real = a.store.save_profile
    monkeypatch.setattr(a.store, "save_profile", lambda *args: (writes.append(1), real(*args)))
    touch(a.store, "g", "Kaito", a.now + 10)
    assert not writes
    touch(a.store, "g", "Kaito", a.now + DAY)
    assert len(writes) == 1 and a.record()["used"] == a.now + DAY
    touch(a.store, "g", "Nobody", a.now)
    assert a.store.load_profile("g", "Nobody") is None


def test_old_data(a):
    a.store.save_profile("g", "Old", {"backstory": "x"})
    assert load_profile(a.store, "g", "Old")["portrait"] is None and a.of("Old") is None
    data = json.loads(json.dumps(export_all(a.store, 0)))
    assert "players" in data["tables"]
    del data["tables"]["players"]
    copy = SqliteStore()
    import_all(copy, data)
    assert rerolls_left(copy.load_player("g", "u1"), 0) == 2


def test_backups_carry_the_rerolls(a):
    a.paint()
    a.reroll_and_keep()
    copy = SqliteStore()
    import_all(copy, export_all(a.store, 0))
    assert copy.load_player("g", "u1") == a.store.load_player("g", "u1")
    assert load_profile(copy, "g", "Kaito")["portrait"] == a.record()
