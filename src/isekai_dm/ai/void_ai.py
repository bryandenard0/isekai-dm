"""The goddess's two helper calls in the White Void: answering a question about the current step, and drafting the
backstory, goal and unfinished thing from the player's three answers."""
from __future__ import annotations

from importlib.resources import files

from isekai_dm.ai.client import DMRequest

QUESTION_MAX_TOKENS = 400
NO_MORE_QUESTIONS = "The goddess smiles. 'You know enough to choose. Trust yourself.'"
SILENT = "The goddess smiles but says nothing. (The DM is not connected yet.)"
LOST = "The goddess's answer drifts away into the white. Ask again?"


def goddess_rules() -> str:
    return files("isekai_dm.ai").joinpath("prompts", "goddess_rules.md").read_text(encoding="utf-8").strip()


def question_request(*, model: str, step_text: str, question: str) -> DMRequest:
    content = f"## The current step, as the player sees it\n{step_text}\n\n## The player asks\n{question}"
    return DMRequest(model=model, max_tokens=QUESTION_MAX_TOKENS, effort="low", tools=[],
                     system=[{"type": "text", "text": goddess_rules()}],
                     messages=[{"role": "user", "content": content}])


DRAFT_MAX_TOKENS = 1000
DRAFT_TRIES = 2
NO_PEN = ("The goddess can't put pen to paper right now. I kept your answers as your backstory; rewrite it any time "
          "with /character story.")
_STR = {"type": "string"}
DRAFT_SCHEMA = {
    "type": "object",
    "properties": {"backstory": _STR, "goal": _STR, "unfinished": _STR},
    "required": ["backstory", "goal", "unfinished"],
    "additionalProperties": False,
}
DRAFT_RULES = """# You are the goddess of the White Void, writing a new arrival's story

The player answered three questions about the life they just left. From their answers, write three things for the
character they are about to become in Aetheris, as JSON in the given schema:

1. **backstory**: who they were and how they died, in at most 80 words, second person ("You were…"). Keep the
   player's facts; add only small, fitting detail.
2. **goal**: one personal goal for the new life, in at most 25 words, that grows from what they miss or still want.
3. **unfinished**: one unfinished thing from the old life that could reach them here, in at most 25 words.

Rules:
- Use the player's own facts. Don't add tragedy they didn't give.
- Any names you make up are original. No real people. Romance can be implied, never explicit. No gratuitous gore.
- Plain, warm words; no rules terms."""


def draft_request(*, model: str, answers: list[str], cls: str, background: str, species: str) -> DMRequest:
    old_life, death, longing = (answers + ["", "", ""])[:3]
    content = "\n".join([
        f"## The new character\nA {species} {cls} with the {background} background.", "",
        "## Who were you in your old life?", old_life, "", "## How did you die?", death, "",
        "## What do you miss, or still want?", longing])
    return DMRequest(model=model, max_tokens=DRAFT_MAX_TOKENS, effort="low", tools=[],
                     system=[{"type": "text", "text": DRAFT_RULES}],
                     messages=[{"role": "user", "content": content}], output_schema=DRAFT_SCHEMA)


class DraftError(ValueError):
    pass


def validate_draft(obj) -> dict:
    """The three threads, each a non-empty string trimmed to the profile's limits."""
    from isekai_dm.ai.wrapup import trim_words
    from isekai_dm.bot.profiles import THREAD_LIMITS
    if not isinstance(obj, dict):
        raise DraftError("The draft isn't an object.")
    out = {}
    for key, (limit, _label) in THREAD_LIMITS.items():
        value = obj.get(key)
        if not isinstance(value, str) or not value.strip():
            raise DraftError(f"The draft is missing {key}.")
        out[key] = trim_words(value, limit)
    return out


def offline_draft(answers: list[str]) -> dict:
    """The story without the AI: the answers to the White Void's three questions (old life, death, longing), each
    kept in its own place. The old life and the death make the backstory; the longing is the goal."""
    from isekai_dm.ai.wrapup import trim_words

    def sentence(text: str) -> str:
        text = text.strip()
        return text if not text or text[-1] in ".!?" else text + "."
    old, death, longing = (list(answers) + ["", "", ""])[:3]
    backstory = " ".join(part for part in (sentence(old), f"Death: {sentence(death)}" if death.strip() else "")
                         if part)
    return {"backstory": trim_words(backstory, 80), "goal": trim_words(longing.strip(), 25), "unfinished": ""}
