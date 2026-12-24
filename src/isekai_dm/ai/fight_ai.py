"""The AI's side of a fight: the DM's start_fight tool, reading a player's plan into engine steps (Haiku, strict
JSON), and the round's narration. The AI never sets a number: the engine checks and runs everything."""
from __future__ import annotations

FIGHT_TOOL = {
    "name": "start_fight",
    "description": (
        "Start a fight on a battle board when combat breaks out. Describe the battlefield as structure: SRD monsters "
        "by name and how many, one square per enemy, the board size (8 to 12 squares each way, columns A-L, rows "
        "1-12), walls and other terrain, one starting square per character who is here, the light and who is "
        "surprised. The rules engine checks it (a bad layout comes back as an error to fix), rolls initiative and "
        "from then on runs every move, attack and enemy turn. After it starts, describe the moment the fight breaks "
        "out in a sentence or two and stop. Keep fights fair: level-1 characters face weak monsters (CR 1/4 at most). "
        "Some monsters cast spells: a Priest Acolyte or a Sprite fits any level, a Dust Mephit level 2 and up, a Dryad, "
        "an Imp or a Quasit level 4 and up, a Cultist Fanatic, a Druid or a Priest level 5. Use at most "
        "one Priest Acolyte, Dryad, Imp, Cultist Fanatic, Druid or Priest in a fight, with guards that don't cast; Sprites, "
        "Dust Mephits and Quasits may come in groups. The engine casts for them."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "enemies": {"type": "array", "items": {
                "type": "object",
                "properties": {"monster": {"type": "string", "description": "An SRD monster's name."},
                               "count": {"type": "integer"},
                               "squares": {"type": "array", "items": {"type": "string"},
                                           "description": "One square per monster, like F3."}},
                "required": ["monster", "count", "squares"], "additionalProperties": False}},
            "size": {"type": "array", "items": {"type": "integer"}, "description": "[columns, rows], 8 to 12 each."},
            "terrain": {"type": "array", "items": {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": ["wall", "rubble", "water", "darkness", "fog"]},
                               "squares": {"type": "array", "items": {"type": "string"}}},
                "required": ["kind", "squares"], "additionalProperties": False}},
            "party_start": {"type": "array", "items": {"type": "string"},
                            "description": "At least one square per character who is here."},
            "light": {"type": "string", "enum": ["bright", "dim", "dark"]},
            "surprise": {"type": "string", "enum": ["none", "party", "enemies"]},
            "reason": {"type": "string", "description": "One sentence: what starts the fight."},
        },
        "required": ["enemies", "size", "terrain", "party_start", "light", "surprise", "reason"],
        "additionalProperties": False,
    },
}

BOSS_TOOL = {
    "name": "start_boss_fight",
    "description": (
        "The raid meets its boss: start that fight on a 12 by 12 battle board, once, when they reach it. The engine "
        "knows the boss, its followers and all their numbers; you only describe the battlefield: where the boss "
        "stands, one square per follower, walls and other terrain, at least one starting square per raider (a good way "
        "off, with room to spread out) and the light. Columns A-L, rows 1-12. A bad layout comes back as an error to fix. "
        "The engine then runs every move and attack. After it starts, describe the boss's entrance in a sentence or "
        "two and stop."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "boss_square": {"type": "string", "description": "Where the boss stands, like F10."},
            "follower_squares": {"type": "array", "items": {"type": "string"},
                                 "description": "One square per follower; the quest says how many there are."},
            **{k: FIGHT_TOOL["input_schema"]["properties"][k] for k in ("terrain", "party_start", "light")},
            "reason": {"type": "string", "description": "One sentence: what starts the fight."},
        },
        "required": ["boss_square", "follower_squares", "terrain", "party_start", "light", "reason"],
        "additionalProperties": False,
    },
}

