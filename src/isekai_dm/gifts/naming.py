"""Offline names, flavor lines and quest hooks, deterministic from a Gift's parts (Haiku names come in Plan 6a)."""
from __future__ import annotations

import zlib

from isekai_dm.gifts.parts import EFFECTS, THEMES

FLAVOR = {
    "damage": ("{W} wakes in your strikes, eager and hungry.",
               "Every blow you land carries a little {w} with it.",
               "Your bloodline's {w} rides the edge of your weapon."),
    "riposte": ("Strike you, and the {w} strikes back.",
                "Pain turns to {w} in you, and the {w} goes looking for whoever caused it."),
    "reduce": ("The {w} in you takes the blow before you do.",
               "Wounds close over with {w} almost as fast as they open."),
    "ward": ("The {w} warns you a heartbeat before the blow.",
             "For a moment the {w} moves you, and the attack finds nothing."),
    "temp-hp": ("A skin of {w} settles over you when you call it.",
                "You wrap yourself in {w}, and it holds for a while."),
    "heal": ("The {w} in your blood knits torn flesh.",
             "Breathe deep, and the {w} gives a little life back."),
    "move": ("The {w} carries you further than your legs should.",
             "You move like {w}: there, then gone."),
    "survive": ("Even the {w} refuses to let you fall.",
                "At the edge of death, the {w} pulls you back."),
    "sense": ("The world speaks to you in {w}, whether you want it to or not.",
              "Your senses are sharp as {w}, and as hard to switch off."),
}

QUESTS = (
    "Find where your bloodline's {w} first woke, and learn what it cost them.",
    "Someone else in this world carries a {w} like yours. Find them before they find you.",
    "An old {w} shrine remembers your family's name. Learn why it was abandoned.",
    "Your Gift's {w} answers to an older power. Find it and make it answer to you.",
)


def _pick(options: tuple[str, ...], *keys: str) -> str:
    return options[zlib.crc32("|".join(keys).encode()) % len(options)]


def name_for(effect: str, theme: str, taken: set[str]) -> str | None:
    """The first unused name from the theme's and effect's words ('Ember Veins', then 'Veins of the Ember')."""
    t_words, e_words = THEMES[theme].words, EFFECTS[effect].words
    for pattern in ("{t} {e}", "{e} of the {t}"):
        for tw in t_words:
            for ew in e_words:
                name = pattern.format(t=tw, e=ew)
                if name not in taken:
                    return name
    return None


def flavor_for(effect: str, theme: str, name: str) -> str:
    word = THEMES[theme].words[0]
    line = _pick(FLAVOR[EFFECTS[effect].kind], name, effect, theme)
    return line.format(W=word, w=word.lower())


def quest_for(theme: str, name: str) -> str:
    return _pick(QUESTS, name, theme).format(w=THEMES[theme].words[0].lower())
