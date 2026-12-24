"""One DM turn: check the caps, build the prompt, call the model, roll any checks it asks for, price every call, and
log everything to the party log before it is posted. No Discord; the client and clock are injected."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from isekai_dm.ai.checks import CHECK_TOOL, resolve_check
from isekai_dm.ai.client import DMClient, DMClientError, DMResult
from isekai_dm.ai.fight_ai import (
    BOSS_TOOL,
    FIGHT_STARTED,
    FIGHT_TOOL,
    MILESTONE_TOOL,
    REST_TOOL,
    RESTED,
    SHOP_TOOL,
    TOURNAMENT_OPENED,
    TOURNAMENT_TOOL,
    milestone_result,
    round_request,
)
from isekai_dm.ai.gift_tool import GIFT_TOOL
from isekai_dm.ai.place_tool import CHANGE_TOOL, CHANGED, NO_PLACE, PLACE_TOOL, arrived_text, did_it_reach
from isekai_dm.ai.pricing import RATES, price_cents
from isekai_dm.ai.prompt import MemberView, build_request, log_lines, party_lines
from isekai_dm.ai.quest_ai import BOSS_ONLY, FINISH_TOOL, board_request, quest_text, raid_text, read_board
from isekai_dm.ai.wrapup import WrapupError, validate, wrapup_request
from isekai_dm.bot.admin import over_cap, record_spend
from isekai_dm.bot.bible import bible_text, record_fact
from isekai_dm.bot.config import Settings
from isekai_dm.bot.fights import (
    FightError,
    fight_note,
    full_budget,
    load_fight,
    opening_text,
    save_fight,
    start_boss_fight,
    start_fight,
)
from isekai_dm.bot.gifts import gift_note, story_gift, story_use, told
from isekai_dm.bot.hound import hound_note
from isekai_dm.bot.lessons import lesson_nudge
from isekai_dm.bot.levelups import LevelUp, milestone, milestone_refusal
from isekai_dm.bot.parties import party_of
from isekai_dm.bot.places import around, arrive, change, other_names, overtaken_here, place_key
from isekai_dm.bot.profiles import (
    LEADS_READ,
    add_lead,
    change_profile,
    lead_lines,
    load_profile,
    spotlight_nudge,
    tips_on,
)
from isekai_dm.bot.quests import end_quest, finish_refusal, out_of_time, pay_quest, quest_on
from isekai_dm.bot.rests import breather, party_rest, rest_refusal
from isekai_dm.bot.senpai import Senpai, assigned, prompt_text, teaching
from isekai_dm.bot.sessions import active_session
from isekai_dm.bot.shops import open_shop
from isekai_dm.bot.store import DUEL_MARK, QUEST_MARK
from isekai_dm.bot.tournament import TournamentError, open_tournament, tournament_refusal
from isekai_dm.bot.tutorial import alone, note
from isekai_dm.gifts.use import NEXT_CHECK
from isekai_dm.rules.character import merged
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.items import Item
from isekai_dm.rules.quests import limits
from isekai_dm.rules.raids import FOLLOWERS, boss_for, followers
from isekai_dm.rules.teaching import check_tip, lesson_of, tip_key
from isekai_dm.srd import Srd

OVER_CAP_TEXT = "📜 The DM has run out of ink for this month. An admin can raise MONTHLY_AI_CAP_USD."
OVER_BUDGET_TEXT = "📜 This session has run long. End it with /session end and start a fresh one."
REFUSAL_TEXT = "🌫️ The scene blurs for a moment. Try that another way."
LOST_TEXT = "🌫️ The DM lost the thread for a moment; say that again."
NARRATE_NOW = "No more rolls this turn: narrate the outcome now."
QUEST_OVER = "The quest is over: narrate the ending now."
MAX_TOOL_ROUNDS = 4
LOST_PAGE_TEXT = "📖 The chronicler lost the page; this session's summary will be retried."
WRAPUP_TRIES = 3
WRAPUP_MIN_CHAT = 3
WRAPUP_LOG_LINES = 400

_SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]*_]*(?=\s|$)")


def trim_to_sentence(text: str) -> str:
    """A reply cut off by max_tokens, trimmed back to its last full sentence."""
    text = text.strip()
    ends = list(_SENTENCE_END.finditer(text))
    return text[:ends[-1].end()] if ends else f"{text}…"


@dataclass
class DM:
    client: DMClient
    srd: Srd
    store: object
    settings: Settings
    rules: str
    primer: str
    clock: Callable[[], float]
    rng: object
    senpai: tuple[Senpai, ...] = ()
    levels: list[LevelUp] = field(default_factory=list)              # the last turn's, for take_levels
    given: list[Item] = field(default_factory=list)      # a quest's things, just handed over
    scenes: dict[tuple[str, str], str] = field(default_factory=dict)   # (server, party) -> a place to show them

    # --- public -------------------------------------------------------------------------------
    def turn(self, server: str, party_name: str, batch: list[str], *, since: float | None = None) -> list[str]:
        """Answer a batch of party chat. `since` is when the batch began: chat logged from then on is the batch."""
        return self._run(server, party_name, batch, since=since, opening=False)

    def opening(self, server: str, party_name: str) -> list[str]:
        return self._run(server, party_name, [], since=None, opening=True)

    # --- the turn -----------------------------------------------------------------------------
    def _run(self, server, party_name, batch, *, since, opening) -> list[str]:
        session = active_session(self.store, server, party_name)
        if session is None:
            return []
        now = self.clock()
        if over_cap(self.store, server, "ai", self.settings, now):
            return self._post(server, party_name, ["notice"], [OVER_CAP_TEXT])
        quest = quest_on(self.store, server, party_name)
        fight = load_fight(self.store, server, party_name, now)
        fighting = fight is not None
        raiding = quest is not None and quest["kind"] == "raid"
        allowed = self.settings.raid_token_budget if raiding else self.settings.quest_token_budget
        used = session.get("tokens", 0) / allowed
        final = quest is not None and used >= 1 and not fighting        # out of time: one more turn, to end it
        if quest is None and session.get("tokens", 0) >= self.settings.session_token_budget:
            return self._post(server, party_name, ["notice"], [OVER_BUDGET_TEXT])

        party = self.store.load_party(server, party_name)
        chars = {p: self.store.character_of(server, p) for p in party["members"]}
        names = {p: ch.name for p, ch in chars.items() if ch}
        present = set(session["players"])
        profiles = {p: load_profile(self.store, server, ch.name) for p, ch in chars.items() if ch}
        members = [MemberView(ch.name, ch.class_index.replace("-", " ").title(), ch.level, ch.current_hp, ch.max_hp,
                              p in present, tuple(profiles[p][k] for k in ("backstory", "goal", "unfinished")), gift_note(ch),
                              hound_note(ch), leads=tuple(lead_lines(profiles[p], LEADS_READ)) if quest is None else (),
                              gender=profiles[p]["gender"])
                   for p, ch in chars.items() if ch]
        here_now = [(ch.name, profiles[p]) for p, ch in chars.items() if ch and p in present]
        roll_party = {ch.name.lower(): (ch, p in present) for p, ch in chars.items() if ch}
        # chat from `since` on is the batch itself (or the next one), so it is not repeated as story
        entries = [e for e in self.store.read_log(server, party_name)
                   if (since is None or e.kind != "chat" or e.at < since) and e.kind != "recap"]
        summaries = [e for e in entries if e.kind == "summary"]
        story = []
        if summaries:      # the last two summaries stand in for everything before them
            last = max(i for i, e in enumerate(entries) if e.kind == "summary")
            story = [f"Previously: {e.text}" for e in summaries[-2:]]
            entries = entries[last + 1:]
        story += log_lines(entries, names, self.settings.dm_log_lines)
        tools = [CHECK_TOOL] if fighting else [CHECK_TOOL, FIGHT_TOOL]
        if not fighting:
            tools += [SHOP_TOOL, PLACE_TOOL, CHANGE_TOOL]
        if not fighting and any(story_gift(ch) for p, ch in chars.items() if ch and p in present):
            tools.append(GIFT_TOOL)
        if any(rest_refusal(self.store, server, party_name, k) is None for k in ("short", "long")):
            tools.append(REST_TOOL)
        if milestone_refusal(self.store, server, party_name) is None:
            tools.append(MILESTONE_TOOL)
        if tournament_refusal(self.store, server, party_name) is None:
            tools.append(TOURNAMENT_TOOL)
        if quest is not None and not quest["outcome"] and not fighting:
            tools = [FINISH_TOOL] if final else [*tools, FINISH_TOOL]
            if raiding and quest.get("boss_fight") != "won":       # out of time with the boss at large: only words
                tools = [] if final else [BOSS_TOOL] if used >= BOSS_ONLY else [*tools, BOSS_TOOL]
        senpai = assigned(party, self.senpai)
        request = build_request(model=self.settings.dm_model, max_tokens=self.settings.dm_max_tokens,
                                effort=self.settings.dm_effort, rules=self.rules, primer=self.primer,
                                tools=tools, party=party_lines(members),
                                log=story, batch=batch,
                                opening=opening,
                                bible=bible_text(self.store.entries(server), self.settings.bible_max_chars),
                                spotlight=spotlight_nudge(here_now), lesson=teaching(senpai, lesson_nudge(here_now)),
                                senpai=prompt_text(senpai) if senpai else None,
                                where=self._where(server, party_name, fighting),
                                quest=self._quest(quest, chars, session, used) if quest else None,
                                fight=fight_note(fight) if fighting else None,
                                alone=self._alone(server, party, chars))

        posts: list[str] = []
        if opening and summaries:
            posts += self._post(server, party_name, ["recap"], [f"📜 Previously on… {summaries[-1].text}"])
        rounds, gifts_used = 0, set()
        while True:
            try:
                result = self.client.respond(request)
            except DMClientError:
                return posts + self._post(server, party_name, ["notice"], [LOST_TEXT])
            self._spend(server, party_name, result, now, f"dm turn {party_name}")
            if result.stop_reason == "refusal":
                posts += self._post(server, party_name, ["notice"], [REFUSAL_TEXT])
                return posts + (self._time_up(server, party_name, quest) if final else [])
            calls = result.tool_calls if result.stop_reason == "tool_use" else []
            text = trim_to_sentence(result.text) if result.stop_reason == "max_tokens" else result.text
            if text:
                posts += self._post(server, party_name, ["dm"], [text])
                told(self.store, server, party_name)
            if not calls or rounds > MAX_TOOL_ROUNDS:       # out of time isn't the players' failure
                return posts + (self._time_up(server, party_name, quest) if final else [])
            rounds += 1
            answers = []
            for call in calls:
                if rounds > MAX_TOOL_ROUNDS:
                    answers.append(_tool_answer(call["id"], NARRATE_NOW, True))
                    continue
                if call.get("name") == FINISH_TOOL["name"]:
                    outcome = call.get("input", {}).get("outcome")
                    refusal = finish_refusal(self.store, server, party_name, outcome, last=final)
                    if refusal is None:
                        lines, got = self._finish(server, party_name, quest, outcome, call.get("input", {}).get("what"))
                        posts += lines
                        refusal, is_error = (f"{QUEST_OVER} It was a {outcome}."
                                             + (f" Their reward, already handed over: {'; '.join(got)}." if got else "")), False
                    else:
                        is_error = True
                    answers.append(_tool_answer(call["id"], refusal, is_error))
                    continue
                if quest is not None and self._decided(server, party_name):
                    answers.append(_tool_answer(call["id"], QUEST_OVER, True))
                    continue
                if call.get("name") == TOURNAMENT_TOOL["name"]:
                    args = call.get("input", {})
                    try:
                        t = open_tournament(self.store, server, party_name, args.get("name", ""),
                                            args.get("place", ""), self.rng.getrandbits(32))
                    except TournamentError as e:
                        answers.append(_tool_answer(call["id"], str(e), True))
                        continue
                    posts += self._post(server, party_name, ["tournament"], [f"🏟️ {t.name} opens at {t.place}."])
                    answers.append(_tool_answer(call["id"], TOURNAMENT_OPENED, False))
                    continue
                if call.get("name") == MILESTONE_TOOL["name"]:
                    text, is_error = self._milestone(server, party_name, posts)
                    answers.append(_tool_answer(call["id"], text, is_error))
                    continue
                if call.get("name") == GIFT_TOOL["name"]:
                    use = story_use(self.store, server, party_name, call.get("input", {}), batch=batch,
                                    used=gifts_used, rng=self.rng)
                    if use.line:
                        posts += self._post(server, party_name, ["gift"], [use.line])
                    answers.append(_tool_answer(call["id"], use.answer, use.is_error))
                    continue
                if call.get("name") == REST_TOOL["name"]:
                    kind = str(call.get("input", {}).get("kind", ""))
                    refusal = rest_refusal(self.store, server, party_name, kind)
                    if refusal is None:
                        lines = party_rest(self.srd, self.store, server, party_name, kind, self.rng)
                        posts += self._post(server, party_name, ["rest"] * len(lines), lines)
                    answers.append(_tool_answer(call["id"], refusal or RESTED, refusal is not None))
                    continue
                if call.get("name") == SHOP_TOOL["name"]:
                    shop = open_shop(self.srd, self.store, server, party_name, call.get("input", {}), self.rng)
                    if shop.line:
                        posts += self._post(server, party_name, ["shop"], [shop.line])
                    answers.append(_tool_answer(call["id"], shop.answer, shop.is_error))
                    continue
                if call.get("name") in (PLACE_TOOL["name"], CHANGE_TOOL["name"]):
                    text, is_error = self._place(server, party_name, call["name"], call.get("input", {}), posts)
                    answers.append(_tool_answer(call["id"], text, is_error))
                    continue
                if call.get("name") in (FIGHT_TOOL["name"], BOSS_TOOL["name"]):
                    if raiding and call["name"] == BOSS_TOOL["name"] and quest.get("boss_fight") != "won":
                        lines = breather(self.srd, self.store, server, party_name, self.rng)
                        posts += self._post(server, party_name, ["rest"] * len(lines), lines)
                    text, is_error = self._start_fight(server, party_name, call["name"], call.get("input", {}),
                                                       session, now)
                    if not is_error:
                        posts += self._post(server, party_name, ["fight"], [text])
                        text = FIGHT_STARTED
                    answers.append(_tool_answer(call["id"], text, is_error))
                    continue
                roll_party = self._as_stored(server, roll_party)
                outcome = resolve_check(self.srd, roll_party, call.get("input", {}), self.rng,
                                        quiet=self._no_swagger(server, party_name, roll_party))
                self._keep_spent(server, party_name, roll_party, outcome)
                if outcome.line:
                    posts += self._post(server, party_name, ["roll"], [outcome.line])
                if outcome.check is not None:
                    tip = self._teach(server, outcome, session["started"])
                    if tip:
                        posts += self._post(server, party_name, ["tip"], [tip])
                answers.append(_tool_answer(call["id"], outcome.result, outcome.is_error))
            request.messages = [*request.messages, {"role": "assistant", "content": result.content},
                                {"role": "user", "content": answers}]

    def _quest(self, quest: dict, chars: dict, session: dict, used: float) -> str:
        here = [ch for ch in chars.values() if ch]
        if quest["outcome"]:
            return f"{quest['title']} is over: {quest['outcome']}. Narrate the ending. Promise no reward, level or sequel."
        room = limits(quest, full_budget(here), len(here))
        if quest["kind"] == "raid" and here:
            return raid_text(quest, players=len(here), budget=room.budget, fights=room.fights, used=used,
                             monster=boss_for(quest["boss"], [ch.level for ch in here]), band=FOLLOWERS[quest["boss"]],
                             followers=followers(self.srd, quest["boss"], full_budget(here), len(here)))
        return quest_text(quest, players=len(here), budget=room.budget, fights=room.fights, posts=session["messages"],
                          used=used)

    def _decided(self, server: str, party_name: str) -> bool:
        quest = quest_on(self.store, server, party_name)
        return quest is None or bool(quest["outcome"])

    def _finish(self, server: str, party_name: str, quest: dict, outcome: str,
                what: str | None = None) -> tuple[list[str], list[str]]:
        """End the quest and pay it: (the posts, who got what). Nothing the second time."""
        lines = end_quest(self.srd, self.store, server, quest["id"], outcome, self.clock(), self.rng, what)
        got = pay_quest(self.srd, self.store, server, quest["id"], self.given)
        return (self._post(server, party_name, ["reward"], ["\n".join(lines)]) if lines else []), got

    def _time_up(self, server: str, party_name: str, quest: dict) -> list[str]:
        return self._finish(server, party_name, quest, out_of_time(self.store, server, quest["id"]))[0]

    def take_given(self) -> list[Item]:
        """The things quests have just handed over, once, for their pictures."""
        out, self.given = self.given, []
        return out

    def _alone(self, server: str, party: dict, chars: dict) -> str | None:
        if not alone(self.store, server, party):
            return None
        return note(chars[party["members"][0]].level)

    def _where(self, server: str, party_name: str, fighting: bool) -> str:
        where = around(self.store, server, party_name)
        if not where:
            return "" if fighting else NO_PLACE
        if not fighting and (name := overtaken_here(self.store, server, party_name)):
            where += f"\n{did_it_reach(name)}"
        others = other_names(self.store, server, party_name)
        return f"{where}\nOther places they know: {', '.join(others)}." if others else where

    def _place(self, server: str, party_name: str, tool: str, call: dict, posts: list[str]) -> tuple[str, bool]:
        """One set_scene or change_place call. What it asks to show waits in `self.scenes`."""
        now = self.clock()
        if tool == PLACE_TOOL["name"]:
            done = arrive(self.store, server, party_name, call, now)
            answer = "" if done.error else arrived_text(done.place, done.new, done.news, done.outside)
        else:
            done, answer = change(self.store, server, party_name, call, now), CHANGED
            if done.line:
                posts += self._post(server, party_name, ["place"], [done.line])
        if done.error:
            return done.error, True
        if call.get("show") is True:
            self.scenes[server, party_name] = place_key(done.place["name"])
        return answer, False

    def take_scene(self, server: str, party_name: str) -> str | None:
        """The key of the place the last turn wants shown, once."""
        return self.scenes.pop((server, party_name), None)

    def _milestone(self, server: str, party_name: str, posts: list[str]) -> tuple[str, bool]:
        """Level the party up; the thread lines go into `posts`, the rest waits in `self.levels`."""
        try:
            done = milestone(self.srd, self.store, server, party_name)
        except CreationError as e:
            return str(e), True
        posts += self._post(server, party_name, ["level"] * len(done),
                            [f"⬆️ {u.name} reaches level {u.level}." for u in done])
        awakened = [(u.name, u.awakened) for u in done if u.awakened]
        posts += self._post(server, party_name, ["level"] * len(awakened),
                            [f"🌀 {name}'s Gift awakens." for name, _ in awakened])
        self.levels += done
        return milestone_result([(u.name, u.level) for u in done], awakened), False

    def take_levels(self) -> list[LevelUp]:
        """The last turn's level-ups, once: each player's private Status Update, and what their cards need."""
        out, self.levels = self.levels, []
        return out

    def _start_fight(self, server, party_name, tool: str, spec: dict, session: dict, now: float) -> tuple[str, bool]:
        """(the fight's opening post, False), or (why the layout was refused, True)."""
        if self.store.load_fight(server, party_name) is not None:
            return "A fight is already on.", True
        begin = start_boss_fight if tool == BOSS_TOOL["name"] else start_fight
        try:
            fight = begin(self.srd, self.store, server, party_name, spec, self.rng, now,
                          players=set(session["players"]))
        except FightError as e:
            return f"The engine refused that layout: {e} Fix it and call {tool} again.", True
        return opening_text(fight), False

    def _keep_spent(self, server: str, party_name: str, roll_party: dict, outcome) -> None:
        """Save what a check spent (Swagger Streak, a Gift's price). A fight that is on holds its own copy."""
        ch = outcome.character
        if ch is None or ch == roll_party[ch.name.lower()][0]:
            return
        before = roll_party[ch.name.lower()][0]
        self.store.update_character(server, self.store.character_named(server, ch.name)[0],
                                    lambda now: merged(before, ch, now))
        if roll_party[ch.name.lower()][0].gift_unsteady and not ch.gift_unsteady:
            fight = load_fight(self.store, server, party_name)
            if fight is not None and ch.name in fight.enc.combatants:
                fight.enc.combatants[ch.name].effects.discard(NEXT_CHECK)
                save_fight(self.store, server, fight)

    def _as_stored(self, server: str, roll_party: dict) -> dict:
        """The party as it is now: a rest, a level or an earlier check in this same turn may have changed it."""
        found = {k: self.store.character_named(server, ch.name) for k, (ch, _) in roll_party.items()}
        return {k: (found[k][1] if found[k] else ch, here) for k, (ch, here) in roll_party.items()}

    def _no_swagger(self, server: str, party_name: str, roll_party: dict) -> frozenset[str]:
        """Who won't use Swagger Streak: anyone who switched it off, and everyone in a fight, which keeps its own count."""
        if self.store.load_fight(server, party_name) is not None:
            return frozenset(roll_party)
        return frozenset(k for k, (ch, _) in roll_party.items()
                         if "swagger-streak" in load_profile(self.store, server, ch.name)["reactions_off"])

    def _teach(self, server: str, outcome, session_started: float) -> str:
        """Mark the roll's lesson learned and decide its tip, in one profile write. Tips on: once per kind of roll
        per session. Tips off: only the first time the character meets the rule at all."""
        r, ch = outcome.check, outcome.character
        key, lesson, due = tip_key(r), lesson_of(r), []

        def change(p: dict) -> None:
            if tips_on(p):
                due.append(p["tipped"].get(key) != session_started)
            else:
                due.append(lesson not in p["learned"])
            if lesson not in p["learned"]:
                p["learned"].append(lesson)
            if due[0]:
                p["tipped"][key] = session_started

        change_profile(self.store, server, ch.name, change)
        return check_tip(self.srd, ch, r) if due[0] else ""

    # --- the session wrap-up --------------------------------------------------------------------
    def wrapup(self, server: str, party_name: str) -> list[str]:
        """Summarize a finished session: the summary (posted and logged), each player's journal, and new world facts.
        Runs from the worker thread; a failure is retried on later ticks, at most WRAPUP_TRIES times."""
        job = self.store.load_wrapup(server, party_name)
        if job is None:
            return []
        now = self.clock()
        entries = [e for e in self.store.read_log(server, party_name, since=job["started"]) if e.at <= job["ended"]]
        if sum(e.kind == "chat" for e in entries) < WRAPUP_MIN_CHAT:
            return self._end_wrapup(server, party_name, "Nothing to summarize: fewer than 3 messages.")
        if getattr(self.client, "offline", False):
            return self._end_wrapup(server, party_name, "No summary: the DM is not connected.")
        if over_cap(self.store, server, "ai", self.settings, now):
            return self._end_wrapup(server, party_name, "No summary: this month's AI budget is spent.")

        quest = (self.store.load_party(server, party_name) or {}).get("title")
        if quest:                                    # the dead have no more journal; someone who left still has
            played = job.get("names", {})            # and a new character wasn't there
            job["players"] = [p for p in job["players"] if (ch := self.store.character_of(server, p))
                              and ch.name == played.get(p, ch.name)]
            if not job["players"]:
                return self._end_wrapup(server, party_name, "No summary: no one is left to remember it.")
        names = dict(job.get("names", {}))
        for p in job["players"]:
            ch = self.store.character_of(server, p)
            names[p] = ch.name if ch else p
        players = [names[p] for p in job["players"]]
        journals = {n: (self.store.load_journal(server, n) or {}).get("text", "") for n in players}
        request = wrapup_request(model=self.settings.helper_model, log=log_lines(entries, names, WRAPUP_LOG_LINES),
                                 players=players, journals=journals,
                                 existing=[e["name"] for e in self.store.entries(server)], quest=quest)
        try:
            result = self.client.respond(request)
            self._spend(server, party_name, result, now, f"wrap-up {party_name}", model=self.settings.helper_model)
            done = validate(result.json(), players)
        except (DMClientError, WrapupError):
            job["tries"] += 1
            if job["tries"] >= WRAPUP_TRIES:
                return self._end_wrapup(server, party_name, "The session's summary was skipped after 3 tries.")
            self.store.save_wrapup(server, party_name, job)
            return [LOST_PAGE_TEXT]

        self.store.append_log(server, party_name, now, "summary", "bot", done.summary)
        for name, text in done.journals.items():
            old = self.store.load_journal(server, name) or {}
            self.store.save_journal(server, name, {"text": text, "sessions": old.get("sessions", 0) + 1})
        for kind, name, text in done.facts:
            if not record_fact(self.store, server, kind, name, text, f"quest:{quest}" if quest else f"party:{party_name}", now):
                kept = self.store.load_entry(server, name)["name"]
                self.store.append_log(server, party_name, now, "note", "bot",
                                      f"Another party's account of {kept} was kept.")
        for name in players:
            lit = name in done.spotlight

            def count(p: dict, lit: bool = lit) -> None:
                p["spotlight_sessions"] = 0 if lit else p["spotlight_sessions"] + 1
                p["spotlights"] += 1 if lit else 0
            change_profile(self.store, server, name, count)
        if quest:
            self._keep_leads(server, quest, done.leads, now)
        self.store.delete_wrapup(server, party_name)
        return [f"📖 Session summary: {done.summary}"]

    def _keep_leads(self, server: str, quest: str, leads: dict[str, tuple[str, str]], now: float) -> None:
        """Each lead goes on its character's profile, and into their campaign party's log for its DM to pick up."""
        for name, (kind, text) in leads.items():
            add_lead(self.store, server, name, kind, text, quest, now)
            found = self.store.character_named(server, name)
            campaign = party_of(self.store, server, found[0]) if found else None
            if campaign is not None:
                self.store.append_log(server, campaign["name"], now, "note", "bot",
                                      f"{name} was away on a quest, {quest}. It left a {kind}: {text}")

    def _end_wrapup(self, server: str, party_name: str, note: str) -> list[str]:
        self.store.append_log(server, party_name, self.clock(), "note", "bot", note)
        self.store.delete_wrapup(server, party_name)
        return []

    def _post(self, server, party_name, kinds: list[str], texts: list[str]) -> list[str]:
        now = self.clock()
        for kind, text in zip(kinds, texts, strict=True):
            self.store.append_log(server, party_name, now, kind, "bot", text)
        return texts

    def narrate_round(self, server: str, party_name: str, fighters: list[str], lines: list[str]) -> str | None:
        """The DM's telling of a round the engine already played. None offline, over the cap, or on a failure:
        the engine's lines then stand alone."""
        now = self.clock()
        if getattr(self.client, "offline", False) or over_cap(self.store, server, "ai", self.settings, now):
            return None
        request = round_request(model=self.settings.dm_model, primer=self.primer, party=fighters, lines=lines)
        try:
            result = self.client.respond(request)
        except DMClientError:
            return None
        if active_session(self.store, server, party_name) is not None:
            self._spend(server, party_name, result, now, f"fight round {party_name}")
        elif result.usage.total:
            record_spend(self.store, server, "ai", price_cents(self.settings.dm_model, result.usage),
                         f"fight round {party_name}", now)
        if result.stop_reason == "refusal" or not result.text.strip():
            return None
        text = trim_to_sentence(result.text) if result.stop_reason == "max_tokens" else result.text.strip()
        if not party_name.startswith(DUEL_MARK):         # a duel has no party log
            self.store.append_log(server, party_name, now, "dm", "bot", text)
        return text

    def helper(self, server: str, request, note: str) -> DMResult | None:
        """A helper call outside a session (the White Void): None when offline or over this month's cap. The spend is
        recorded; a failed call raises DMClientError."""
        now = self.clock()
        if getattr(self.client, "offline", False) or over_cap(self.store, server, "ai", self.settings, now):
            return None
        result = self.client.respond(request)
        if result.usage.total:
            model = result.model if result.model in RATES else self.settings.helper_model
            record_spend(self.store, server, "ai", price_cents(model, result.usage), note, now)
        return result

    def write_quests(self, server: str, wanted: list[tuple[str, str]], titles: list[str],
                     boss: str = "") -> list[dict] | None:
        """The helper writes these quests for the board. None when it can't; raises DMClientError or QuestTextError when
        the call or its answer is no good."""
        request = board_request(model=self.settings.helper_model, primer=self.primer, wanted=wanted, titles=titles,
                                boss=boss,
                                bible=bible_text(self.store.entries(server), self.settings.bible_max_chars))
        result = self.helper(server, request, f"quest board {QUEST_MARK}0")
        return None if result is None else read_board(result.json(), wanted, titles, boss)

    def _spend(self, server: str, party_name: str, result: DMResult, now: float, note: str,
               model: str | None = None) -> None:
        if result.usage.total == 0:
            return
        model = result.model if result.model in RATES else (model or self.settings.dm_model)   # an unpriced fallback
        record_spend(self.store, server, "ai", price_cents(model, result.usage), note, now)
        tokens = result.usage.total
        self.store.update_session(server, party_name, lambda s: s.__setitem__("tokens", s.get("tokens", 0) + tokens))


def _tool_answer(tool_use_id: str, text: str, is_error: bool) -> dict:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": text, "is_error": is_error}
