"""Players' portraits (Plan 16): who may be painted, their rerolls, and which picture is kept.

A character's portrait is in its profile, so it goes with the character into rest and into backups:
{"player", "kept", "new", "used", "forever", "warned", "drop"}. `kept` is the picture in use and `new` a reroll the player
hasn't chosen about; `drop` holds pictures that are still to be deleted. The rerolls belong to the player."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from isekai_dm.ai.painter import NoCredit, Painter, PainterError, Refused, portrait_prompt
from isekai_dm.ai.pricing import image_cents, most_cents
from isekai_dm.bot import BotError
from isekai_dm.bot.admin import can_paint, record_spend
from isekai_dm.bot.config import Settings
from isekai_dm.bot.gallery import Gallery, GalleryError
from isekai_dm.bot.profiles import GENDERS, PREGEN_LOOKS, change_profile, load_profile
from isekai_dm.present.house_art import house

DAY = 86_400
REROLL_DAYS = 30
UNUSED_DAYS, WARN_DAYS = 90, 7
LOOK_WORDS, LOOK_LETTERS = 80, 600
NO_LOOK = "Tell the artist how you look first: /portrait describe, in under 80 words."
OFFER = ("🎨 Shall the artist paint you? Your description and your character's gender go to OpenAI, "
         "which makes the picture. If you're under 18, ask a parent first.")
READY = "🎨 The artist is ready to paint {name}, from the look you described."
NO_GENDER = "\nThe artist doesn't know if you're male, female or non-binary. Say so first with /portrait gender."
OUT_OF_PAINT = "The artist is out of paint for this month."
PURSE_EMPTY = "The artist can't buy paint right now. An admin has been told."
AT_WORK = "🎨 The artist is at work. It takes up to a minute."
NO_ARTIST = "The artist hasn't arrived yet."
OLD_BUTTON = "That's an old button. See where you stand with /portrait."
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    """One painting to make. `id` is the picture's, and marks the profile it belongs to while it's being painted."""
    id: str
    server: str
    player: str
    name: str
    prompt: str
    first: bool
    thread: str = ""        # a White Void's thread, when the painting ends that story


# --- rerolls ---------------------------------------------------------------------------------------
def next_reroll(record: dict) -> float:
    """When the player gets their next one, once the first two are gone."""
    return (record["rerolled"] or 0) + REROLL_DAYS * DAY


def rerolls_left(record: dict, now: float) -> int:
    return record["rerolls"] or int(now >= next_reroll(record))


# --- painting --------------------------------------------------------------------------------------
def set_look(store, server: str, name: str, text: str) -> None:
    text = " ".join(text.split())
    if not text:
        raise BotError(NO_LOOK)
    if len(text.split()) > LOOK_WORDS or len(text) > LOOK_LETTERS:
        raise BotError(f"Keep it under {LOOK_WORDS} words.")
    change_profile(store, server, name, lambda p: p.update(appearance=text))


def set_gender(store, server: str, name: str, gender: str) -> None:
    if gender not in GENDERS:
        raise BotError(f"Choose one of: {', '.join(GENDERS)}.")
    change_profile(store, server, name, lambda p: p.update(gender=gender))


def ask(store, server: str, player: str, settings: Settings, now: float) -> Job:
    """Check everything and take the reroll, as one step. `paint` gives it back if the painting fails."""
    with store.locked():
        ch = store.character_of(server, player)
        if ch is None:
            raise BotError("You need a character first: /reincarnate, or /character pregen.")
        profile, record = load_profile(store, server, ch.name), store.load_player(server, player)
        portrait, look = profile["portrait"], profile["appearance"].strip()
        if record["painting"]:
            raise BotError("The artist is already painting for you. Give them a minute.")
        if not look:
            raise BotError(NO_LOOK)
        if portrait and portrait["new"]:
            raise BotError("Choose between your two portraits first: /portrait shows them.")
        if portrait and not rerolls_left(record, now):
            raise BotError(f"You have no rerolls left. The next one comes <t:{int(next_reroll(record))}:D>.")
        if not can_paint(store, server, settings, now):
            raise BotError(OUT_OF_PAINT)
        species, cls = (x.replace("-", " ").title() for x in (ch.species_index, ch.class_index))
        job = Job(uuid.uuid4().hex, server, player, ch.name, portrait_prompt(look, species, cls, profile["gender"]),
                  not portrait)
        before = {k: record[k] for k in ("rerolls", "rerolled")}

        def take(r: dict) -> None:
            r["painting"] = {"id": job.id, "before": before}
            if portrait:
                r.update(rerolls=max(0, r["rerolls"] - 1), rerolled=now)
        store.update_player(server, player, take)
        change_profile(store, server, ch.name, lambda p: p.update(painting=job.id))
        return job


def _finish(store, server: str, player: str, job_id: str, give_back: bool, painted=None) -> None:
    """The painting is over: the player can ask again, and `painted` changes the profile it was for, wherever that
    character is now."""
    with store.locked():
        def end(r: dict) -> None:
            if (r["painting"] or {}).get("id") == job_id:
                r.update(r["painting"]["before"] if give_back else {}, painting=None)
        store.update_player(server, player, end)
        for name, profile in store.profiles(server):
            if profile.get("painting") == job_id:
                change_profile(store, server, name, lambda p: (p.update(painting=None), painted and painted(p)))


class PurseEmpty(BotError):
    """The painting account is out of credit: the admins should hear of it."""


def buy(store, gallery: Gallery, painter: Painter, settings: Settings, server: str, prompt: str, who: str, note: str,
        now: float) -> bytes:
    """One painting, as pixel art: the storage and the month's limit are checked just before, the price recorded just
    after, whatever came of it. Raises BotError when the month is spent, or what went wrong."""
    gallery.check()
    if not can_paint(store, server, settings, now):              # others were painted while this one waited
        raise BotError(OUT_OF_PAINT)
    cents = most = most_cents(settings.image_model, settings.image_quality)
    try:
        painting = painter.paint(prompt, who=who)
        cents = image_cents(settings.image_model, painting.usage) or most    # no count in the answer: the most
    except PainterError as e:
        cents = most if e.billed else 0
        raise
    finally:
        if cents:
            record_spend(store, server, "image", cents, note, now)
    from isekai_dm.present.pixels import pixelate
    return pixelate(painting.png)


def paint(store, gallery: Gallery, painter: Painter, settings: Settings, job: Job, now: float) -> bytes:
    """Make the picture and keep it: at once if it's the first, else beside the old one until the player chooses. This
    takes up to a minute and holds no lock. Whatever goes wrong, the reroll comes back; what it cost is recorded."""
    done = False
    try:
        png = buy(store, gallery, painter, settings, job.server, job.prompt, f"{job.server}:{job.player}",
                  f"portrait of {job.name}", now)
        gallery.save(job.server, job.id, png)

        def keep(p: dict) -> None:
            fresh = {"player": job.player, "kept": job.id, "new": None, "forever": False, "drop": []}
            p["portrait"] = {**(p["portrait"] or fresh), "used": now, "warned": None}
            if p["portrait"]["kept"] != job.id:
                p["portrait"]["new"] = job.id
        _finish(store, job.server, job.player, job.id, False, keep)
        done = True
        return png
    except BotError:                                                  # already in the player's words
        raise
    except Refused:
        raise BotError("The artist can't paint that description. Change it with /portrait describe, then try again. "
                       "It cost you nothing.") from None
    except NoCredit:
        raise PurseEmpty(f"{PURSE_EMPTY} It cost you nothing.") from None
    except (PainterError, GalleryError, OSError, ValueError, ImportError) as e:
        log.warning("A portrait failed: %s", e)
        raise BotError("The artist's hand slipped, and the painting is lost. Try again in a while. It cost you "
                       "nothing.") from None
    finally:
        if not done:
            _finish(store, job.server, job.player, job.id, True)


def forget_unfinished(store, server: str, running: set[str]) -> None:
    """After a restart: paintings that no one is making any more give their rerolls back."""
    for player in store.players(server):
        painting = store.load_player(server, player)["painting"]
        if painting and painting["id"] not in running:
            _finish(store, server, player, painting["id"], True)


# --- choosing and showing ----------------------------------------------------------------------------
def choose(store, gallery: Gallery, server: str, player: str, picture_id: str, new: bool) -> str:
    """Keep the new picture, or the old one. Returns the profile's key. It may be a character who fell since."""
    with store.locked():
        name = holder(store, server, picture_id)
        portrait = load_profile(store, server, name)["portrait"] if name else None
        if not portrait or portrait["new"] != picture_id or portrait["player"] != player:
            raise BotError("That choice has passed. See your portrait with /portrait.")
        kept, lost = (picture_id, portrait["kept"]) if new else (portrait["kept"], picture_id)
        change_profile(store, server, name, lambda p: p["portrait"].update(
            kept=kept, new=None, drop=[*p["portrait"]["drop"], lost]))
    clear_dropped(store, gallery, server, name)
    return name