MILESTONE_TOOL = {
    "name": "milestone",
    "description": (
        "Mark a story milestone: every member of the party goes up one level (absent members too), except those at "
        "their highest: level 3 in the tutorial, level 5 for a graduate. Call it when the "
        "story has truly earned it: level 2 after the party's first real victory once the story moves on, level 3 "
        "when the tutorial arc is ready for the tournament, levels 4 and 5 at the end of a chapter. At most once a "
        "session and never during a fight. The bot sends each player a Status Update; you narrate the story beat that marks the moment."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"reason": {"type": "string", "description": "The milestone, in one sentence."}},
        "required": ["reason"],
        "additionalProperties": False,
    },
}


REST_TOOL = {
    "name": "rest",
    "description": (
        "Let the whole party rest, when the story gives them a safe place and the time. short: about an hour, to "
        "catch their breath and patch wounds. long: a night's sleep, everything restored. At most two short rests and "
        "one long rest a session, never during a fight. The engine works out and posts what each character regains; "
        "you narrate the quiet moment."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": ["short", "long"]},
                       "reason": {"type": "string", "description": "Where and why they rest, in one sentence."}},
        "required": ["kind", "reason"],
        "additionalProperties": False,
    },
}
RESTED = ("The party has rested; what each regained is posted. Narrate the quiet moment in a sentence or two, without "
          "numbers.")


SHOP_SIZES = ("village", "town", "city")
SHOP_TOOL = {
    "name": "open_shop",
    "description": (
        "Open a shop when the party goes to one, or meets a merchant. The engine stocks it and sets every price from the "
        "SRD: a village has simple gear and healing potions, a town all gear and a few scrolls, a city also diamonds "
        "and a few magic items. Choose the size the place would have. The players buy and sell with their own commands. "
        "Asking for the same shop again reopens it as it was. It closes when a fight starts."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "The shop's or merchant's name."},
                       "place": {"type": "string", "description": "Where it is, in a few words."},
                       "size": {"type": "string", "enum": list(SHOP_SIZES)}},
        "required": ["name", "place", "size"],
        "additionalProperties": False,
    },
}


TOURNAMENT_TOOL = {
    "name": "start_tournament",
    "description": (
        "Open the tutorial's tournament, once everyone still in the tutorial is level 3 and the story has brought the party to it. Only they enter; graduates and the Senpai watch from the stands. "
        "Name it and say where it is held (one short phrase each). The bot then runs the format vote, the bracket "
        "and every match; you narrate the arrival in a sentence or two and stop."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "The tournament's name, e.g. the Ember Cup."},
                       "place": {"type": "string", "description": "Where it is held."}},
        "required": ["name", "place"],
        "additionalProperties": False,
    },
}
TOURNAMENT_OPENED = ("The tournament is open; the bot posts the format vote or the bracket and runs the matches. "
                     "Describe the party's arrival in a sentence or two and stop.")


def milestone_result(levelled: list[tuple[str, int]], awakened: list[tuple[str, str]] = ()) -> str:
    who = ", ".join(f"{name} reached level {level}" for name, level in levelled)
    gifts = "".join(f" {name}'s Gift, {what}, awakens and grows stronger: show it in the story."
                    for name, what in awakened)
    return (f"{who}.{gifts} Each player has their Status Update. Narrate the story beat that marks it in a sentence or two: "
            "a moment that shows them growing. Don't list the new rules; the Status Update does.")


FIGHT_STARTED = ("The fight has started; the board and initiative are posted. Describe the moment it breaks out in a "
                 "sentence or two and stop: the players act next, and the engine plays the enemies.")


# --- reading a player's plan ---------------------------------------------------------------------
STEP_KINDS = ("move", "attack", "cast", "dash", "disengage", "dodge", "hide", "search", "help", "ability",
              "grapple", "shove", "escape", "release", "use")
