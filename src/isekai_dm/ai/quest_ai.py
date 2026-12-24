"""What the models read and write for quests (Plan 17): the helper writes the board, and the DM ends a quest."""
from __future__ import annotations

from importlib.resources import files

from isekai_dm.ai.client import DMRequest
from isekai_dm.ai.wrapup import trim_words

BOARD_MAX_TOKENS = 3500
SHORT = 60                                         # letters in a title, a giver or a place
WORDS = {"hook": 50, "goal": 25, "secret": 50}
FIELDS = ("title", "giver", "place", "hook", "goal", "secret")
KIND_WORDS = {"solo": "solo (1 player)", "adventure": "adventure (2 to 4 players)"}

FINISH_TOOL = {
    "name": "finish_quest",
    "description": (
        "End this quest, once its goal is met or lost for good. The bot posts any reward; you then narrate the ending. "
        "Not during a fight."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "outcome": {"type": "string", "enum": ["success", "failure"], "description": "Whether they met the goal."},
            "what": {"type": "string", "description": "How it ended, in at most 25 words."}},
        "required": ["outcome", "what"],
        "additionalProperties": False,
    },
}
NUDGE = 0.7                                        # of the quest's token budget: time to head for the ending

_STR = {"type": "string"}
BOARD_SCHEMA = {
    "type": "object",
    "properties": {"quests": {"type": "array", "items": {
        "type": "object", "properties": {k: _STR for k in FIELDS}, "required": list(FIELDS),
        "additionalProperties": False}}},
    "required": ["quests"], "additionalProperties": False,
}


class QuestTextError(ValueError):
    pass


def quest_rules() -> str:
    return files("isekai_dm.ai").joinpath("prompts", "quest_rules.md").read_text(encoding="utf-8").strip()


def board_request(*, model: str, primer: str, bible: str, wanted: list[tuple[str, str]], titles: list[str]) -> DMRequest:
    """Ask for one quest for each (kind, difficulty) in `wanted`, in that order."""
    parts = ["## Write these quests, in this order",
             *(f"{n}. {KIND_WORDS[kind]}, {difficulty}" for n, (kind, difficulty) in enumerate(wanted, 1))]
    if titles:
        parts += ["", "## Already used: write nothing like these", *(f"- {t}" for t in titles)]
    system = "\n\n".join(p for p in (quest_rules(), f"# World primer\n\n{primer}", bible) if p)
    return DMRequest(model=model, max_tokens=BOARD_MAX_TOKENS, effort="low", tools=[],
                     system=[{"type": "text", "text": system}],
                     messages=[{"role": "user", "content": "\n".join(parts)}], output_schema=BOARD_SCHEMA)


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SHORT else text[:SHORT].rsplit(" ", 1)[0]


def clean_quest(raw: dict) -> dict:
    """The six texts of a quest at their right lengths. Raises QuestTextError when one is missing or blank."""
    out = {}
    for key in FIELDS:
        text = raw.get(key) if isinstance(raw, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise QuestTextError(f"A quest needs a {key}.")
        out[key] = trim_words(text, WORDS[key]) if key in WORDS else _short(text)
    return out


def read_board(raw, wanted: list[tuple[str, str]], titles: list[str]) -> list[dict]:
    """The writer's quests, each with the kind and difficulty asked for in its place. A bad one is left out."""
    found = raw.get("quests") if isinstance(raw, dict) else None
    if not isinstance(found, list):
        raise QuestTextError("The reply holds no quests.")
    used, out = {t.casefold() for t in titles}, []
    for (kind, difficulty), item in zip(wanted, found, strict=False):
        try:
            quest = clean_quest(item)
        except QuestTextError:
            continue
        if quest["title"].casefold() not in used:
            used.add(quest["title"].casefold())
            out.append({**quest, "kind": kind, "difficulty": difficulty})
    return out


def quest_text(quest: dict, *, players: int, budget: int, fights: int, posts: int, used: float) -> str:
    """The quest, for the DM alone. `budget` is the most XP one fight's enemies may hold, `fights` how many are left,
    `posts` the players' messages so far, and `used` the part of the token budget that's gone."""
    alone = players <= 1
    if fights:
        cap = f"{fights} more fight{'s' if fights > 1 else ''} at most, each worth up to {budget} XP"
        cap += ", with one enemy" if alone else ""
    else:
        cap = "No more fights"
    pace = ("The table is out of time: resolve the goal now and call finish_quest." if used >= 1 else
            "It has run long: head for the ending, and call finish_quest within a few replies." if used >= NUDGE else
            f"The players have posted {posts} message{'' if posts == 1 else 's'}; a good quest takes 25 to 45.")
    return "\n".join([
        f"{quest['title']}, a {quest['difficulty']} quest from {quest['giver']}, at {quest['place']}. {quest['hook']}",
        f"Goal: {quest['goal']}",
        f"Secret, for play to uncover: {quest['secret']}",
        ("One sitting of an hour or more, in four or five scenes. It is about who "
         f"{'this character is' if alone else 'these characters are'}: turn at least one scene on a character's own goal, "
         "old life or unfinished business, and ask for one hard choice. Leave the campaign's main plot unsettled."),
        f"{cap}.",
        pace,
        "Call finish_quest once the goal is met or lost, then narrate the ending. Never promise a reward, a level or a sequel.",
    ])
