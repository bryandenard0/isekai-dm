"""Paintings of places (Plan 16b): one for each look a place has had, reused by everyone who comes there, and at most 3
new ones a session. The money rules are the portraits' own."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from isekai_dm.ai.painter import NoCredit, Painter, PainterError, Refused, scene_prompt
from isekai_dm.bot import BotError
from isekai_dm.bot.admin import can_paint
from isekai_dm.bot.config import Settings
from isekai_dm.bot.gallery import Gallery, GalleryError
from isekai_dm.bot.portraits import OUT_OF_PAINT, PURSE_EMPTY, PurseEmpty, buy

SCENES = 3
NO_SCENES = f"The artist has painted {SCENES} places this session. Ask again next time."
BEING_PAINTED = "The artist is already painting this place. Look again in a minute."
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SceneJob:
    """One place to paint. `id` is the picture's, and marks the place while it's being painted."""
    id: str
    server: str
    party: str              # "" for an admin's repaint, which counts against no session
    place: str              # its key
    name: str
    prompt: str
    thread: str = ""        # where it's posted
    session: float | None = None    # when the session it counts against began
    asker: str = ""         # the player who asked with /look; "" when the DM did


def scenes_left(session: dict | None) -> int:
    return SCENES - session.get("scenes", 0) if session else 0


def scene_of(gallery: Gallery, server: str, place: dict | None) -> bytes | None:
    return gallery.load(server, place["picture"]) if place and place["picture"] else None


def _start(store, server: str, place: dict, key: str, party: str, session: dict | None, thread: str,
           asker: str) -> SceneJob:
    job = SceneJob(uuid.uuid4().hex, server, party, key, place["name"], scene_prompt(place["kind"], place["look"]),
                   thread, session["started"] if session else None, asker)
    mark = {"id": job.id, "party": party, "session": job.session}
    store.save_place(server, key, {**place, "painting": mark})
    return job


def ask_scene(store, server: str, party: str, key: str, settings: Settings, now: float, *, thread: str = "",
              asker: str = "") -> SceneJob | None:
    """Check everything and count the scene, as one step; None if the place is painted already. `paint_scene` gives it
    back if the painting fails."""
    with store.locked():
        place, session = store.load_place(server, key), store.load_session(server, party)
        if place is None or not place["look"]:
            raise BotError("There's nothing to paint here yet.")
        if place["picture"]:
            return None
        if place["painting"]:
            raise BotError(BEING_PAINTED)
        if session is None:
            raise BotError("The artist only paints places during a session.")
        if scenes_left(session) <= 0:
            raise BotError(NO_SCENES)
        if not can_paint(store, server, settings, now):
            raise BotError(OUT_OF_PAINT)
        store.update_session(server, party, lambda s: s.update(scenes=s.get("scenes", 0) + 1))
        return _start(store, server, place, key, party, session, thread, asker)


def ask_repaint(store, server: str, key: str, settings: Settings, now: float, asker: str = "") -> SceneJob:
    """An admin wants another picture of a place. The old one stays until the new one is here."""
    with store.locked():
        place = store.load_place(server, key)
        if place is None or not place["look"]:
            raise BotError("There's nothing to paint here yet.")
        if place["painting"]:
            raise BotError(BEING_PAINTED)
        if not can_paint(store, server, settings, now):
            raise BotError(OUT_OF_PAINT)
        return _start(store, server, place, key, "", None, "", asker)


def _give_back(store, server: str, party: str, started: float | None) -> None:
    def back(session: dict) -> None:
        if session["started"] == started:           # not the one after it
            session["scenes"] = max(0, session.get("scenes", 0) - 1)
    if party:
        store.update_session(server, party, back)


def _marked(place: dict | None, picture: str) -> bool:
    return bool(place and place["painting"] and place["painting"]["id"] == picture)


def paint_scene(store, gallery: Gallery, painter: Painter, settings: Settings, job: SceneJob, now: float) -> bytes | None:
    """Make the picture and hang it on its place. Takes up to a minute and holds no lock meanwhile. None when the place
    has changed or gone since: that picture shows nothing that's there."""
    done = False
    try:
        png = buy(store, gallery, painter, settings, job.server, job.prompt, f"{job.server}:{job.party}",
                  f"scene of {job.name}", now)
        gallery.save(job.server, job.id, png)
        done = True
    except BotError:                                         # already in the player's words
        raise
    except Refused:
        raise BotError("The artist can't paint this place as it's described.") from None
    except NoCredit:
        raise PurseEmpty(PURSE_EMPTY) from None
    except (PainterError, GalleryError, OSError, ValueError, ImportError) as e:
        log.warning("A scene failed: %s", e)
        raise BotError("The artist's hand slipped, and the painting is lost. Try again in a while.") from None
    finally:
        if not done:
            with store.locked():
                _give_back(store, job.server, job.party, job.session)
                place = store.load_place(job.server, job.place)
                if _marked(place, job.id):
                    store.save_place(job.server, job.place, {**place, "painting": None})
    with store.locked():
        place = store.load_place(job.server, job.place)
        fits = _marked(place, job.id)
        if fits:
            old = place["picture"]
            store.save_place(job.server, job.place, {**place, "picture": job.id, "painting": None})
    drop(gallery, job.server, [old] if fits else [job.id])
    return png if fits else None


def drop(gallery: Gallery, server: str, pictures: list[str | None]) -> None:
    """Delete pictures nothing shows any more. One that can't be deleted is left behind: it only takes up space."""
    for picture in filter(None, pictures):
        try:
            gallery.delete(server, picture)
        except GalleryError as e:
            log.warning("%s", e)


def forget_unfinished_scenes(store, server: str, running: set[str]) -> None:
    """After a restart: places no one is painting any more can be asked for again."""
    with store.locked():
        for key, place in store.places(server).items():
            if place["painting"] and place["painting"]["id"] not in running:
                _give_back(store, server, place["painting"]["party"], place["painting"]["session"])
                store.save_place(server, key, {**place, "painting": None})
