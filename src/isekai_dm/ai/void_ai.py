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
