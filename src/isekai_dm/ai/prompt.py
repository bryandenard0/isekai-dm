"""DM prompts, in cache order: tools, the DM rules, the world primer and the world bible (each a cache
breakpoint), then one user turn.

Everything up to the breakpoint is identical on every call, so later calls read it from the prompt cache. The user turn
holds what changes: the party, the story so far and the new messages. No clock, ids or timestamps anywhere."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.ai.client import DMRequest

CACHE = {"type": "ephemeral"}


@dataclass(frozen=True)
class MemberView:
    name: str
    class_name: str
    level: int
    hp: int
    max_hp: int
    present: bool
    threads: tuple[str, str, str] = ("", "", "")    # old life, goal, unfinished thing (Plan 6c)
    gift: str = ""                                  # what their Gift does, and where (Plan 11d)
    companion: str = ""                             # the hound that goes with them (Plan 11c)
    gender: str = ""                                # Male, Female, Non-binary, or not said
    leads: tuple[str, ...] = ()                     # what their quests left open, newest first (Plan 17)


def system_blocks(rules: str, primer: str, bible: str = "") -> list[dict]:
    """The DM rules, the primer (cache breakpoint), and the world bible when there is one (its own breakpoint: it
    changes only when a session's facts are written or an admin edits it)."""
    blocks = [{"type": "text", "text": rules},
              {"type": "text", "text": f"# World primer\n\n{primer}", "cache_control": dict(CACHE)}]
    if bible:
        blocks.append({"type": "text", "text": bible, "cache_control": dict(CACHE)})
    return blocks


PRONOUNS = {"Male": "he/him", "Female": "she/her", "Non-binary": "they/them"}


def party_lines(members: list[MemberView]) -> list[str]:
    out = []
    for m in members:
        line = f"{m.name}: {m.class_name} {m.level}, HP {m.hp}/{m.max_hp}"
        out.append(line if m.present else f"{line} (away: not in this session)")
        if m.gender in PRONOUNS:
            out.append(f"  Gender: {m.gender.lower()} ({PRONOUNS[m.gender]})")
        out += [f"  {label}: {text}" for label, text in zip(("Old life", "Goal", "Unfinished"), m.threads, strict=True)
                if text]
        out += [f"  From a quest: {text}" for text in m.leads]
        out += [f"  {line}" for line in (m.gift, m.companion) if line]
    return out


def log_lines(entries, names: dict[str, str], limit: int) -> list[str]:
    """The last `limit` party-log entries, oldest first, as the DM should read them."""
    out = []
    entries = [e for e in entries if e.kind != "tip"]       # teaching tips are for players, not the DM
    for e in entries[-limit:] if limit > 0 else []:
        if e.kind == "chat":
            out.append(f"{names.get(e.author, e.author)}: {e.text}")
        elif e.kind == "dm":
            out.append(f"DM: {e.text}")
        elif e.kind == "roll":
            out.append(e.text)
        else:
            out.append(f"({e.text})")
    return out


def turn_text(party: list[str], log: list[str], batch: list[str], *, opening: bool = False,
              spotlight: str | None = None, lesson: str | None = None, senpai: str | None = None,
              where: str | None = None, quest: str | None = None, fight: str | None = None,
              alone: str | None = None) -> str:
    parts = ["## The party", *party]
    if where:
        parts += ["", "## Where they are", where]
    if quest:
        parts += ["", "## The quest", quest]
    if alone:
        parts += ["", "## One player", alone]
    if senpai:
        parts += ["", "## The Senpai", senpai]
    if spotlight:
        parts += ["", "## Spotlight", spotlight]
    if lesson:
        parts += ["", "## Lessons still to learn", lesson]
    parts += ["", "## The story so far", *(log or ["(nothing yet: this is the first scene)"])]
    if fight:
        parts += ["", "## A fight is on", fight]
    if opening:
        parts += ["", ("Open the session with a scene for the characters who are here: where they are, what they "
                      "notice, and something to act on.")]
    else:
        parts += ["", "## New messages", *batch, "", "Answer the new messages."]
    return "\n".join(parts)


def build_request(*, model: str, max_tokens: int, effort: str, rules: str, primer: str, tools: list[dict],
                  party: list[str], log: list[str], batch: list[str], opening: bool = False,
                  bible: str = "", spotlight: str | None = None, lesson: str | None = None,
                  senpai: str | None = None, where: str | None = None, quest: str | None = None,
                  fight: str | None = None, alone: str | None = None) -> DMRequest:
    return DMRequest(model=model, max_tokens=max_tokens, effort=effort, tools=tools,
                     system=system_blocks(rules, primer, bible),
                     messages=[{"role": "user", "content": turn_text(party, log, batch, opening=opening,
                                                                            spotlight=spotlight, lesson=lesson,
                                                                            senpai=senpai, where=where, quest=quest,
                                                                            fight=fight, alone=alone)}])
