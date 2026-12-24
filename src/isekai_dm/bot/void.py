"""The White Void: creating a character step by step, in the 2024 rules' order, then a story, then the Gift. Pure
over the store: every function loads the player's creation, checks the step, changes it and saves it. The goddess's words are in void_text."""
from __future__ import annotations

import re
from dataclasses import replace

from isekai_dm.ai.void_ai import offline_draft
from isekai_dm.bot import BotError
from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, class_skill_options, suggested_increase
from isekai_dm.bot.profiles import GENDERS, change_profile
from isekai_dm.rules.abilities import ABILITIES
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng
from isekai_dm.srd import Srd

STEPS = ("class", "background", "species", "gender", "scores", "skills", "kit", "name", "appearance", "old_life",
         "death", "longing", "draft", "gift", "status")
TYPED = ("name", "appearance", "old_life", "death", "longing")
QUESTIONS = {"old_life": "Who were you in your old life?", "death": "How did you die?",
             "longing": "What do you miss, or still want?"}
ANSWER_WORDS = 120
APPEARANCE_WORDS = 80
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z' -]{0,22}[A-Za-z]$")
PASSED = "That choice has passed."
STILL_WRITING = "The goddess is still writing. You can go back once your story is here."
MAX_QUESTIONS = 10


class VoidOpen(BotError):
    """The player already has a White Void open."""

    def __init__(self, thread: str | None):
        super().__init__(f"Your White Void is still open: <#{thread}>." if thread else "Your White Void is still open.")
        self.thread = thread


def load(store, server: str, player: str) -> dict | None:
    return store.load_creation(server, player)


def _need(store, server: str, player: str) -> dict:
    c = store.load_creation(server, player)
    if c is None:
        raise BotError("You don't have a White Void open. Use /reincarnate.")
    return c


def _veteran(store, server: str, player: str) -> bool:
    from isekai_dm.bot.death import lost_a_graduate
    return lost_a_graduate(store, server, player)


def open_void(store, server: str, player: str, now: float) -> dict:
    existing = store.load_creation(server, player)
    if existing is not None:
        raise VoidOpen(existing.get("thread"))
    ch = store.character_of(server, player)
    if ch is not None:
        raise BotError(f"You already play {ch.name}. One character per player per server. "
                       "To start over, use /character retire.")
    if store.load_pool(server).claim_status(player) is not None:
        raise BotError("Your sibling claim is still with the admins. Withdraw it with /character withdraw first.")
    c = {"player": player, "thread": None, "step": "class", "class": None, "background": None, "species": None,
         "gender": None, "scores": None, "increase": None, "skills": [], "swap": [], "offers": [], "gift": None, "name": None,
         "appearance": None, "answers": [], "draft": None, "redrafted": False, "questions": 0, "asks": [], "draft_tries": 0,
         "started": now, "veteran": _veteran(store, server, player)}
    store.save_creation(server, player, c)
    return c


def set_thread(store, server: str, player: str, thread: str) -> dict:
    c = _need(store, server, player)
    c["thread"] = thread
    store.save_creation(server, player, c)
    return c


def by_thread(store, server: str, thread: str) -> dict | None:
    return next((c for c in store.creations(server) if c.get("thread") == thread), None)


def _advance(c: dict) -> None:
    c["step"] = STEPS[STEPS.index(c["step"]) + 1]


def _back(c: dict) -> None:
    """One step back. The choices stay, and are dropped later only if a new choice no longer fits them."""
    step = c["step"]
    if step in ("class", "status"):
        raise BotError(PASSED)
    if step == "draft":
        if c["draft"] is None:                                    # a draft on its way would land on the wrong step
            raise BotError(STILL_WRITING)
        c.setdefault("drafted_from", list(c["answers"]))
    c["swap"] = []
    before_the_story = step == "gift" and c["draft"] is None      # saved when the Gift still followed the kit
    c["step"] = "kit" if before_the_story else STEPS[STEPS.index(step) - 1]


def _choose(c: dict, key: str, name: str) -> None:
    """A class or background. A new one drops the scores and skills that were made for the old one."""
    if c[key] is not None and c[key] != name:
        c["scores"], c["increase"], c["skills"] = None, None, []
    c[key] = name


def _to_draft(c: dict) -> None:
    """The last question is answered. After going back, the same answers keep their story. New ones spend the one
    redraft; with that gone, they become the story as they stand, so going back never buys more of the AI."""
    if c["draft"] is None or c.get("drafted_from") == c["answers"]:
        return
    if c["redrafted"]:
        c["draft"], c["as_written"], c["drafted_from"] = offline_draft(c["answers"]), True, list(c["answers"])
    else:
        c["redrafted"], c["draft"], c["draft_tries"] = True, None, 0


