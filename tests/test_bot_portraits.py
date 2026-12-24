import json
import random

import pytest

from isekai_dm.ai.painter import FakePainter, NoCredit, PainterError, Painting, Refused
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


# --- Task 4: /portrait ---------------------------------------------------------------------------------

class Table(Artist):
    """The same, through BotCore's commands and buttons."""

    def __init__(self, srd, folder, painter=True):
        from isekai_dm.bot.core import BotCore
        self.srd, self.now = srd, 1000.0
        self.gallery, self.painter = open_gallery(str(folder)), FakePainter()
        self.store = SqliteStore()
        self.core = BotCore(self.store, srd, S, clock=lambda: self.now, rng=random.Random(1), senpai=(),
                            painter=self.painter if painter else None, gallery=self.gallery)
        self.new_character("u1", "Kaito")

    def portrait(self, player="u1", **args):
        return self.core.command("g", player, "portrait", **args)

    def press(self, reply, label, player="u1"):
        """Press a button and, as the adapter does, make the painting it asks for."""
        button = next(b for b in reply.buttons if b.label.startswith(label))
        assert len(button.custom_id) <= 100
        out = self.core.button("g", player, button.custom_id)
        return out + [r for x in out if x.job for r in self.core.paint(x.job)]

    def painted(self):
        return self.press(self.portrait()[-1], "Paint me")[-1]


@pytest.fixture
def t(srd, tmp_path):
    return Table(srd, tmp_path)


def labels(reply):
    return [b.label for b in reply.buttons]


def test_agree_once(t):
    for _ in range(2):
        [offer] = t.portrait()
        assert "gender go to OpenAI" in offer.text and "under 18" in offer.text and offer.ephemeral
        assert labels(offer) == ["Paint me", "Not now"] and offer.image is None
    out = t.press(offer, "Not now")
    assert out[0].edit and not out[0].buttons and not t.painter.prompts
    t.painted()
    t.store.lay_to_rest("g", "u1")
    t.new_character("u1", "Mira")
    [offer] = t.portrait()
    assert "OpenAI" not in offer.text and labels(offer) == ["Paint me"]


def test_the_picture(t):
    from isekai_dm.present.pixels import enlarge
    working, shown = t.press(t.portrait()[0], "Paint me")
    assert working.edit and "at work" in working.text and not working.buttons
    assert shown.ephemeral and shown.image == enlarge(t.of()) and shown.image_name == "portrait.png"
    assert labels(shown) == ["Reroll (2 left)"]
    old = t.of()
    both = t.press(shown, "Reroll")[-1]
    assert labels(both) == ["Keep the new one", "Keep the old one"] and both.ephemeral
    assert opened(both.image).width > 2 * 512 and t.of() == old
    [again] = t.portrait()
    assert labels(again) == labels(both) and again.image == both.image
    kept = t.press(both, "Keep the new one")
    assert kept[0].edit and kept[-1].image == enlarge(t.of()) and t.of() != old
    assert labels(kept[-1]) == ["Reroll (1 left)"]
    last = t.press(t.press(kept[-1], "Reroll")[-1], "Keep the old one")[-1]
    assert not last.buttons and f"<t:{int(t.now + 30 * DAY)}:D>" in last.text


def opened(png):
    import io

    from PIL import Image
    return Image.open(io.BytesIO(png))


def test_old_buttons_spend_nothing(t):
    [offer] = t.portrait()
    shown = t.press(offer, "Paint me")[-1]
    [r] = t.press(offer, "Paint me")
    assert "/portrait" in r.text and r.ephemeral and t.left() == 2
    t.press(t.press(shown, "Reroll")[-1], "Keep the new one")
    [r] = t.press(shown, "Reroll")
    assert r.ephemeral and t.left() == 1 and len(t.painter.prompts) == 2


def test_not_your_button(t):
    [offer] = t.portrait()
    t.new_character("u2", "Rin")
    [r] = t.press(offer, "Paint me", player="u2")
    assert r.ephemeral and not t.painter.prompts and not t.store.load_player("g", "u2")["agreed"]
    [r] = t.core.button("other", "u1", offer.buttons[0].custom_id)
    assert r.ephemeral and not t.painter.prompts
    [r] = t.core.button("g", "u1", "isekai:art:g")
    assert r.ephemeral


def test_share(t):
    [r] = t.portrait(share=True)
    assert r.ephemeral and "/portrait" in r.text                # no portrait yet
    t.painted()
    [r] = t.portrait(share=True)
    assert r.ephemeral and "party" in r.text
    t.core.command("g", "u1", "party_create", name="Lanterns")
    t.core.thread_created("g", "Lanterns", "t1")
    [r] = t.portrait(share=True)
    assert r.channel == "t1" and "Kaito" in r.text and r.image and not r.buttons and not r.ephemeral


def test_describe(t):
    [r] = t.portrait(describe="word " * 81)
    assert "80 words" in r.text and load_profile(t.store, "g", "Kaito")["appearance"] == "Tall, with a scar."
    t.portrait(describe="Short,  with a braid.")
    assert load_profile(t.store, "g", "Kaito")["appearance"] == "Short, with a braid."
    t.painted()
    assert "Short, with a braid." in t.painter.prompts[0]