def holder(store, server: str, picture_id: str) -> str | None:
    """The key of the profile a picture belongs to, wherever that character is now."""
    return next((name for name, p in store.profiles(server)
                 if p.get("portrait") and picture_id in (p["portrait"]["kept"], p["portrait"]["new"])), None)


def clear_dropped(store, gallery: Gallery, server: str, name: str) -> None:
    """Delete the pictures nobody chose. One that can't be deleted now is tried again tomorrow."""
    portrait = load_profile(store, server, name)["portrait"]
    for picture_id in portrait["drop"] if portrait else ():
        try:
            gallery.delete(server, picture_id)
        except GalleryError as e:
            log.warning("%s", e)
            return
        change_profile(store, server, name, lambda p, x=picture_id: p["portrait"]["drop"].remove(x))


def ready_face(name: str, profile: dict) -> bytes | None:
    """A ready-made character's picture, unless their player gave them another look. Characters from before the looks
    were written have none."""
    key = name.casefold()
    known = key in PREGEN_LOOKS and profile["appearance"].strip() in ("", PREGEN_LOOKS[key])
    return house(f"pregen/{key}") if known else None


def portrait_of(store, gallery: Gallery, server: str, name: str) -> bytes | None:
    return portraits_of(store, gallery, server, [name]).get(name)


