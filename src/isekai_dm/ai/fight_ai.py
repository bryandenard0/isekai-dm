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
        "out in a sentence or two and stop. Keep fights fair: level-1 characters face weak monsters (CR 1/4 at most)."),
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

FIGHT_STARTED = ("The fight has started; the board and initiative are posted. Describe the moment it breaks out in a "
                 "sentence or two and stop: the players act next, and the engine plays the enemies.")
