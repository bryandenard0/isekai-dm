"""/hound: how a Pugilist's dog is doing, its name, and bringing it back. The rules are in rules/hound.py."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.parties import playing_with
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import ABILITY_NAMES, ABILITY_OPTIONS, same_name
from isekai_dm.combat.reactions import REACTIONS
from isekai_dm.rules.character import Character
from isekai_dm.rules.hound import DEFAULT_NAME, REVIVE_COST, hound_ac, hound_max_hp, revive
from isekai_dm.srd import Srd, SrdLookupError

DEFAULT_NAMES = (DEFAULT_NAME, "Rusty", "Pepper", "Bruno", "Maple")
LONGEST = 20
NAME_RULE = f"A hound's name is 1 to {LONGEST} letters, with spaces, hyphens or apostrophes between them."
RESERVED = ("me", "myself", "self", "hound", "bite", "gift")      # words a plan already uses for something else
IN_A_FIGHT = "Not during a fight: rename your hound once it's over."
ORDERS = ("**In a fight** it follows you and Dodges until you give it an order:\n"
          "• /ability name:Hound uses your Bonus Action. Options: bite, grapple, push, dash, disengage, help.\n"
          "• /ability name:Hound's Bite takes the place of one of your attacks.\n"
          "• One-Two Punch, with the option one-bite or two-bites, lets it bite instead of your punches.")


def _taken(srd: Srd, store, server: str, player: str) -> set[str]:
    """The names a hound of this player can't have, in small letters: the party, their hounds, and every monster."""
    party = playing_with(store, server, player)
    out = {m["name"] for m in srd.monsters()}
    for member in party["members"] if party else [player]:
        ch = store.character_of(server, member)
        if ch is not None:
            out.add(ch.name)
            if ch.hound and member != player:
                out.add(ch.hound["name"])
    return {n.casefold() for n in out}


def _means_something(srd: Srd, name: str) -> bool:
    """Whether a plan already uses this word: a weapon or other gear, a spell, an ability, one of their options, or a
    reaction."""
    words = {*RESERVED, *ABILITY_NAMES.values(), *ABILITY_OPTIONS, *(r.name for r in REACTIONS),
             *(r["name"] for r in srd.equipment_records()), *(r["name"] for r in srd.spells()), "Unarmed Strike"}
    return any(same_name(name, w) for w in words)


def free_name(srd: Srd, store, server: str, player: str) -> str:
    """What a new hound is called until its owner names it."""
    taken = _taken(srd, store, server, player)
    names = (*DEFAULT_NAMES, *(f"Little {n}" for n in DEFAULT_NAMES))
    return next((n for n in names if n.casefold() not in taken), DEFAULT_NAME)


def checked_name(srd: Srd, store, server: str, player: str, text: str) -> str:
    """The name as it will be kept. Raises BotError."""
    name = " ".join(text.replace("’", "'").split())
    if not (1 <= len(name) <= LONGEST and name[0].isalpha() and name[-1].isalpha()
            and all(c.isalpha() or c in " -'" for c in name)):
        raise BotError(NAME_RULE)
    if _means_something(srd, name):
        raise BotError(f"{name} already means something in a fight, so your hound wouldn't know who you meant. Pick another.")
    try:
        srd.monster(name)
        known = True                                   # a companion's own record, or a monster's
    except SrdLookupError:
        known = False
    if known or name.casefold() in _taken(srd, store, server, player):
        raise BotError(f"{name} is already the name of someone in your party, or of a monster. Pick another.")
    return name


def hound_state(ch: Character) -> str:
    """ "Biscuit 14/20 HP", or that it has fallen."""
    dog = ch.hound
    return f"{dog['name']} has fallen" if dog["fallen"] else f"{dog['name']} {dog['hp']}/{hound_max_hp(ch)} HP"


def hound_note(ch: Character) -> str:
    """The DM's line about it."""
    return f"Hound: {hound_state(ch)}. A loyal dog who goes everywhere with {ch.name}." if ch.hound else ""


def hound_text(ch: Character) -> str:
    dog = ch.hound
    if dog is None:
        raise BotError(f"{ch.name} has no hound. A Pugilist gets one with the Dog and Hound subclass, at level 3.")
    if dog["fallen"]:
        if dog.get("gone"):
            return f"🐕 {dog['name']} has fallen, and it's too late to bring them back. After a Long Rest, a new dog finds you."
        return (f"🐕 {dog['name']} has fallen. /hound action:revive brings them back for {REVIVE_COST} Moxie Points, "
                "until the party's next rest. After a Long Rest, a new dog finds you anyway.")
    return (f"🐕 **{dog['name']}**, your hound\nHP {dog['hp']}/{hound_max_hp(ch)} · AC {hound_ac(ch)} · "
            f"Hit Dice {ch.level - dog['dice_spent']}/{ch.level} · Speed 40 ft\n\n{ORDERS}\n\n"
            "Another name: /hound name:<name>")


def bring_back(srd: Srd, ch: Character) -> tuple[Character, str]:
    """(the character afterwards, what the party sees). Raises BotError."""
    try:
        new = revive(srd, ch)
    except ActionError as e:
        raise BotError(str(e)) from e
    name = new.hound["name"]
    return new, (f"🐕 {ch.name} spends a minute at {name}'s side and won't let go. {name} breathes, stirs and gets up, "
                 f"with all {new.hound['hp']} HP. (−{REVIVE_COST} Moxie)")


def fallen_line(ch: Character) -> str | None:
    """After a fight: how to bring back the hound that fell in it."""
    if ch.dead or not ch.hound or not ch.hound["fallen"] or ch.hound.get("gone"):
        return None
    return (f"🐕 {ch.hound['name']} has fallen. {ch.name} can bring them back with /hound action:revive "
            f"({REVIVE_COST} Moxie Points), until the party's next rest.")
