"""The DM's use_gift tool: a player uses their Gift in the story. The code checks and spends; the DM narrates."""
from __future__ import annotations

GIFT_TOOL = {
    "name": "use_gift",
    "description": (
        "A player uses their story Gift. Call it only when that player's new message says so, before narrating what "
        "the Gift does. The engine checks it, spends the use and applies its price. If the use would break the story, "
        "or can't work here, call it with refused true and a reason: nothing is spent, and you tell the player why "
        "in the story. The Gift does exactly what its text says and no more."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "character": {"type": "string", "description": "The character's name, as in the party list."},
            "purpose": {"type": "string", "description": "What they use it for, in a few words."},
            "refused": {"type": "boolean", "description": "True if it can't work here; nothing is spent."},
            "reason": {"type": "string", "description": "Why it is refused, or an empty string."},
        },
        "required": ["character", "purpose", "refused", "reason"],
        "additionalProperties": False,
    },
}

REFUSED = "Nothing was spent. Show the player in the story why it doesn't work here, and let them try something else."


def used_result(name: str, text: str) -> str:
    return (f"{name}'s Gift works: {text} Narrate exactly that, and nothing more. Someone who matters to the story is "
            "never an ordinary person, a willing ally has to agree, and no answer gives away more than it says.")