def _offer_gifts(store, server: str, player: str, c: dict, rng: Rng) -> None:
    """Three Gifts, rolled once for this creation: going back never rolls new ones."""
    if c["offers"]:
        return
    pool = store.load_pool(server)
    pool.release(player)
    c["offers"] = [g.id for g in pool.roll_offers(player, rng)]
    store.save_pool(server, pool)


def _record_name(records, value: str) -> str:
    for r in records:
        if value.strip().lower() in (r["index"], r["name"].lower()):
            return r["name"]
    raise BotError(PASSED)


def press(srd: Srd, store, server: str, player: str, step: str, value: str, rng: Rng) -> dict:
    """A button press in the void. `step` is the step the button belongs to."""
    c = _need(store, server, player)
    if step != c["step"]:
        raise BotError(PASSED)
    if value == "back":
        _back(c)
    elif step in TYPED and value == "keep":
        kept = typed_so_far(c)
        if kept is None:
            raise BotError(PASSED)
        return answer(store, server, player, kept)
    elif step == "class":
        _choose(c, "class", _record_name(srd._classes.records, value))
        _advance(c)
    elif step == "background":
        _choose(c, "background", _record_name(srd._backgrounds.records, value))
        _advance(c)
    elif step == "species":
        c["species"] = _record_name(srd._species.records, value)
        if c["scores"] is None:
            c["scores"] = dict(ARRANGEMENTS[c["class"]])
            c["increase"] = suggested_increase(srd, c["background"], c["scores"])
        _advance(c)
    elif step == "gender":
        if value not in GENDERS:
            raise BotError(PASSED)
        c["gender"] = value
        _advance(c)
    elif step == "scores":
        _press_scores(srd, c, value)
    elif step == "skills":
        _press_skills(srd, c, value)
    elif step == "kit":
        if value != "take":
            raise BotError(PASSED)
        _advance(c)
    elif step == "gift":
        if value not in c["offers"]:
            raise BotError(PASSED)
        if value in store.load_pool(server).disabled:
            raise BotError("An admin has switched off that Gift; pick another.")
        c["gift"] = value
        if c["draft"] is None:                       # saved when the Gift still followed the kit: the story comes next
            c["step"] = "name"
        else:
            _advance(c)
    elif step == "draft":
        if value == "redraft" and not c["redrafted"] and c["draft"] is not None:
            c["redrafted"], c["draft"], c["draft_tries"] = True, None, 0
        elif value in ("keep", "own") and c["draft"] is not None:
            c["chose_own"] = value == "own"
            _offer_gifts(store, server, player, c, rng)
            _advance(c)
        else:
            raise BotError(PASSED)
    else:
        raise BotError(PASSED)
    store.save_creation(server, player, c)
    return c


def _press_scores(srd: Srd, c: dict, value: str) -> None:
    if value == "use":
        c["swap"] = []
        _advance(c)
    elif value.startswith("swap:") and value[5:] in ABILITIES:
        c["swap"] = [*c["swap"], value[5:]][-2:] if value[5:] not in c["swap"] else c["swap"]
        if len(c["swap"]) == 2:
            a, b = c["swap"]
            c["scores"][a], c["scores"][b] = c["scores"][b], c["scores"][a]
            c["swap"] = []
            c["increase"] = suggested_increase(srd, c["background"], c["scores"]) \
                if sorted(c["increase"].values()) == [1, 2] else c["increase"]
    elif value == "spread":
        c["increase"] = {a["index"]: 1 for a in srd.background(c["background"])["ability_scores"]}
    elif value == "focus":
        c["increase"] = suggested_increase(srd, c["background"], c["scores"])
    else:
        raise BotError(PASSED)


def skill_choice(srd: Srd, c: dict) -> tuple[int, list[str], set[str]]:
    count, options, known = class_skill_options(srd, c["class"], c["background"])
    return count, [s for s in options if s not in known], known


def _press_skills(srd: Srd, c: dict, value: str) -> None:
    count, options, _ = skill_choice(srd, c)
    if value == "done":
        if len(c["skills"]) != count:
            raise BotError(f"Pick exactly {count} skills.")
        _advance(c)
    elif value.startswith("toggle:") and value[7:] in options:
        s = value[7:]
        if s in c["skills"]:
            c["skills"].remove(s)
        elif len(c["skills"]) < count:
            c["skills"].append(s)
        else:
            raise BotError(f"You can pick {count}; tap one you've picked to swap it out.")
    else:
        raise BotError(PASSED)


