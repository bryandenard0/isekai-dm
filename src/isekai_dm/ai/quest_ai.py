"""What the models read and write for quests (Plan 17): the helper writes the board, and the DM ends a quest."""
from __future__ import annotations

from importlib.resources import files

from isekai_dm.ai.client import DMRequest
from isekai_dm.ai.wrapup import trim_words

BOARD_MAX_TOKENS = 4000
SHORT = 60                                         # letters in a title, a giver or a place
WORDS = {"hook": 50, "goal": 25, "secret": 50}
FIELDS = ("title", "giver", "place", "hook", "goal", "secret")
KIND_WORDS = {"solo": "solo (1 player)", "adventure": "adventure (2 to 4 players)", "raid": "raid (5 to 8 players)"}
BOSS_WORDS = {"giant": "a giant", "beast": "a beast", "undead": "one of the undead", "deep": "a creature from the deep",
              "outlaw": "an outlaw"}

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
        "type": "object", "properties": {k: _STR for k in (*FIELDS, "boss_name")}, "required": [*FIELDS, "boss_name"],
        "additionalProperties": False}}},
    "required": ["quests"], "additionalProperties": False,
}


class QuestTextError(ValueError):
    pass


def quest_rules() -> str:
    return files("isekai_dm.ai").joinpath("prompts", "quest_rules.md").read_text(encoding="utf-8").strip()


def board_request(*, model: str, primer: str, bible: str, wanted: list[tuple[str, str]], titles: list[str],
                  boss: str = "") -> DMRequest:
    """Ask for one quest for each (kind, difficulty) in `wanted`, in that order. `boss`: the kind of a raid's."""
    parts = ["## Write these quests, in this order",
             *(f"{n}. {KIND_WORDS[kind]}, {difficulty}{f', boss: {BOSS_WORDS[boss]}' if kind == 'raid' else ''}"
               for n, (kind, difficulty) in enumerate(wanted, 1))]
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


def clean_boss(raw: dict, boss: str) -> dict:
    """What a raid has besides: its boss's kind and name. Raises QuestTextError."""
    name = raw.get("boss_name")
    if boss not in BOSS_WORDS:
        raise QuestTextError(f"A raid's boss is one of: {', '.join(BOSS_WORDS)}.")
    if not isinstance(name, str) or not name.strip():
        raise QuestTextError("A raid needs its boss's name.")
    return {"boss": boss, "boss_name": _short(name)}


def read_board(raw, wanted: list[tuple[str, str]], titles: list[str], boss: str = "") -> list[dict]:
    """The writer's quests, each with the kind and difficulty asked for in its place. A bad one is left out."""
    found = raw.get("quests") if isinstance(raw, dict) else None
    if not isinstance(found, list):
        raise QuestTextError("The reply holds no quests.")
    used, out = {t.casefold() for t in titles}, []
    for (kind, difficulty), item in zip(wanted, found, strict=False):
        try:
            quest = clean_quest(item)
            if kind == "raid":
                quest |= clean_boss(item, boss)
        except QuestTextError:
            continue
        if quest["title"].casefold() not in used:
            used.add(quest["title"].casefold())
            out.append({**quest, "kind": kind, "difficulty": difficulty})
    return out


BOSS_FROM, BOSS_ONLY = 0.6, 0.85                    # of a raid's budget: head for the boss, and then only that


def raid_text(quest: dict, *, players: int, budget: int, fights: int, used: float, monster: str, band: str,
              followers: int) -> str:
    """A raid, for the DM alone. `monster` is what the boss is underneath, and `followers` how many of `band` stand
    with it."""
    boss, beaten = quest["boss_name"], quest.get("boss_fight") == "won"
    guards = (f"Before the boss: {fights} more fight{'s' if fights > 1 else ''} with guards at most, each worth up to "
              f"{budget} XP and with no more than {players} enemies. Use two groups of different monsters when the XP "
              "allows it." if fights else "No more fights with guards.")
    if beaten:
        pace = f"{boss} is beaten. Call finish_quest with success, then narrate the ending."
    elif used >= 1:
        pace = f"The table is out of time: tell in a few sentences how the raid breaks off, with {boss} still at large."
    elif used >= BOSS_ONLY:
        pace = f"Time is short: they reach {boss} in this reply. Call start_boss_fight."
    elif used >= BOSS_FROM:
        pace = f"Bring them to {boss} now: call start_boss_fight within a few replies."
    else:
        pace = f"When they reach {boss}, call start_boss_fight."
    fight = [] if beaten else [
        guards,
        (f"The boss fight: underneath, {boss} is a monster of this kind: {monster}. Between others' turns it may act "
         f"as well. With it: {followers} × {band}, so give {followers} "
         f"follower square{'' if followers == 1 else 's'}. Success needs {boss} beaten in that fight. The bot "
         "gives them a Short Rest just before it if they're hurt, so leave a quiet moment at the door."),
        "Whoever falls is out cold, not dying. Only if the whole raid falls is anyone's life at stake."]
    return "\n".join([
        f"{quest['title']}, a raid from {quest['giver']}, at {quest['place']}. {quest['hook']}",
        f"Goal: {quest['goal']}",
        f"Secret, for play to uncover: {quest['secret']}",
        (f"{players} raiders, perhaps strangers, in one sitting of about two hours: the way in, the guards, the boss. "
         "Keep scenes moving, and let different raiders shine; don't wait for everyone to speak. Leave the campaigns' "
         "main plots unsettled."),
        *fight, pace, "Never promise a reward, a level or a sequel."])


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