def test_without_a_look(t):
    change_profile(t.store, "g", "Kaito", lambda p: p.update(appearance=""))
    [r] = t.portrait()
    assert "/portrait describe" in r.text and not r.buttons


def test_without_a_key(srd, tmp_path):
    from isekai_dm.bot.core import BotCore
    t = Table(srd, tmp_path, painter=False)
    assert t.core.painter is None
    [r] = t.portrait()
    assert r.text == "The artist hasn't arrived yet." and not r.buttons
    [r] = t.core.button("g", "u1", "isekai:art:g:paint:u1:")
    assert r.text == "The artist hasn't arrived yet."
    with pytest.raises(ValueError):
        BotCore(SqliteStore(), srd, Settings(image_model="gpt-unknown"))


def test_a_portrait_outlives_the_key(srd, tmp_path):
    t = Table(srd, tmp_path)
    t.painted()
    t.core.painter = None
    [r] = t.portrait()
    assert r.image and not r.buttons


def test_the_picture_cannot_be_read(t):
    t.painted()
    for f in t.gallery._files._path.rglob("*.png"):
        f.unlink()
    t.gallery._held.clear()
    [r] = t.portrait()
    assert r.image is None and "can't be fetched" in r.text


def test_a_failure_is_told_privately(t):
    t.painted()
    t.core.painter = Fails(PainterError("x"))
    r = t.press(t.portrait()[0], "Reroll")[-1]
    assert "cost you nothing" in r.text and r.ephemeral and t.left() == 2


def test_out_of_credit_tells_the_player_and_the_admins_once_a_day(t):
    t.painted()
    t.core.painter = Fails(NoCredit("x"))
    said = t.press(t.portrait()[0], "Reroll")[-2:]
    [told], [alert] = [r for r in said if not r.admin], [r for r in said if r.admin]
    assert told.ephemeral and "An admin has been told" in told.text and "cost you nothing" in told.text and t.left() == 2
    assert alert.server == "g" and "OpenAI" in alert.text and "credit" in alert.text and "Billing" in alert.text
    assert not any(r.admin for r in t.press(t.portrait()[0], "Reroll"))
    t.now += 24 * 3600
    assert any(r.admin for r in t.press(t.portrait()[0], "Reroll"))


def test_a_painting_that_works_means_the_next_empty_account_is_news(t):
    t.painted()
    works, broke = t.core.painter, Fails(NoCredit("x"))
    t.core.painter = broke
    assert any(r.admin for r in t.press(t.portrait()[0], "Reroll"))
    t.core.painter = works
    t.press(t.portrait()[0], "Reroll")
    t.core.painter = broke
    t.press(t.portrait()[0], "Keep the new")
    assert any(r.admin for r in t.press(t.portrait()[0], "Reroll"))


def test_spend_line(t):
    t.painted()
    [r] = t.core.command("g", "u9", "admin_spend", is_admin=True)
    assert "🎨 Images: $0.02 of $5.00 (1 call)" in r.text


def test_restart_gives_the_reroll_back(t):
    t.painted()
    reroll = next(b for b in t.portrait()[0].buttons)
    [working] = t.core.button("g", "u1", reroll.custom_id)
    t.core.due(["g"])
    assert t.left() == 1 and working.job                        # being painted: nothing to give back
    from isekai_dm.bot.core import BotCore
    again = BotCore(t.store, t.srd, S, clock=lambda: t.now, senpai=(), painter=t.painter, gallery=t.gallery)
    again.due(["g"])
    assert t.left() == 2


def _arrival(core):
    from test_bot_core import _arrive
    return _arrive(core)


def test_the_offer(t):
    out = _arrival(t.core)
    *before, offer, begin = out
    assert before[-1].text.startswith("Haru opens their eyes") and not any(r.archive for r in out)
    assert offer.channel == "v1" and labels(offer) == ["Paint me", "Not now"] and "OpenAI" in offer.text and "begin?" in begin.text
    edit, bye = t.press(offer, "Not now", player="u5")
    assert edit.edit and bye.channel == "v1" and not bye.archive and "/portrait" in bye.text   # it still asks how to begin
    t.core.store.save_party("g", {"name": "Lanterns", "leader": "u1", "members": ["u1", "u5"], "invites": [], "thread": None})
    shown = t.press(offer, "Paint me", player="u5")[-1]
    assert shown.channel == "v1" and shown.archive and shown.image and not shown.buttons and "/portrait" in shown.text
    assert t.of("Haru") and not shown.ephemeral


def test_no_offer_without_a_key(srd, tmp_path):
    out = _arrival(Table(srd, tmp_path, painter=False).core)
    assert "OpenAI" not in out[-1].text and out[-2].text.startswith("Haru opens their eyes")


def test_the_void_closes_for_someone_with_a_party(srd, tmp_path):
    core = Table(srd, tmp_path, painter=False).core
    core.store.save_party("g", {"name": "Lanterns", "leader": "u1", "members": ["u1", "u5"], "invites": [], "thread": None})
    out = _arrival(core)
    assert out[-1].archive and out[-1].text.startswith("Haru opens their eyes") and not out[-1].buttons


