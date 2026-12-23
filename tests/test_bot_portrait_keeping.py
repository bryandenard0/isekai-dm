"""How long a portrait is kept: for good while it's used, and 90 days after."""
import pytest
from test_bot_portraits import Table, labels

from isekai_dm.bot.gallery import GalleryError
from isekai_dm.bot.portraits import DAY, UNUSED_DAYS, WARN_DAYS


class Keeper(Table):
    def __init__(self, *args):
        super().__init__(*args)
        self.painted()
        self.painted_at = self.now

    def day(self, n, posted=True):
        """The bot's daily look, n days after the painting. Returns what it posts to the admins."""
        self.now = self.painted_at + n * DAY
        turns, notices = self.core.due(["g"])
        out = notices + [r for turn in turns for r in self.core.run(turn)]
        warnings = [r for r in out if r.admin]
        if posted:
            for r in warnings:
                self.core.portrait_warned("g", r.warned)
        return warnings

    def admin(self, command, name="Kaito", is_admin=True):
        [r] = self.core.command("g", "boss", f"admin_portrait_{command}", is_admin=is_admin, name=name)
        return r


@pytest.fixture
def k(srd, tmp_path):
    return Keeper(srd, tmp_path)


def test_the_warning(k):
    assert (UNUSED_DAYS, WARN_DAYS) == (90, 7)
    assert k.day(82) == []
    [r] = k.day(83)
    assert "Kaito" in r.text and f"<t:{int(k.painted_at + 90 * DAY)}:D>" in r.text and labels(r) == ["Keep forever"]
    assert r.server == "g"
    assert k.day(84) == [] and k.day(89) == [] and k.of()


def test_once_a_day(k):
    assert k.day(83, posted=False) and k.day(83.5, posted=False) == [] and k.day(84, posted=False)


def test_gone_at_ninety(k):
    k.press(k.portrait()[-1], "Reroll")                    # an open choice: two pictures
    assert len(k.files()) == 2 and k.left() == 1
    k.day(83)
    assert k.day(89.9) == [] and k.of()
    k.day(91)
    assert k.record() is None and not k.files()
    k.painted()
    assert k.of() and k.left() == 1                        # a first one again: free


def test_never_without_a_warning(k):
    k.day(200, posted=False)                               # the bot was off for months, and the channel is missing
    assert k.of()
    [r] = k.day(201)
    assert f"<t:{int(k.painted_at + 208 * DAY)}:D>" in r.text
    k.day(207)
    assert k.of()
    k.day(208)
    assert k.of() is None


def test_used_after_the_warning(k):
    k.day(83)
    k.portrait()
    assert k.day(95) == [] and k.of()
    [r] = k.day(83 + 83)
    assert "Kaito" in r.text


def test_forever(k):
    [r] = k.day(83)
    button = r.buttons[0].custom_id
    [no] = k.core.button("g", "u2", button)
    assert "role" in no.text and no.ephemeral and not k.record()["forever"]
    [done] = k.core.button("g", "boss", button, is_admin=True)
    assert done.edit and "Kaito" in done.text and not done.buttons
    assert k.day(300) == [] and k.day(400) == [] and k.of()
    assert "deleted" in k.admin("delete").text and k.record() is None and not k.files()
    [gone] = k.core.button("g", "boss", button, is_admin=True)
    assert "already gone" in gone.text


def test_the_admin_commands(k):
    for command in ("keep", "delete"):
        assert "role" in k.admin(command, is_admin=False).text
        assert "no portrait" in k.admin(command, "Nobody").text
    assert k.of() and not k.record()["forever"]
    assert "Kaito" in k.admin("keep", "kaito").text and k.record()["forever"]


def test_the_fallen_too(k):
    k.store.lay_to_rest("g", "u1")
    [r] = k.day(83)
    assert "Kaito (fallen)" in r.text
    k.day(91)
    assert k.record("Kaito (fallen)") is None and not k.files()


def test_s3_down(k, monkeypatch):
    k.day(83)
    real = k.gallery.delete

    def down(*_):
        raise GalleryError("down")
    monkeypatch.setattr(k.gallery, "delete", down)
    k.day(91)
    assert k.record()                                      # the record stays until its files are gone
    assert "Try again" in k.admin("delete").text and k.record()
    monkeypatch.setattr(k.gallery, "delete", real)
    k.day(92)
    assert k.record() is None and not k.files()


def test_a_dropped_picture_is_cleared_later(k, monkeypatch):
    both = k.press(k.portrait()[-1], "Reroll")[-1]
    real = k.gallery.delete

    def down(*_):
        raise GalleryError("down")
    monkeypatch.setattr(k.gallery, "delete", down)
    k.press(both, "Keep the new one")
    assert len(k.files()) == 2
    monkeypatch.setattr(k.gallery, "delete", real)
    k.day(1)
    assert k.files() == [k.record()["kept"]] and k.record()["drop"] == []


def test_a_board_counts(srd, tmp_path):
    from test_bot_core import _fight

    from isekai_dm.bot.portraits import set_look
    t = Table(srd, tmp_path)
    t.core.store.lay_to_rest("g", "u1")
    t.store.save_pool("g", type(t.store.load_pool("g"))())
    _fight(t.core)
    set_look(t.store, "g", "Kaito", "Tall.")
    t.painted()
    t.now += 2 * DAY
    t.core.command("g", "u2", "board")
    assert t.record()["used"] == t.now


def test_used(k):
    """A session counts, for the characters in it alone."""
    k.new_character("u2", "Mira")
    k.new_character("u3", "Rin")
    for player in ("u2", "u3"):
        k.press(k.portrait(player)[-1], "Paint me", player)
    k.core.command("g", "u1", "party_create", name="Lanterns")
    k.core.thread_created("g", "Lanterns", "t1")
    k.core.command("g", "u1", "party_invite", invitee="u2")
    k.core.command("g", "u2", "party_join", name="Lanterns")
    start = k.now
    k.now += 10 * DAY
    for player in ("u1", "u2"):
        k.core.command("g", player, "here")
    k.core.command("g", "u1", "session_start")
    assert k.record()["used"] == k.record("Mira")["used"] == k.now and k.record("Rin")["used"] == start


def test_forever_pressed_during_the_daily_look(k, monkeypatch):
    """Two portraits are due; while the first is being deleted, an admin keeps the other."""
    from isekai_dm.bot.portraits import keep_forever
    k.new_character("u2", "Mira")
    k.press(k.portrait("u2")[-1], "Paint me", "u2")
    k.day(83)
    real = k.gallery.delete

    def delete(server, picture):
        if k.record("Kaito") and k.record("Mira"):
            other = "Mira" if picture == k.record("Kaito")["kept"] else "Kaito"
            keep_forever(k.store, "g", other)
        real(server, picture)
    monkeypatch.setattr(k.gallery, "delete", delete)
    k.day(91)
    assert [bool(k.record(n)) for n in ("Kaito", "Mira")].count(True) == 1
