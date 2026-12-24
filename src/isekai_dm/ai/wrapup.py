"""The session wrap-up: Haiku reads a session's party log and returns a summary, each player character's updated
journal, and the world facts the session established. The reply is validated, trimmed and filtered here before the
bot saves any of it."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib.resources import files

from isekai_dm.ai.client import DMRequest

FACT_KINDS = ("place", "person", "faction", "event", "item")
SUMMARY_WORDS, JOURNAL_WORDS, FACT_WORDS = 120, 250, 60
NAME_MAX = 60
MAX_FACTS = 8
WRAPUP_MAX_TOKENS = 3000

_STR = {"type": "string"}
WRAPUP_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": _STR,
        "journals": {"type": "array", "items": {
            "type": "object", "properties": {"character": _STR, "journal": _STR},
            "required": ["character", "journal"], "additionalProperties": False}},
        "facts": {"type": "array", "items": {
            "type": "object", "properties": {"kind": {"type": "string", "enum": list(FACT_KINDS)}, "name": _STR,
                                             "text": _STR},
            "required": ["kind", "name", "text"], "additionalProperties": False}},
        "spotlight": {"type": "array", "items": _STR},
    },
    "required": ["summary", "journals", "facts", "spotlight"],
    "additionalProperties": False,
}


LEAD_KINDS = ("lead", "contact", "rumour", "rival")
LEAD_WORDS = 25
QUEST_SCHEMA = {**WRAPUP_SCHEMA, "properties": {**WRAPUP_SCHEMA["properties"], "leads": {"type": "array", "items": {
    "type": "object", "properties": {"character": _STR, "kind": {"type": "string", "enum": list(LEAD_KINDS)}, "text": _STR},
    "required": ["character", "kind", "text"], "additionalProperties": False}}},
    "required": [*WRAPUP_SCHEMA["required"], "leads"]}


class WrapupError(ValueError):
    pass


@dataclass
class Wrapup:
    summary: str
    journals: dict[str, str] = field(default_factory=dict)        # character name -> journal
    facts: list[tuple[str, str, str]] = field(default_factory=list)   # (kind, name, text)
    spotlight: list[str] = field(default_factory=list)       # characters who had a story moment of their own
    leads: dict[str, tuple[str, str]] = field(default_factory=dict)   # a quest's: character name -> (kind, text)


def wrapup_rules() -> str:
    return files("isekai_dm.ai").joinpath("prompts", "wrapup_rules.md").read_text(encoding="utf-8").strip()


def wrapup_request(*, model: str, log: list[str], players: list[str], journals: dict[str, str],
                   existing: list[str], quest: str | None = None) -> DMRequest:
    """`quest`: the title of the quest this session was, which also asks for its leads."""
    parts = [f"## This session was a quest: {quest}", "Write `leads` too.", ""] if quest else []
    parts += ["## Players", *players, "", "## Their journals so far"]
    parts += [f"{p}: {journals.get(p) or '(no journal yet)'}" for p in players]
    parts += ["", "## Already in the world bible", *(existing or ["(nothing yet)"]), "", "## The session's log", *log]
    return DMRequest(model=model, max_tokens=WRAPUP_MAX_TOKENS, effort="low", tools=[],
                     system=[{"type": "text", "text": wrapup_rules()}],
                     messages=[{"role": "user", "content": "\n".join(parts)}], output_schema=QUEST_SCHEMA if quest else WRAPUP_SCHEMA)


_SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]*_]*(?=\s|$)")


def trim_words(text: str, limit: int) -> str:
    """At most `limit` words, cut back to the last full sentence when it had to be cut."""
    words = text.split()
    if len(words) <= limit:
        return " ".join(words)
    cut = " ".join(words[:limit])
    ends = list(_SENTENCE_END.finditer(cut))
    return cut[:ends[-1].end()] if ends else f"{cut}…"


def _need(obj, key: str, kind: type):
    if not isinstance(obj, dict) or key not in obj or not isinstance(obj[key], kind):
        raise WrapupError(f"The wrap-up is missing {key} (or it has the wrong type).")
    return obj[key]


def validate(raw, players: list[str]) -> Wrapup:
    summary = trim_words(_need(raw, "summary", str), SUMMARY_WORDS)
    by_key = {p.casefold(): p for p in players}
    journals: dict[str, str] = {}
    for j in _need(raw, "journals", list):
        name = by_key.get(_need(j, "character", str).strip().casefold())
        text = trim_words(_need(j, "journal", str), JOURNAL_WORDS)
        if name and text:
            journals[name] = text
    facts: list[tuple[str, str, str]] = []
    for f in _need(raw, "facts", list):
        kind = _need(f, "kind", str).strip().lower()
        name = " ".join(_need(f, "name", str).split())
        text = trim_words(_need(f, "text", str), FACT_WORDS)
        if kind in FACT_KINDS and name and len(name) <= NAME_MAX and text and len(facts) < MAX_FACTS:
            facts.append((kind, name, text))
    spotlight: list[str] = []
    for n in _need(raw, "spotlight", list):
        name = by_key.get(n.strip().casefold()) if isinstance(n, str) else None
        if name and name not in spotlight:
            spotlight.append(name)
    return Wrapup(summary, journals, facts, spotlight, _leads(raw.get("leads"), by_key))


def _leads(raw, by_key: dict[str, str]) -> dict[str, tuple[str, str]]:
    """One lead for each character, the first good one. A bad one is left out."""
    out: dict[str, tuple[str, str]] = {}
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("character", "kind", "text")):
            continue
        name, kind = by_key.get(item["character"].strip().casefold()), item["kind"].strip().lower()
        text = trim_words(item["text"], LEAD_WORDS)
        if name and name not in out and kind in LEAD_KINDS and text:
            out[name] = (kind, text)
    return out