def test_what_the_void_says_about_the_look(srd, tmp_path):
    from test_bot_core import _walk_to
    for painter, says in ((True, "Kept. The artist can paint you from this."), (False, "Kept. When portraits arrive")):
        core = Table(srd, tmp_path, painter=painter).core
        _walk_to(core, "name")
        core.message("g", "u5", "v1", "Haru")
        assert core.message("g", "u5", "v1", "Tall, with a scar.")[0].text.startswith(says)


# --- Task 7: faces on the board -------------------------------------------------------------------------

def _in_a_fight(srd, folder, monkeypatch):
    """Lanterns in a fight, Kaito painted; and what the board was asked to draw."""
    from test_bot_core import _fight
    from test_bot_senpai import CAST

    from isekai_dm.present import board_image
    t = Table.__new__(Table)
    Table.__init__(t, srd, folder)
    t.store.lay_to_rest("g", "u1")
    t.store.save_pool("g", type(t.store.load_pool("g"))())
    asked = []
    real = board_image.render_board_image
    monkeypatch.setattr(board_image, "render_board_image", lambda *a, **kw: (asked.append(kw), real(*a, **kw))[1])
    t.core.senpai = CAST
    _fight(t.core)
    set_look(t.store, "g", "Kaito", "Tall.")
    t.painted()
    asked.clear()
    return t, asked


def test_faces_in_a_fight(srd, tmp_path, monkeypatch):
    from isekai_dm.combat.senpai import SENPAI
    from isekai_dm.present.house_art import FOLDER, house, senpai_key
    t, asked = _in_a_fight(srd, tmp_path / "art", monkeypatch)
    [r] = t.core.command("g", "u2", "board")
    assert r.image and asked[-1]["faces"] == {"Kaito": t.of()} and not asked[-1]["tiles"]
    from isekai_dm.present import house_art
    monkeypatch.setattr(house_art, "FOLDER", tmp_path / "house")
    assert FOLDER != house_art.FOLDER
    mine = next(s for s in t.core.senpai if s.name == t.store.load_party("g", "Lanterns")["senpai"]["name"])
    for key in ("pregen/mira", senpai_key(mine), "tile/floor"):
        (tmp_path / "house" / key).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "house" / f"{key}.png").write_bytes(t.of())
    house.cache_clear()
    t.core.command("g", "u2", "board")
    assert set(asked[-1]["faces"]) == {"Kaito", "Mira", SENPAI} and set(asked[-1]["tiles"]) == {"floor"}


def test_s3_down_in_a_fight(srd, tmp_path, monkeypatch):
    t, asked = _in_a_fight(srd, tmp_path / "art", monkeypatch)
    t.gallery._held.clear()
    monkeypatch.setattr(t.gallery._files, "get", lambda key: (_ for _ in ()).throw(ConnectionError("S3")))
    [r] = t.core.command("g", "u1", "board")
    assert r.image and asked[-1]["faces"] == {}


# --- what the review found --------------------------------------------------------------------------------------
def test_nothing_is_painted_that_cant_be_kept(a, monkeypatch):
    def broken():
        raise GalleryError("a folder no one may write to")
    monkeypatch.setattr(a.gallery, "check", broken)
    with pytest.raises(BotError):
        a.paint()
    assert a.painter.prompts == [] and a.store.spend_since("g", 0) == []


def test_waiting_paintings_stay_within_the_limit(a):
    a.store.record_spend("g", a.now, "image", 496, "x")
    a.new_character("u2", "Rin")
    a.new_character("u3", "Mira")
    jobs = [a.ask(p) for p in ("u1", "u2", "u3")]                     # all asked for before any is painted
    for job in jobs[:2]:
        paint(a.store, a.gallery, a.painter, S, job, a.now)
    with pytest.raises(BotError, match="month"):
        paint(a.store, a.gallery, a.painter, S, jobs[2], a.now)
    assert len(a.painter.prompts) == 2 and a.store.load_player("g", "u3")["painting"] is None


def test_a_bill_we_never_saw_counts_in_full(a):
    from isekai_dm.ai.client import Usage
    a.painter = Fails(PainterError("late", billed=True))
    with pytest.raises(BotError):
        a.paint()
    assert [e.cents for e in a.store.spend_since("g", 0)] == [2]

    class NoUsage:
        def paint(self, prompt, who=""):
            return Painting(FakePainter().paint("x").png, Usage(0, 0))
    a.painter = NoUsage()
    a.paint()
    assert [e.cents for e in a.store.spend_since("g", 0)] == [2, 2]


def test_a_slow_board_waits_once(srd, tmp_path, monkeypatch):
    t, asked = _in_a_fight(srd, tmp_path / "art", monkeypatch)
    calls = []
    real = t.core.gallery.load_all
    monkeypatch.setattr(t.core.gallery, "load_all", lambda s, ids: (calls.append(list(ids)), real(s, ids))[1])
    t.core.command("g", "u2", "board")
    assert len(calls) == 1 and asked[-1]["faces"]