MAX_STEPS = 6
ACTION_MAX_TOKENS = 700
_NULLABLE = {"type": ["string", "null"]}
ACTION_SCHEMA = {
    "type": "object",
    "properties": {"steps": {"type": "array", "items": {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": list(STEP_KINDS)}, "square": _NULLABLE, "target": _NULLABLE,
                       "weapon": _NULLABLE, "spell": _NULLABLE, "aim": _NULLABLE, "ability": _NULLABLE,
                       "option": _NULLABLE, "amount": {"type": ["integer", "null"]}, "item": _NULLABLE},
        "required": ["kind", "square", "target", "weapon", "spell", "aim", "ability", "option", "amount",
                     "item"],
        "additionalProperties": False}}},
    "required": ["steps"],
    "additionalProperties": False,
}
ACTION_RULES = """You turn one player's message in a D&D fight into the steps the rules engine will run, in order.
Only what the player said they do this turn; never add steps they didn't ask for, and never decide outcomes.
Kinds: move (square: where to), attack (target: a name from the board's list; weapon: one of the character's, or
null for the first), cast (spell: one the character has; target and/or square; aim: a direction for a cone or line,
else null; amount: a spell slot's level if they name one, else null), dash, disengage, dodge, hide, search (target: who to look for), help (target: an enemy, so an ally
attacks it with Advantage; or a dying ally at 0 HP, to stabilize them with a Medicine check; or an ally a spell has put to sleep or dazed, to wake them),
grapple (target: who to grab and hold), shove (target; option: push, or prone to knock them down), escape (break
out of a grapple, or out of vines that hold them), release (let go of someone held),
use (item: one from the character's Items, or "potion" if they don't say which; target: who a potion is given to, null if
they drink it themselves, or a wand's or scroll's target; square or aim: where a scroll's area goes; amount: a wand's charges if they name a number, else null),
ability (ability: a name from the character's abilities below, never any other; target: who it is for, if it needs
someone; option: one of its options, or null; amount: points or a slot level if they name one, else null).
A Spiritual Weapon, Call Lightning or Vampiric Touch that is already up strikes again with another cast step of that spell.
An ability marked "with an attack" or "with a spell" goes right before that step; one used "after a hit" goes right
after the attack. One attack is enough even for someone who can attack twice: the engine makes the second attack.
Write two only when the player names two targets.
Squares are a column letter and a row number, like E5. At most 6 steps. If the message isn't an action in the fight,
return no steps."""


def action_request(*, model: str, name: str, text: str, square: str, board: str, weapons: list[str],
                   spells: list[str], others: list[str], abilities: list[str] = (), items: list[str] = ()):
    from isekai_dm.ai.client import DMRequest
    content = "\n".join([
        f"## {name}", f"Square: {square}", f"Weapons: {', '.join(weapons) or 'none'}",
        f"Spells: {', '.join(spells) or 'none'}", f"Items: {', '.join(items) or 'none'}", "",
        "## The character's abilities", *(abilities or ["none"]), "", "## Everyone else on the board", *others, "",
        "## The board", board, "", "## What the player wrote", text])
    return DMRequest(model=model, max_tokens=ACTION_MAX_TOKENS, effort="low", tools=[],
                     system=[{"type": "text", "text": ACTION_RULES}],
                     messages=[{"role": "user", "content": content}], output_schema=ACTION_SCHEMA)


# --- narrating a round -----------------------------------------------------------------------------
ROUND_MAX_TOKENS = 400
ROUND_RULES = ("Narrate this round in at most 120 words. The numbers and results are final; never change who hit, "
               "who missed or how much damage was done. Plain prose for Discord, no numbers of your own, no lists. "
               "Don't say what anyone does next: the players decide.")


def round_request(*, model: str, primer: str, party: list[str], lines: list[str]):
    from isekai_dm.ai.client import DMRequest
    content = "\n".join(["## The fighters", *party, "", "## This round, as the rules engine played it", *lines])
    system = [{"type": "text", "text": primer}] if primer else []
    return DMRequest(model=model, max_tokens=ROUND_MAX_TOKENS, effort="low", tools=[],
                     system=[*system, {"type": "text", "text": ROUND_RULES}],
                     messages=[{"role": "user", "content": content}])
