"""The world primer (the owner's lore, read into every DM prompt) and the DM's standing rules."""
from __future__ import annotations

from importlib.resources import files
from pathlib import Path

MAX_PRIMER_CHARS = 20_000
TODO_HEADING = "## Still to write"


class PrimerError(RuntimeError):
    pass


def load_primer(path: str | Path) -> str:
    """The primer's text, without its "Still to write" section (the owner's to-do list, not canon)."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PrimerError(f"The world primer {path} is missing. Set WORLD_PRIMER to your lore file.") from None
    text = text.split(TODO_HEADING, 1)[0].strip()
    if not text:
        raise PrimerError(f"The world primer {path} is empty.")
    if len(text) > MAX_PRIMER_CHARS:
        raise PrimerError(f"The world primer is {len(text):,} characters; keep it under {MAX_PRIMER_CHARS:,} "
                          "(move detail to the world bible in Plan 6b).")
    return text


def dm_rules() -> str:
    return files("isekai_dm.ai").joinpath("prompts", "dm_rules.md").read_text(encoding="utf-8").strip()