def portraits_of(store, gallery: Gallery, server: str, names: list[str]) -> dict[str, bytes]:
    """The pictures of those who have one, fetched together."""
    profiles = {n: load_profile(store, server, n) for n in names}
    kept = {n: p["portrait"]["kept"] for n, p in profiles.items() if p["portrait"]}
    loaded = gallery.load_all(server, list(kept.values())) if kept else {}
    faces = {n: loaded.get(kept[n]) if n in kept else ready_face(n, p) for n, p in profiles.items()}
    return {n: png for n, png in faces.items() if png}


# --- how long they're kept -----------------------------------------------------------------------------
def _goes_at(portrait: dict, now: float) -> float:
    """When an unused portrait may go: after 90 days, and never less than 7 after the admins were told."""
    told = now if portrait["warned"] is None else portrait["warned"]
    return max(portrait["used"] + UNUSED_DAYS * DAY, told + WARN_DAYS * DAY)


def _unused(profile: dict, now: float) -> bool:
    p = profile.get("portrait")
    return bool(p and not p["forever"] and not profile.get("painting")
                and now - p["used"] >= (UNUSED_DAYS - WARN_DAYS) * DAY)


def needs_tending(store, server: str, now: float) -> bool:
    return any(p.get("portrait") and (p["portrait"]["drop"] or _unused(p, now)) for _, p in store.profiles(server))


def tend(store, gallery: Gallery, server: str, now: float) -> list[tuple[str, str, float]]:
    """The daily look: finish deletions, and let go of what's been unused for 90 days. Returns whom to warn about, as
    (name, picture, when it goes); `warned` says a warning was posted, and only then do the 7 days start."""
    warn = []
    for key, profile in store.profiles(server):
        portrait = profile.get("portrait")
        if portrait and portrait["drop"]:
            clear_dropped(store, gallery, server, key)
        if not _unused(profile, now):
            continue
        name, goes = store.display_name(server, key), _goes_at(portrait, now)
        if portrait["warned"] is None:
            warn.append((name, portrait["kept"], goes))
        elif now >= goes:
            fresh = load_profile(store, server, key)                 # deleting takes a while: it may be used by now
            if not _unused(fresh, now) or now < _goes_at(fresh["portrait"], now):
                continue
            try:
                forget(store, gallery, server, key)
                log.info("A portrait unused for %d days was deleted.", UNUSED_DAYS)
            except GalleryError as e:
                log.warning("%s It's tried again tomorrow.", e)
    return warn


def warned(store, server: str, picture_id: str, now: float) -> None:
    name = holder(store, server, picture_id)
    if name:
        change_profile(store, server, name, lambda p: p["portrait"].update(warned=now))


def forget(store, gallery: Gallery, server: str, name: str) -> None:
    """Delete a character's portrait: the files first, then the record, so nothing is lost sight of."""
    portrait = load_profile(store, server, name)["portrait"]
    for picture_id in [*portrait["drop"], portrait["new"], portrait["kept"]]:
        if picture_id:
            gallery.delete(server, picture_id)
    change_profile(store, server, name, lambda p: p.update(portrait=None))


def keep_forever(store, server: str, name: str) -> None:
    change_profile(store, server, name, lambda p: p["portrait"].update(forever=True))


def touch(store, server: str, name: str, now: float) -> None:
    """The portrait was used. Written at most once a day."""
    portrait = load_profile(store, server, name)["portrait"]
    if portrait and (now - portrait["used"] >= DAY or portrait["warned"]):
        change_profile(store, server, name, lambda p: p["portrait"].update(used=now, warned=None))