def typed_so_far(c: dict) -> str | None:
    """What the player typed at this step before going back, if anything."""
    step = c["step"]
    if step in QUESTIONS:
        at = list(QUESTIONS).index(step)
        return c["answers"][at] if at < len(c["answers"]) else None
    return c[step]


def answer(store, server: str, player: str, text: str) -> dict:
    """A typed answer at a typed step: the name, the appearance, or one of the three questions."""
    c = _need(store, server, player)
    step, text = c["step"], " ".join(text.split())
    if step == "name":
        if not NAME_RE.match(text):
            raise BotError("Names are 2 to 24 letters (spaces, ' and - are fine).")
        if text.casefold().endswith("-senpai"):
            raise BotError("Names ending in -senpai are kept for the mentors.")
        if store.character_named(server, text) is not None:
            raise BotError(f"Someone on this server already plays {text}.")
        c["name"] = text
    elif step == "appearance":
        if len(text.split()) > APPEARANCE_WORDS:
            raise BotError(f"Keep it under {APPEARANCE_WORDS} words.")
        c["appearance"] = text
    elif step in QUESTIONS:
        if len(text.split()) > ANSWER_WORDS:
            raise BotError("Keep it under 120 words; the goddess has a long day.")
        at = list(QUESTIONS).index(step)
        c["answers"][at:at + 1] = [text]
        if step == "longing":
            _to_draft(c)
    else:
        raise BotError(PASSED)
    _advance(c)
    store.save_creation(server, player, c)
    return c


def ask(store, server: str, player: str, text: str) -> bool:
    """A question for the goddess, queued for the next void turn. False once the creation's 10 are used."""
    c = _need(store, server, player)
    if c["questions"] >= MAX_QUESTIONS:
        return False
    c["questions"] += 1
    c["asks"].append(" ".join(text.split()))
    store.save_creation(server, player, c)
    return True


def take_asks(store, server: str, player: str) -> list[str]:
    c = store.load_creation(server, player)
    if c is None or not c.get("asks"):
        return []
    asks, c["asks"] = c["asks"], []
    store.save_creation(server, player, c)
    return asks


def set_draft(store, server: str, player: str, draft: dict) -> dict:
    c = _need(store, server, player)
    c["draft"], c["drafted_from"] = draft, list(c["answers"])
    store.save_creation(server, player, c)
    return c


def build(srd: Srd, c: dict) -> Character:
    return build_from_choices(srd, c["name"], cls=c["class"], background=c["background"], species=c["species"],
                              scores=c["scores"], increase=c["increase"], skills=c["skills"])


def finish(srd: Srd, store, server: str, player: str) -> Character:
    """Arrival: build the character, take the Gift (the other offers return to the pool), save the threads."""
    c = _need(store, server, player)
    if c["step"] != "status":
        raise BotError(PASSED)
    if store.character_of(server, player) is not None:
        raise BotError("You already have a character on this server.")
    ch = build(srd, c)
    pool = store.load_pool(server)
    pool.pick(player, ch.name, c["gift"])
    ch = replace(ch, gift_id=c["gift"])
    store.save_character(server, player, ch)
    store.save_pool(server, pool)
    draft = c["draft"] or {}
    change_profile(store, server, ch.name, lambda p: p.update(
        backstory=draft.get("backstory", ""), goal=draft.get("goal", ""), unfinished=draft.get("unfinished", ""),
        appearance=c["appearance"] or "", gender=c.get("gender") or "", **({"tips": False} if c.get("veteran") else {})))
    store.delete_creation(server, player)
    return ch


def cancel(store, server: str, player: str) -> dict:
    c = _need(store, server, player)
    pool = store.load_pool(server)
    pool.release(player)
    store.save_pool(server, pool)
    store.delete_creation(server, player)
    return c


RETIRE_WARNING = ("Retiring is permanent: {name} leaves the story, and you start over in the White Void. "
                  "{name}'s Gift returns to the world.")


def retire(store, server: str, player: str, name: str, now: float) -> str:
    """The player retires their living character: it leaves its party (logged there), its Gift returns to the world
    and the player may reincarnate."""
    ch = store.character_of(server, player)
    if ch is None or ch.name != name:
        raise BotError(PASSED)
    from isekai_dm.bot.death import leave_the_world
    from isekai_dm.bot.fights import to_the_death
    if to_the_death(store, server, player):
        raise BotError(f"{name} is in a fight to the death. End it first: /duel yield.")
    label = leave_the_world(store, server, player, name, now, f"🕯️ {name} retired from adventuring.", why="retired")
    change_profile(store, server, label, lambda p: p.update(retired=True))
    return f"🕯️ {name} has retired. Use /reincarnate when you're ready."
