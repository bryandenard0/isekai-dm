"""The bot's handlers, with no Discord in them: commands and messages come in as plain values and go out as Replies.

The bot only speaks in party threads during an active session, plus replies to slash commands. Every handled message
is in the store before any reply goes out."""
from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from isekai_dm.ai.client import AnthropicClient, DMClient, DMClientError, OfflineClient
from isekai_dm.ai.fight_ai import action_request
from isekai_dm.ai.painter import OpenAIPainter, Painter
from isekai_dm.ai.pricing import check_image_model, check_model
from isekai_dm.ai.primer import dm_rules, load_primer
from isekai_dm.ai.void_ai import (
    DRAFT_TRIES,
    LOST,
    NO_MORE_QUESTIONS,
    NO_PEN,
    SILENT,
    DraftError,
    draft_request,
    offline_draft,
    question_request,
    validate_draft,
)
from isekai_dm.bot import (
    BotError,
    duels,
    inventory,
    portraits,
    practice,
    quests,
    raids,
    scenes,
    shops,
    tickets,
    tutorial,
)
from isekai_dm.bot import action_buttons as acting
from isekai_dm.bot.abilities import abilities_text, ability_lines, gift_answer, switch_reaction
from isekai_dm.bot.admin import (
    claim_buttons,
    claim_sibling,
    decide,
    gift_switch,
    outcome_text,
    pending_text,
    request_text,
    require_admin,
    spend_text,
    switched_off_text,
    withdraw_claim,
)
from isekai_dm.bot.batching import Batcher, batch_lines
from isekai_dm.bot.bible import HEADINGS, KINDS, LoreError, admin_add, admin_edit, admin_remove, find_entry, record_fact
from isekai_dm.bot.config import Settings
from isekai_dm.bot.death import FALLEN_NOTE, fall, rested_name
from isekai_dm.bot.dm import DM
from isekai_dm.bot.fights import (
    FIGHT_LOST,
    FIGHT_WON,
    ROUND_SECONDS,
    TABLE_TALK,
    UNREADABLE,
    FightError,
    abandoned,
    add_step,
    attack_names,
    board_image,
    board_text,
    can_plan,
    castable,
    check_steps,
    disengage_first,
    drop_leavers,
    echo,
    end_fight,
    everyone_planned,
    extend,
    fight_of,
    fighter_line,
    fighter_of,
    fighting,
    fights_for,
    hidden,
    hound_after,
    last_revivify,
    load_fight,
    next_round,
    opening_text,
    plan_digest,
    plan_text,
    plan_tree,
    resolve_round,
    round_due,
    round_prompt,
    save_fight,
    set_plan,
    start_fight,
    step_out,
    to_remind,
    warning,
)
from isekai_dm.bot.fights import OFFLINE as FIGHT_OFFLINE
from isekai_dm.bot.gallery import Gallery, GalleryError, open_gallery
from isekai_dm.bot.hound import IN_A_FIGHT as HOUND_IN_A_FIGHT
from isekai_dm.bot.hound import bring_back, checked_name, fallen_line, hound_text
from isekai_dm.bot.lessons import (
    CORE,
    DEATH_SAVE_TIP,
    DEATH_SAVES,
    ability_hint,
    features_used,
    fight_lessons,
    lessons_for,
)
from isekai_dm.bot.logs import HEARTBEAT_EVERY, Heartbeat
from isekai_dm.bot.loot import spoils_of
from isekai_dm.bot.options import fight_options
from isekai_dm.bot.parties import (
    create_party,
    invite,
    join,
    leave,
    member_names,
    party_by_thread,
    party_of,
    playing_with,
    quest_group,
    raid_seat,
    roster_lines,
    set_thread,
)
from isekai_dm.bot.picks import change_pick, options_text, pick_choices, picks_text
from isekai_dm.bot.places import around, edit_look, holder_known, place_key, place_named, remove_place, undo_change
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.prizes import award, pay_owed, prize_line
from isekai_dm.bot.profiles import change_profile, lead_lines, load_profile, set_threads, set_tips, tips_on
from isekai_dm.bot.rests import rest_between_sessions
from isekai_dm.bot.senpai import Senpai, assigned, goodbye, load_cast, look_after, senpai_text
from isekai_dm.bot.senpai import swap as swap_senpai
from isekai_dm.bot.sessions import (
    active_session,
    check_pauses,
    end_session,
    here,
    present_count,
    quorum_needed,
    record_message,
    start_session,
)
from isekai_dm.bot.tournament import (
    FORMAT_NAMES,
    VOTE_TEXT,
    TournamentError,
    bracket_text,
    champion_players,
    entered_as,
    entrants,
    entry_and_foe,
    graduates,
    hall_entry,
    load_tournament,
    make_divisions,
    match_over,
    match_reason,
    match_spec,
    next_match,
    round_name,
    rounds,
    save_tournament,
    vote_format,
)
from isekai_dm.bot.void import (
    RETIRE_WARNING,
    TYPED,
    VoidOpen,
    answer,
    ask,
    by_thread,
    cancel,
    finish,
    open_void,
    press,
    retire,
    set_draft,
    take_asks,
)
from isekai_dm.bot.void import load as load_creation
from isekai_dm.bot.void import set_thread as set_void_thread
from isekai_dm.bot.void_text import arrival_text, chosen_text, screen, status_tour
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for, find_ability, fold
from isekai_dm.combat.combatant import sync_to_character
from isekai_dm.combat.encounter import DRAW
from isekai_dm.combat.item_use import usable_items
from isekai_dm.combat.reactions import ALLIES_GIFTS, find_reaction, reactions_of
from isekai_dm.combat.senpai import SENPAI
from isekai_dm.gifts import GiftError
from isekai_dm.gifts.parts import RANK_WORDS
from isekai_dm.present.house_art import house, item_key, senpai_key
from isekai_dm.present.inventory import inventory_text, look_text
from isekai_dm.present.map_layout import layout as map_layout
from isekai_dm.present.map_text import map_text
from isekai_dm.present.status import render_status, status_words
from isekai_dm.rules.character import merged
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.gear import items_of
from isekai_dm.rules.items import Item, ItemError, item_name
from isekai_dm.rules.words import a_or_an, counted
from isekai_dm.srd import Srd

LIMIT = 2000   # Discord's limit for one message
PURSE_ALERT = ("🎨 The artist can't paint: the OpenAI account is out of credit. Add some under Billing on "
               "platform.openai.com (a ChatGPT plan doesn't count). Painting starts again by itself, with no restart.")
PLAN_LIMIT = 500   # characters of a /plan that are read

SRD_ATTRIBUTION = (
    'This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, '
    "available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 "
    "International License, available at https://creativecommons.org/licenses/by/4.0/legalcode."
)
# A link in <angle brackets> opens no preview in Discord.
CREDITS = f"""📜 Credits
{re.sub(r"(https://[^ ]+[^ .])", r"<\1>", SRD_ATTRIBUTION)}
Rules data in machine-readable form comes from 5e-bits/5e-database (MIT License).
The Pugilist's game mechanics are from The Pugilist Class, published by Sterling Vermin Adventuring Co. under the Open Game License version 1.0a. Copyright 2014 Sterling Vermin Adventuring Co. All Rights Reserved. The licence is in the project's repository, in src/isekai_dm/homebrew.
The Iaijutsu Practitioner is our own version of a class by StevTheRenegade, inspired by the Iaijutsu Swordsman by D&D Wiki user Quel.
The pictures are made with an OpenAI image model, from our own descriptions.
🌀 Gifts are this world's house rules, not standard D&D."""


log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Button:
    label: str
    custom_id: str          # isekai:<action>:<server>:<id>
    style: str = "secondary"   # success | danger | secondary
    disabled: bool = False


@dataclass(frozen=True)
class Reply:
    text: str
    ephemeral: bool = False      # only the player who asked sees it
    code: bool = False           # already fenced, if so
    thread: str | None = None    # create a party thread with this name, then call BotCore.thread_created
    duel: str | None = None      # with thread: it's this duel's, so call BotCore.duel_thread_created instead
    channel: str | None = None   # post into this thread (unprompted posts: batch replies and pauses)
    admin: bool = False          # post into the admin channel instead
    dm: str | None = None        # send privately to this player
    buttons: tuple[Button, ...] = ()
    edit: bool = False           # replace the message whose button was pressed (and drop its buttons)
    server: str | None = None    # with admin, when no command is being answered: whose admin channel
    warned: str | None = None    # with admin: once posted, call BotCore.portrait_warned with this
    message_id: str | None = None  # with admin: edit this admin-channel message instead of posting
    private_thread: str | None = None  # create a private thread with this name for `for_player`, then call
    for_player: str | None = None      # BotCore.void_thread_created
    archive: bool = False        # with channel: archive the thread after posting
    quest: str | None = None     # with thread: it's this quest's, so call BotCore.quest_thread_created instead
    board: str | None = None     # with server: this quest's post in the guild's channel, new or edited
    call: str | None = None      # with server: the call for this raid, a post of its own there, new or edited
    form: str | None = None      # ask for a ticket of this kind with a form, then call BotCore.ticket_sent
    ticket: str | None = None    # with private_thread: it's this ticket's, so put the player's words in it and call
                                 # BotCore.ticket_thread_created instead; with admin: call BotCore.ticket_noticed
    nick: str | None = None      # give the player who's being answered this name on the server: a new character's
    wakes: bool = False          # whoever is being answered becomes an Adventurer, before any thread is made
    class_index: str | None = None   # with nick: the new character's class, for the player's role
    lock: str | None = None      # last of all: post the text (if any) in this thread, then lock and archive it
    ask: str | None = None       # ask for a square with a form, then call BotCore.typed with this and what they wrote
    image: bytes | None = None   # a PNG to attach (the battle board)
    image_name: str = "board.png"
    alt: str = ""                # the picture in words, for screen readers
    job: portraits.Job | scenes.SceneJob | None = None   # after sending, run BotCore.paint(job) in the artist's thread and send what it says


PLAN_CHANGED = "Your plan has changed since, so nothing was added. What do you do?"
WAKING = ("reincarnate", "pregen", "sibling")            # the commands that begin a character


def split_message(text: str, limit: int = LIMIT, code: bool = False) -> list[str]:
    """Split on line breaks so every part fits in one Discord message; code parts are fenced one by one."""
    room = limit - (len("```\n\n```") if code else 0)
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > room:                       # a single line too long for one message
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:room])
            line = line[room:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > room and current:
            parts.append(current)
            current = line
        else:
            current = candidate
    parts.append(current)
    return [f"```\n{p}\n```" for p in parts] if code else parts


@dataclass(frozen=True)
class Turn:
    """A DM call waiting to run: a due batch of chat, or a session's opening scene."""
    server: str
    party: str
    thread: str
    lines: tuple[str, ...] = ()
    since: float | None = None
    opening: bool = False
    wrapup: bool = False
    void: str | None = None      # a White Void turn for this player: questions (lines) and the draft
    draft: bool = False
    plan: str | None = None      # a fight: read this player's message (lines) into a plan
    private: bool = False        # with plan: it came from /plan, so the answer goes to the player alone
    early: bool = False          # with plan: it was written before the fight began, so it may be only talk
    said: tuple[tuple[str, str], ...] = ()   # a batch of chat: (player, words), in case a fight has begun since
    fight_round: bool = False    # a fight: play out the round
    portraits: bool = False      # the daily look at the server's portraits (it may delete files, so not in due)
    board: bool = False          # write quests for the board's empty places


def make_client(settings: Settings) -> DMClient:
    """Claude when there is a key; otherwise an offline DM that says so and spends nothing."""
    return AnthropicClient(settings.anthropic_api_key) if settings.anthropic_api_key else OfflineClient()


def make_painter(settings: Settings) -> Painter | None:
    """OpenAI's image model when there is a key; otherwise no artist, and the game plays without portraits."""
    check_image_model(settings.image_model, settings.image_quality)    # an unpriced model is a startup error
    if not settings.openai_api_key:
        return None
    try:
        return OpenAIPainter(settings.openai_api_key, settings.image_model, settings.image_quality)
    except ImportError:
        log.warning("There is an OpenAI key but no openai package (the `art` extra): no portraits.")
        return None


def _replies(text: str, **kw) -> list[Reply]:
    return [Reply(part, **kw) for part in split_message(text, code=kw.get("code", False))]


def do_step(action: str, target: str | None) -> dict:
    """A plan step for one of /do's choices."""
    if action == "knock down":
        return {"kind": "shove", "target": target, "option": "prone"}
    return {"kind": "release" if action == "let go" else action, "target": target}

def _bout(duel: dict | None) -> str:
    return "practice fight" if duel and duel.get("foe") else "duel"



class BotCore:
    def __init__(self, store, srd: Srd, settings: Settings, clock: Callable[[], float] = time.time,
                 rng: random.Random | None = None, client: DMClient | None = None, primer: str | None = None,
                 command_grace: float = 0.0, senpai: tuple[Senpai, ...] | None = None,
                 painter: Painter | None = None, gallery: Gallery | None = None) -> None:
        self.command_grace = command_grace               # seconds a round waits for more steps after a command
        self.store, self.srd, self.settings, self.clock = store, srd, settings, clock
        self.rng = rng or random.Random()
        self.senpai = load_cast(settings.senpai_file, srd) if senpai is None else senpai     # (): no one has any
        self.batcher = Batcher(settings.batch_seconds, settings.batch_max_seconds)
        self._where: dict[str, tuple[str, str]] = {}     # thread -> (server, party name), for open batches
        self._beginning: dict[tuple[str, str], tuple[str, str, float]] = {}   # (server, party) -> a tutorial whose
        # thread is being made: the player, the White Void it was asked for in, and when
        self._openings: list[Turn] = []                  # sessions started since the last tick
        self._prizes: list[Item] = []                    # just won, waiting for the post that names them
        self._plans: list[Turn] = []                     # fighters' messages waiting to be read into plans
        self._rounds: set[tuple[str, str]] = set()       # fights whose round is queued or running
        self.painter = painter or make_painter(settings)
        self.gallery = gallery or open_gallery(settings.art_url)
        self._purse_told: dict[str, float] = {}          # server → when its admins heard the painting account is empty
        self._painting: set[str] = set()                 # portraits asked for and not finished
        self._tended: dict[str, float] = {}              # when each server's portraits were last looked at
        self._tidied: set[str] = set()                   # servers whose lost paintings were given back since the start
        self.heartbeat = Heartbeat(settings.heartbeat_file) if settings.heartbeat_file else None
        self._last_beat_log: float | None = None
        check_model(settings.dm_model)                   # an unpriced model is a startup error
        self.dm = DM(client=client or make_client(settings), srd=srd, store=store, settings=settings,
                     rules=dm_rules(), primer=primer if primer is not None else load_primer(settings.world_primer),
                     clock=clock, rng=self.rng, senpai=self.senpai)

    def _beat(self, now: float) -> None:
        """Touch the heartbeat file on every tick, and log `heartbeat` every few minutes for the CloudWatch alarm."""
        if self.heartbeat is not None:
            try:
                self.heartbeat.beat(now)
            except OSError as e:
                log.warning("Couldn't write the heartbeat file: %s", e)
        if self._last_beat_log is None or now - self._last_beat_log >= HEARTBEAT_EVERY:
            self._last_beat_log = now
            log.info("heartbeat")

    # --- slash commands ------------------------------------------------------------------
    def command(self, server: str, player: str, command: str, /, *, is_admin: bool = False, **args) -> list[Reply]:
        """Run a slash command. `is_admin` comes from the adapter (the member's roles); admin commands check it."""
        handler = getattr(self, f"_cmd_{command}", None)
        if handler is None:
            raise ValueError(f"Unknown command {command}")
        try:
            if command.startswith("admin_"):
                require_admin(is_admin, self.settings)
            out = handler(server, player, **args)
        except (BotError, GiftError, ItemError) as e:
            out = [Reply(str(e), ephemeral=True)]
        # even when it refuses: someone who has a character may have left the server and come back
        if command not in WAKING or not out:
            return out
        ch = self.store.character_of(server, player)
        return [replace(out[0], wakes=True, class_index=ch.class_index if ch else None), *out[1:]]

    def _name(self, server: str, player: str) -> str:
        ch = self.store.character_of(server, player)
        return ch.name if ch else f"<@{player}>"

    def _no_void(self, server: str, player: str) -> None:
        c = load_creation(self.store, server, player)
        if c is not None:
            where = f": <#{c['thread']}>" if c.get("thread") else ""
            raise BotError(f"Your White Void is still open{where}. Finish it, or close it with /reincarnate cancel.")

    def _cmd_pregen(self, server, player, name: str):
        self._no_void(server, player)
        ch, offers = take_pregen(self.srd, self.store, server, player, name, self.rng)
        offered = ", ".join(f"{g.name} (Rank {g.rank})" for g in offers)
        g = next(o for o in offers if o.id == ch.gift_id)
        return _replies(f"✨ {ch.name} wakes in this world. The goddess offered: {offered}.\n"
                        f"🌀 {ch.name} takes {g.name}, Rank {g.rank} ({RANK_WORDS[g.rank]}). See it with /status.",
                        nick=ch.name, class_index=ch.class_index)

    def _cmd_status(self, server, player):
        ch = self.store.character_of(server, player)
        pending = pending_text(self.store, server, player) if ch is None else None
        if pending:
            return [Reply(pending, ephemeral=True)]
        if ch is None:
            fallen = self._last_fallen(server, player)
            if fallen is not None:
                return [Reply(f"✝ {rested_name(fallen.name)} has fallen. Read their story with /journal {fallen.name}, "
                              "or begin again with /reincarnate.", ephemeral=True),
                        *self._sheet(server, fallen, fallen=True, ephemeral=True)]
            raise BotError("You don't have a character yet. Make one with /reincarnate, or take a ready-made one "
                           "with /character pregen.")
        fighter = self._in_the_fight(server, player)
        ch = self._as_it_stands(server, player, ch)
        return self._sheet(server, ch, fallen=ch.dead, fighter=fighter, ephemeral=True,
                           duels=load_profile(self.store, server, ch.name)["duels"])

    def _sheet(self, server: str, ch, *, fallen: bool = False, fighter=None, duels: dict | None = None, **kw) -> list[Reply]:
        """The status card and the words that don't fit on it, or the sheet in text if it can't be drawn."""
        text = render_status(self.srd, ch, fallen=fallen, fighter=fighter, duels=duels)
        try:
            from isekai_dm.present import status_card
            face = portraits.portraits_of(self.store, self.gallery, server, [ch.name]).get(ch.name)
            shown = replace(ch, name=rested_name(ch.name)) if fallen else ch
            png = status_card.status_card(self.srd, shown, face, fallen=fallen, fighter=fighter)
        except Exception:                                # a picture must never cost them their sheet
            log.exception("Couldn't draw a status card on %s", server)
            return _replies(text, code=True, **kw)
        words = status_words(self.srd, ch, duels=duels)
        return [Reply("", image=png, image_name="status.png", alt=text, **kw), *(_replies(words, **kw) if words else [])]

    def _as_it_stands(self, server: str, player: str, ch):
        """The character with the HP and uses they have this moment, their hound's too: a fight saves them at its end.
        A practice fight never does."""
        fight = fight_of(self.store, server, player, self.clock())
        if fight is None or fight.practice:
            return ch
        fighter = fight.enc.combatants[fight.fighters[player]]
        return replace(sync_to_character(fighter), hound=hound_after(fight.enc, fighter))

    # --- the pack ----------------------------------------------------------------------------
    def _cmd_inventory(self, server, player):
        ch = self._as_it_stands(server, player, self._own_character(server, player))
        return _replies(inventory_text(self.srd, ch), ephemeral=True)

    def _cmd_item_look(self, server, player, item: str):
        ch = self._as_it_stands(server, player, self._own_character(server, player))
        thing = inventory.find_item(self.srd, ch, item)
        return self._with_items([Reply(look_text(self.srd, ch, thing), ephemeral=True)], [thing])

    def _cmd_item_wear(self, server, player, item: str):
        return [Reply(inventory.wear(self.srd, self.store, server, player, item), ephemeral=True)]

    def _cmd_item_remove(self, server, player, item: str):
        return [Reply(inventory.remove(self.srd, self.store, server, player, item), ephemeral=True)]

    def _cmd_item_attune(self, server, player, item: str):
        return [Reply(inventory.attune(self.srd, self.store, server, player, item), ephemeral=True)]

    def _cmd_item_give(self, server, player, item: str, to: str):
        return self._tell_party(server, player, inventory.give(self.srd, self.store, server, player, item, to))

    def _cmd_item_pay(self, server, player, amount: str, to: str):
        return self._tell_party(server, player, inventory.pay(self.srd, self.store, server, player, amount, to))

    def _cmd_item_use(self, server, player, item: str, target: str | None = None, square: str | None = None,
                      amount: int | None = None):
        """In a fight, a step in the plan; outside one, now."""
        if fight_of(self.store, server, player, self.clock()) is not None:
            return self._add_step(server, player, {"kind": "use", "item": item, "target": target, "square": square,
                                                   "amount": amount})
        done = inventory.use(self.srd, self.store, server, player, item, target, self.rng)
        return self._tell_party(server, player, done)

    def _cmd_shop(self, server, player):
        return [Reply(shops.window(self.srd, self.store, server, player), ephemeral=True)]

    def _cmd_buy(self, server, player, item: str, amount: int = 1):
        return self._tell_party(server, player, shops.buy(self.srd, self.store, server, player, item, amount))

    def _cmd_sell(self, server, player, item: str, amount: int = 1):
        return self._tell_party(server, player, shops.sell(self.srd, self.store, server, player, item, amount))

    def _tell_party(self, server: str, player: str, done: inventory.Done) -> list[Reply]:
        """What happened, in the thread and for the DM to know; without a thread, only to the player."""
        party = playing_with(self.store, server, player)
        if party is None or not party.get("thread"):
            return [Reply(done.line, ephemeral=True)]
        self.store.append_log(server, party["name"], self.clock(), "note", "bot", done.note or done.line)
        return [Reply("✅ Done.", ephemeral=True), Reply(done.line, channel=party["thread"])]

    def shop_choices(self, server: str, player: str, typed: str) -> list[str]:
        """The names Discord suggests for /buy: what the open shop sells, its magic goods first, at most 25."""
        return [n for n in shops.shop_names(self.srd, self.store, server, player) if fold(typed) in fold(n)][:25]

    def item_choices(self, server: str, player: str, typed: str) -> list[str]:
        """The names Discord suggests while a player types an item: what their character carries, at most 25."""
        ch = self.store.character_of(server, player)
        if ch is None:
            return []
        names = dict.fromkeys(item_name(self.srd, i) for i in items_of(self.srd, ch))
        return [n for n in names if fold(typed) in fold(n)][:25]

    def _cmd_hound(self, server, player, name: str | None = None, action: str | None = None):
        """The player's hound: how it is, a new name, or bringing it back."""
        ch = self._own_character(server, player)
        if action is None and name is None:
            return _replies(hound_text(self._as_it_stands(server, player, ch)), ephemeral=True)
        if ch.hound is None:
            hound_text(ch)                              # says who gets one
        party = playing_with(self.store, server, player)
        busy = fighting(self.store, server, player) or (
            party is not None and self.store.load_fight(server, party["name"]) is not None)
        if action is None:
            if busy:
                raise BotError(HOUND_IN_A_FIGHT)
            new = checked_name(self.srd, self.store, server, player, name)
            self.store.update_character(server, player, lambda now: replace(now, hound={**now.hound, "name": new}))
            return [Reply(f"✅ Your hound answers to {new} now.", ephemeral=True)]
        if name is not None or action != "revive":
            raise BotError("One thing at a time: /hound name:<name>, or /hound action:revive.")
        if busy:
            raise BotError(f"Not during a fight: it takes a minute to bring {ch.hound['name']} back.")
        after, said = bring_back(self.srd, ch)
        self.store.update_character(server, player, lambda now: merged(ch, after, now))
        if party is None or not party.get("thread"):
            return [Reply(said, ephemeral=True)]
        self.store.append_log(server, party["name"], self.clock(), "note", "bot", said)
        return [Reply(f"{after.hound['name']} is back at your side.", ephemeral=True), Reply(said, channel=party["thread"])]

    def _in_the_fight(self, server: str, player: str):
        """The player's combatant in the fight they are in, or None."""
        fight = fight_of(self.store, server, player, self.clock())
        if fight is None:
            return None
        return fight.enc.combatants[fight.fighters[player]]

    def _last_fallen(self, server: str, player: str):
        """The player's most recent character to die (not retire), if any."""
        died = [(load_profile(self.store, server, c.name).get("died"), c) for c in self.store.fallen_of(server, player)]
        died = [(d["at"], c) for d, c in died if d]
        return max(died, key=lambda x: x[0])[1] if died else None

    def _cmd_sibling(self, server, player, name: str, of: str):
        self._no_void(server, player)
        request = claim_sibling(self.store, self.srd, server, player, name, of)
        return [Reply(pending_text(self.store, server, player), ephemeral=True),
                Reply(request_text(request), admin=True, buttons=claim_buttons(server, request["id"]))]

    def _cmd_withdraw(self, server, player):
        request = withdraw_claim(self.store, server, player)
        out = [Reply("Your claim is withdrawn. Take three offers with /character pregen.", ephemeral=True)]
        if request.get("message"):
            out.append(Reply(f"{request_text(request)}\n↩️ Withdrawn by the player.", admin=True,
                             message_id=request["message"]))
        return out

    def _cmd_party_create(self, server, player, name: str):
        party = create_party(self.store, server, player, name)
        return [Reply(f"🏮 Party {party['name']} created, led by {self._name(server, player)}. "
                      "Invite others with /party invite.", thread=party["name"])]

    # --- the White Void ------------------------------------------------------------------------
    def _cmd_reincarnate(self, server, player, display: str = ""):
        try:
            open_void(self.store, server, player, self.clock())
        except VoidOpen as e:
            return [Reply(str(e), ephemeral=True)]
        return [Reply("✨ The White Void opens for you.", ephemeral=True,
                      private_thread=f"✨ The White Void · {display or 'traveler'}"[:100], for_player=player)]

    def void_thread_created(self, server: str, player: str, thread_id: str) -> list[Reply]:
        """The adapter made the private thread: remember it and post the first step there."""
        c = set_void_thread(self.store, server, player, thread_id)
        return self._void_posts(server, player, c)

    def void_abandoned(self, server: str, player: str) -> None:
        """The adapter couldn't make the thread: close the creation, so /reincarnate can try again."""
        if load_creation(self.store, server, player) is not None:
            cancel(self.store, server, player)

    def _cmd_reincarnate_cancel(self, server, player):
        c = cancel(self.store, server, player)
        out = [Reply("Your White Void is closed. The Gifts you were offered return to the world.", ephemeral=True)]
        if c.get("thread"):
            out.append(Reply("The White Void fades.", channel=c["thread"], archive=True))
        return out

    def _void_buttons(self, server: str, player: str, c: dict, sc) -> tuple[Button, ...]:
        return tuple(Button(b.label[:80], f"isekai:void:{server}:{player}:{c['step']}:{b.value}", b.style, b.disabled)
                     for b in sc.buttons)

    def _void_posts(self, server: str, player: str, c: dict, lead: str = "") -> list[Reply]:
        """The current step's message(s) in the void thread; buttons ride on the last part."""
        sc = screen(self.srd, c)
        out = _replies(lead, channel=c["thread"]) if lead else []    # its own message, so edits of the step keep it
        if not sc.text:
            return out
        parts = split_message(sc.text)
        buttons = self._void_buttons(server, player, c, sc)
        return out + [Reply(part, channel=c["thread"], buttons=buttons if i == len(parts) - 1 else ())
                      for i, part in enumerate(parts)]

    def _void_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        try:
            _prefix, _kind, target, owner, step, value = custom_id.split(":", 5)
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target != server:
            return [Reply("That button belongs to another server.", ephemeral=True)]
        if owner != player:
            return [Reply("This isn't your White Void.", ephemeral=True)]
        before = load_creation(self.store, server, player)
        try:
            c = press(self.srd, self.store, server, player, step, value, self.rng)
        except (BotError, GiftError) as e:
            return [Reply(str(e), ephemeral=True)]
        if c["step"] == step:                            # a toggle, a swap or a redraft: edit in place
            sc = screen(self.srd, c)
            return [Reply(split_message(sc.text)[-1], edit=True, buttons=self._void_buttons(server, player, c, sc))]
        old = screen(self.srd, before)
        if value == "back":
            return [Reply(f"{split_message(old.text)[-1]}\n\n↩️ You went back.", edit=True),
                    *self._void_posts(server, player, c)]
        label = next((b.label for b in old.buttons if b.value == value), value)
        out = [Reply(f"{split_message(old.text)[-1]}\n\n✔️ {label}", edit=True)]
        return out + self._void_next(server, player, step, c)

    def _void_next(self, server: str, player: str, step: str, c: dict) -> list[Reply]:
        """What the goddess says after a step is done; after the last one, the arrival in Aetheris."""
        lead = chosen_text(self.srd, step, c)
        if c["step"] != "status":
            return self._void_posts(server, player, c, lead=lead)
        try:
            ch = finish(self.srd, self.store, server, player)
        except (BotError, GiftError) as e:
            return _replies(f"{e} Start over with /reincarnate cancel, then /reincarnate.", channel=c["thread"])
        out = _replies(lead, channel=c["thread"]) if lead else []
        out += self._sheet(server, ch, channel=c["thread"])
        out += _replies(status_tour(self.srd, ch), channel=c["thread"])
        out += _replies(arrival_text(ch), channel=c["thread"], nick=ch.name, class_index=ch.class_index)
        painting = self.painter and load_profile(self.store, server, ch.name)["appearance"].strip()
        if painting:
            out.append(self._offer(server, player, ch.name, thread=c["thread"]))
        if tutorial.undecided(self.store, server, player):        # its thread stays open for the answer
            key = f"isekai:solo:{server}:{player}"
            return [*out, Reply(tutorial.HOW_TO_BEGIN, channel=c["thread"], buttons=(
                Button("Start on my own", f"{key}:alone:{c['thread']}", "success"),
                Button("Find a party", f"{key}:party:{c['thread']}")))]
        return out if painting else [*out[:-1], replace(out[-1], archive=True)]

    # --- portraits (Plan 16) ----------------------------------------------------------------------
    def _offer(self, server: str, player: str, name: str, thread: str = "") -> Reply:
        """Whether to be painted: the full notice until the player agrees once. `thread` is their White Void's, which
        stays open for the answer."""
        agreed = self.store.load_player(server, player)["agreed"]
        key = f"isekai:art:{server}"
        buttons = [Button("Paint me", f"{key}:paint:{player}:{thread}", "success")]
        if thread or not agreed:
            buttons.append(Button("Not now", f"{key}:later:{player}:{thread}"))
        text = portraits.READY.format(name=name) if agreed else portraits.OFFER
        return Reply(text + self._unasked(server, name), ephemeral=not thread,
                     channel=thread or None, buttons=tuple(buttons))

    def _unasked(self, server: str, name: str) -> str:
        """For a character made before the White Void asked: worth knowing before a painting is spent."""
        return "" if load_profile(self.store, server, name)["gender"] else portraits.NO_GENDER

    def _portrait_reply(self, server: str, player: str, name: str) -> Reply:
        """The character's portrait, for its player alone: with the rerolls left, or a new one to choose about."""
        from isekai_dm.present.pixels import enlarge, side_by_side
        portrait, now = load_profile(self.store, server, name)["portrait"], self.clock()
        portraits.touch(self.store, server, name, now)
        kept = self.gallery.load(server, portrait["kept"])
        key, image, text = f"isekai:art:{server}", enlarge(kept) if kept else None, "🎨 Your portrait."
        if not kept:
            text = "🎨 Your portrait is safe, but it can't be fetched just now. Try again in a while."
        if portrait["new"]:
            new = self.gallery.load(server, portrait["new"])
            if kept and new:
                image, text = side_by_side(kept, new), "🎨 The old one is on the left, the new one on the right."
            return Reply(text, ephemeral=True, image=image, image_name="portrait.png", buttons=(
                Button("Keep the new one", f"{key}:new:{player}:{portrait['new']}", "success"),
                Button("Keep the old one", f"{key}:old:{player}:{portrait['new']}")))
        if self.painter is None:
            return Reply(text, ephemeral=True, image=image, image_name="portrait.png")
        record = self.store.load_player(server, player)
        left = portraits.rerolls_left(record, now)
        if not left:
            text += f" Your next reroll comes <t:{int(portraits.next_reroll(record))}:D>."
        buttons = (Button(f"Reroll ({left} left)", f"{key}:reroll:{player}:{portrait['kept']}"),) if left else ()
        text += self._unasked(server, name) if left else ""
        return Reply(text, ephemeral=True, image=image, image_name="portrait.png", buttons=buttons)

    def _cmd_portrait(self, server, player, describe: str | None = None, gender: str | None = None,
                      share: bool = False):
        ch = self._own_character(server, player)
        if describe is not None:
            portraits.set_look(self.store, server, ch.name, describe)
        if gender is not None:
            portraits.set_gender(self.store, server, ch.name, gender)
        portrait = load_profile(self.store, server, ch.name)["portrait"]
        if share:
            return self._share_portrait(server, player, ch.name)
        saved = [Reply("🎨 Kept. The artist paints from this next time.", ephemeral=True)] if describe or gender else []
        if portrait:
            return saved + [self._portrait_reply(server, player, ch.name)]
        from isekai_dm.present.pixels import enlarge
        profile = load_profile(self.store, server, ch.name)
        face = portraits.ready_face(ch.name, profile)
        shown = {"image": enlarge(face), "image_name": "portrait.png"} if face else {}
        text = (portraits.NO_ARTIST if self.painter is None
                else portraits.AT_WORK if self.store.load_player(server, player)["painting"]
                else portraits.NO_LOOK if not profile["appearance"].strip() else "")
        if text:
            return saved + [Reply("🎨 Your portrait." if face and self.painter is None else text, ephemeral=True, **shown)]
        return saved + [replace(self._offer(server, player, ch.name), **shown)]

    def _share_portrait(self, server: str, player: str, name: str) -> list[Reply]:
        from isekai_dm.present.pixels import enlarge
        profile, png = load_profile(self.store, server, name), portraits.portrait_of(self.store, self.gallery, server, name)
        if png is None and not profile["portrait"]:
            raise BotError("You have no portrait to share yet. Start with /portrait.")
        party = playing_with(self.store, server, player)
        if party is None or not party.get("thread"):
            raise BotError("You need a party to share it with. Join one first.")
        if png is None:
            raise BotError("Your portrait can't be fetched just now. Try again in a while.")
        portraits.touch(self.store, server, name, self.clock())
        return [Reply(f"🎨 **{name}**", channel=party["thread"], image=enlarge(png), image_name="portrait.png")]

    def _art_press(self, server: str, player: str, custom_id: str, is_admin: bool) -> list[Reply]:
        try:
            _prefix, _kind, target, action, owner, what = custom_id.split(":", 5)
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target != server or (owner != player and action != "forever"):
            return [Reply("That isn't your choice to make.", ephemeral=True)]
        try:
            if action == "forever":
                return self._forever_press(server, what, is_admin)
            if action in ("new", "old"):
                name = portraits.choose(self.store, self.gallery, server, player, what, action == "new")
                return [Reply(f"✔️ You kept the {action} one.", edit=True), self._portrait_reply(server, player, name)]
            if action == "later":
                bye = "You can be painted any time: /portrait."
                return ([Reply("🎨 Not now.", edit=True),
                         Reply(bye, channel=what, archive=self._begun(server, player))] if what
                        else [Reply(f"🎨 {bye}", edit=True)])
            return self._start_painting(server, player, action, what)
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]

    def _start_painting(self, server: str, player: str, action: str, what: str) -> list[Reply]:
        if self.painter is None:
            raise BotError(portraits.NO_ARTIST)
        with self.store.locked():
            portrait = load_profile(self.store, server, self._own_character(server, player).name)["portrait"]
            if (portrait["kept"] if portrait else None) != (what if action == "reroll" else None):
                raise BotError(portraits.OLD_BUTTON)      # so an old button never spends a reroll
            job = portraits.ask(self.store, server, player, self.settings, self.clock())
            self._painting.add(job.id)
            self.store.update_player(server, player, lambda r: r.update(agreed=True))
        if action == "paint" and what:
            job = replace(job, thread=what)
        return [Reply(portraits.AT_WORK, edit=True, job=job)]

    def _purse_alert(self, server: str) -> list[Reply]:
        """Tell the admins the painting account is out of credit: once a day, until a painting works again."""
        now = self.clock()
        if now - self._purse_told.get(server, float("-inf")) < portraits.DAY:
            return []
        self._purse_told[server] = now
        return [Reply(PURSE_ALERT, admin=True, server=server)]

    def paint(self, job: portraits.Job | scenes.SceneJob) -> list[Reply]:
        """Make the painting a press, a command or the DM asked for. Slow (up to two minutes), so it runs in the artist's own thread."""
        if isinstance(job, scenes.SceneJob):
            return self._paint_scene(job)
        where = ({"channel": job.thread, "archive": self._begun(job.server, job.player)} if job.thread
                 else {"ephemeral": True})
        try:
            png = portraits.paint(self.store, self.gallery, self.painter, self.settings, job, self.clock())
        except BotError as e:
            alert = self._purse_alert(job.server) if isinstance(e, portraits.PurseEmpty) else []
            return [Reply(f"{e} See /portrait." if job.thread else str(e), **where), *alert]
        finally:
            self._painting.discard(job.id)
        self._purse_told.pop(job.server, None)
        if job.thread:
            from isekai_dm.present.pixels import enlarge
            return [Reply(f"🎨 **{job.name}**. See it again, share it or try another with /portrait.",
                          image=enlarge(png), image_name="portrait.png", **where)]
        return [self._portrait_reply(job.server, job.player, portraits.holder(self.store, job.server, job.id))]

    def _tend_portraits(self, server: str) -> list[Reply]:
        return [Reply(f"🎨 Nobody has used {name}'s portrait for a long while. It's deleted <t:{int(goes)}:D> unless "
                      "it's used before then.", admin=True, server=server, warned=picture,
                      buttons=(Button("Keep forever", f"isekai:art:{server}:forever:admin:{picture}", "success"),))
                for name, picture, goes in portraits.tend(self.store, self.gallery, server, self.clock())]

    def portrait_warned(self, server: str, picture_id: str) -> None:
        """The adapter posted a warning in the admin channel: its 7 days start now."""
        portraits.warned(self.store, server, picture_id, self.clock())

    def _forever_press(self, server: str, picture_id: str, is_admin: bool) -> list[Reply]:
        require_admin(is_admin, self.settings)
        with self.store.locked():
            key = portraits.holder(self.store, server, picture_id)
            if key is None:
                raise BotError("That portrait is already gone.")
            portraits.keep_forever(self.store, server, key)
        return [Reply(f"🎨 {self.store.display_name(server, key)}'s portrait is kept forever.", edit=True)]

    def _portrait_named(self, server: str, name: str) -> str:
        if not load_profile(self.store, server, name)["portrait"]:
            raise BotError(f"There is no portrait of {name}.")
        return self.store.display_name(server, name)

    def _cmd_admin_portrait_keep(self, server, player, name: str):
        name = self._portrait_named(server, name)
        portraits.keep_forever(self.store, server, name)
        return [Reply(f"🎨 {name}'s portrait is kept forever.", ephemeral=True)]

    def _cmd_admin_portrait_delete(self, server, player, name: str):
        name = self._portrait_named(server, name)
        try:
            portraits.forget(self.store, self.gallery, server, name)
        except GalleryError as e:
            raise BotError(f"{e} Try again in a while.") from None
        return [Reply(f"🎨 {name}'s portrait is deleted. Their next one is free.", ephemeral=True)]

    # --- retiring ---------------------------------------------------------------------------------
    def _cmd_retire(self, server, player):
        ch = self.store.character_of(server, player)
        if ch is None:
            raise BotError("You don't have a character to retire.")
        key = f"isekai:retire:{server}:{player}"
        return [Reply(RETIRE_WARNING.format(name=ch.name), ephemeral=True,
                      buttons=(Button(f"Retire {ch.name}"[:80], f"{key}:yes:{ch.name}"[:100], "danger"),
                               Button("Keep playing", f"{key}:no:{ch.name}"[:100])))]

    def _retire_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        try:
            _prefix, _kind, target, owner, choice, name = custom_id.split(":", 5)
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target != server or owner != player:
            return [Reply("That isn't your choice to make.", ephemeral=True)]
        if choice != "yes":
            return [Reply(f"{name} keeps going.", edit=True)]
        waited = self._waited_for(server, [player])
        try:
            text = retire(self.store, server, player, name, self.clock())
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]
        return [Reply(text, edit=True), *(self._quest_post(server, q) for q in waited)]

    def _waited_for(self, server: str, players: list[str]) -> list[dict]:
        """The open quests these players wait for: their posts change when the players are gone."""
        ids = {g["quest"] for p in players for find in (quest_group, raid_seat) if (g := find(self.store, server, p))}
        return [q for i in sorted(ids) if (q := self.store.load_quest(server, i))["status"] == "open"]

    def _void_message(self, server: str, player: str, c: dict, text: str) -> list[Reply]:
        """At a typed step a message is the answer; at any other step it's a question for the goddess."""
        step = c["step"]
        if step in TYPED:
            try:
                c = answer(self.store, server, player, text)
            except BotError as e:
                return [Reply(str(e), channel=c["thread"])]
            kept = ("Kept. The artist can paint you from this." if self.painter
                    else "Kept. When portraits arrive, the artist will draw from this.")
            lead = kept if step == "appearance" else ""
            return self._void_posts(server, player, c, lead=lead)
        if not ask(self.store, server, player, text):
            return [Reply(NO_MORE_QUESTIONS, channel=c["thread"])]
        return []

    def _void_turn(self, turn: Turn) -> list[Reply]:
        """Answer the player's questions (and, from Task 6, draft the backstory). Runs on the worker thread."""
        c = load_creation(self.store, turn.server, turn.void)
        if c is None:
            return []
        out = []
        step_text = screen(self.srd, c).text
        for question in turn.lines:
            request = question_request(model=self.settings.helper_model, step_text=step_text, question=question)
            try:
                result = self.dm.helper(turn.server, request, f"void question {turn.void}")
            except DMClientError:
                out += _replies(LOST, channel=turn.thread)
                continue
            out += _replies(f"✨ {result.text}" if result is not None else SILENT, channel=turn.thread)
        if turn.draft:
            out += self._draft(turn.server, turn.void, c)
        return out

    def _draft(self, server: str, player: str, c: dict) -> list[Reply]:
        """Draft the backstory, goal and unfinished thing. A failure is retried once on the next tick; then, like
        offline or over the cap, the answers become the backstory."""
        request = draft_request(model=self.settings.helper_model, answers=c["answers"], cls=c["class"],
                                background=c["background"], species=c["species"])
        lead = ""
        try:
            result = self.dm.helper(server, request, f"void draft {player}")
            draft = validate_draft(result.json()) if result is not None else None
        except (DMClientError, DraftError):
            c["draft_tries"] = c.get("draft_tries", 0) + 1
            if c["draft_tries"] < DRAFT_TRIES:
                self.store.save_creation(server, player, c)
                return []
            draft = None
        if draft is None:
            draft, lead = offline_draft(c["answers"]), NO_PEN
        c = set_draft(self.store, server, player, draft)
        return self._void_posts(server, player, c, lead=lead)

    def thread_created(self, server: str, party_name: str, thread_id: str) -> list[Reply]:
        """A party's thread is there. If it's for the tutorial of one player, their first session begins in it."""
        set_thread(self.store, server, party_name, thread_id)
        asked = self._beginning.pop((server, party_name), None)
        if asked is None:
            return []
        player, void, _when = asked
        out = _replies(tutorial.HOW_TO.format(who=f"<@{player}>"), channel=thread_id)
        out += [replace(r, channel=thread_id, ephemeral=False) for r in self.command(server, player, "session_start")]
        if void:
            out.append(Reply(f"🧭 Your story begins in <#{thread_id}>.", channel=void, archive=True))
        return out

    # --- the tutorial for one ------------------------------------------------------------------
    def _begun(self, server: str, player: str) -> bool:
        """The White Void has nothing left to ask them: how to begin is settled."""
        return not tutorial.undecided(self.store, server, player)

    def _cmd_tutorial(self, server, player, void: str = ""):
        now = self.clock()
        with self.store.locked():
            party = tutorial.party_for(self.store, server, player)
            if not party.get("thread"):
                key = (server, party["name"])
                if key in self._beginning and now - self._beginning[key][2] < tutorial.OPENING:
                    raise BotError(tutorial.OPENING_NOW)
                self._beginning[key] = (player, void, now)
                return [Reply("🧭 Your story is opening. I'll call you there.", ephemeral=True, thread=party["name"])]
        first, *rest = self._cmd_session_start(server, player)
        out = [replace(first, text=f"{first.text}\n➡️ {tutorial.place(party)}"), *rest]
        if void:
            out.append(Reply(f"🧭 Your story goes on in {tutorial.place(party)}.", channel=void, archive=True))
        return out

    def _solo_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        """How a new character begins: alone, or by finding a party."""
        try:
            _prefix, _kind, target, owner, choice, void = custom_id.split(":", 5)
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target != server or owner != player:
            return [Reply("That isn't your choice to make.", ephemeral=True)]
        if choice == "party":
            return [Reply("✔️ Find a party", edit=True),
                    Reply(tutorial.FIND_A_PARTY.format(finder=self.settings.party_finder_channel), channel=void,
                          archive=True)]
        try:
            return [Reply("✔️ Start on my own", edit=True), *self._cmd_tutorial(server, player, void)]
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]

    def _cmd_party_invite(self, server, player, invitee: str):
        party = invite(self.store, server, player, invitee)
        return _replies(f"✉️ {self._name(server, player)} invites <@{invitee}> to {party['name']}. "
                        f"Accept with /party join {party['name']}.")

    def _cmd_party_join(self, server, player, name: str):
        party = join(self.store, server, player, name)
        return _replies(f"🏮 {self._name(server, player)} joins {party['name']}.")

    def _cmd_party_leave(self, server, player):
        with self.store.locked():
            party = party_of(self.store, server, player)
            if party is not None:
                step_out(self.store, server, player, party["name"], self.clock())
            _party, note = leave(self.store, server, player)
        return _replies(note)

    def _cmd_party_roster(self, server, player):
        party = party_of(self.store, server, player)
        if party is None:
            raise BotError("You're not in a party.")
        return _replies("\n".join(roster_lines(self.store, server, party)))

    def _cmd_here(self, server, player):
        party = here(self.store, server, player, self.clock())
        n = len(party["members"])
        return _replies(f"🙋 {self._name(server, player)} is here ({present_count(self.store, server, party, self.clock())}"
                        f" of {n}; a session needs {quorum_needed(n)}).")

    def _cmd_session_start(self, server, player):
        session = start_session(self.store, server, player, self.clock())
        party = party_of(self.store, server, player)
        present = member_names(self.store, server, {"members": session["players"]})
        names = ", ".join(present)
        for name in present:
            portraits.touch(self.store, server, name, self.clock())
        if party.get("thread"):
            self._openings.append(Turn(server, party["name"], party["thread"], opening=True))
        fight = load_fight(self.store, server, party["name"], self.clock())
        if fight is not None:                         # the fight resumes, with a fresh deadline
            fight.announced = fight.reminded = False
            fight.deadline = self.clock() + ROUND_SECONDS
            save_fight(self.store, server, fight)
            self.store.append_log(server, party["name"], self.clock(), "note", "bot",
                                  f"A fight is still on: round {fight.round} resumes now. Open the scene mid-fight.")
        rested = rest_between_sessions(self.store, server, party["name"], self.rng)
        owed = pay_owed(self.srd, self.store, server, party["members"], self.rng, self._prizes) if fight is None else []
        news = look_after(self.store, server, party["name"], self.senpai)
        owed = news + owed
        if owed and party.get("thread"):
            self.store.append_log(server, party["name"], self.clock(), "note", "bot", " ".join(owed))
        out = _replies("\n".join([(f"⚔️ Session started for {party['name']} with {names}. Post in the party thread; "
                                    "the DM opens the scene there."), *rested,
                                   *([] if party.get("thread") else owed)]))
        if owed and party.get("thread"):
            out += _replies("\n".join(owed), channel=party["thread"])
        out = self._with_prizes(out)
        return self._with_face(out, self.store.load_party(server, party["name"])) if news else out

    def _cmd_session_end(self, server, player):
        text = end_session(self.store, server, player, self.clock())
        party = party_of(self.store, server, player)
        if party.get("thread"):
            self.batcher.drop(party["thread"])
        return _replies(f"🌙 {text}")

    def _cmd_credits(self, server, player):
        return _replies(CREDITS)

    # --- admin -------------------------------------------------------------------------------
    def _cmd_admin_gift_off(self, server, player, name: str):
        return [Reply(gift_switch(self.store, server, name, on=False), ephemeral=True)]

    def _cmd_admin_gift_on(self, server, player, name: str):
        return [Reply(gift_switch(self.store, server, name, on=True), ephemeral=True)]

    def _cmd_admin_gifts(self, server, player):
        return _replies(switched_off_text(self.store, server), ephemeral=True)

    def _cmd_admin_lore_add(self, server, player, kind: str, name: str, text: str):
        entry = admin_add(self.store, server, player, kind, name, text, self.clock())
        return [Reply(f"📜 Added {entry['name']} ({entry['kind']}).", ephemeral=True)]

    def _cmd_admin_lore_edit(self, server, player, name: str, text: str):
        entry = admin_edit(self.store, server, player, name, text, self.clock())
        return [Reply(f"✏️ {entry['name']} now reads: {entry['text']}", ephemeral=True)]

    def _cmd_admin_lore_remove(self, server, player, name: str):
        entry = admin_remove(self.store, server, name)
        return [Reply(f"🗑️ Removed {entry['name']}.", ephemeral=True)]

    def _cmd_admin_lore_show(self, server, player, name: str):
        e = find_entry(self.store, server, name)
        return _replies(f"{e['name']} ({e['kind']}, from {e['source']})\n{e['text']}", ephemeral=True)

    def _cmd_admin_lore_list(self, server, player, kind: str | None = None):
        entries = self.store.entries(server)
        if kind:
            kind = kind.strip().lower()
            if kind not in KINDS:
                raise LoreError(f"Kind must be one of: {', '.join(KINDS)}.")
            entries = [e for e in entries if e["kind"] == kind]
        if not entries:
            return [Reply("The world bible is empty. Sessions add to it when they end." if not kind
                          else f"No {HEADINGS[kind].lower()} in the world bible yet.", ephemeral=True)]
        lines = [f"📚 World bible · {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}"]
        for k in KINDS:
            group = [e for e in entries if e["kind"] == k]
            if group:
                lines += [HEADINGS[k], *(f"- {e['name']}: {e['text']}" for e in group)]
        return _replies("\n".join(lines), ephemeral=True)

    def _own_character(self, server, player):
        ch = self.store.character_of(server, player)
        if ch is None:
            raise BotError("You don't have a character yet. Make one with /reincarnate, or take a ready-made one "
                           "with /character pregen.")
        return ch

    def _cmd_tips(self, server, player, setting: str):
        ch = self._own_character(server, player)
        on = setting.strip().lower() == "on"
        set_tips(self.store, server, ch.name, on)
        return [Reply("💡 Tips are on. The bot explains each roll the first time it comes up in a session." if on
                      else "💡 Tips are off. You'll still get one tip the first time you meet a rule you've never seen.",
                      ephemeral=True)]

    def _cmd_lessons(self, server, player, name: str | None = None):
        if name:
            found = self.store.character_named(server, name)
            if found is None:
                raise BotError(f"There's no character called {name.strip()} on this server.")
            ch = found[1]
        else:
            ch = self._own_character(server, player)
        learned = set(load_profile(self.store, server, ch.name)["learned"])
        lines = [f"LESSONS ─ {ch.name}", ""]
        for x in lessons_for(self.srd, ch):
            mark = "✅" if x.key in learned else "⬜"
            later = " · comes with rests" if x.key == "resting" else " · comes with fights"
            lines.append(f"{mark} {x.label}" + ("" if x.teachable or x.key in learned else later))
        return _replies("\n".join(lines), ephemeral=True, code=True)

    def _cmd_pick(self, server, player, choice: str | None = None, value: str | None = None):
        """This level's picks, one choice's options, or a changed pick. Only the player sees it."""
        self._own_character(server, player)
        if not choice:
            if value:
                raise BotError("Say which choice that is for: /character pick shows them.")
            return _replies(picks_text(self.srd, self.store, server, player), ephemeral=True)
        try:
            if not value:
                return _replies(options_text(self.srd, self.store, server, player, choice), ephemeral=True)
            _after, lines = change_pick(self.srd, self.store, server, player, choice, value)
        except CreationError as e:
            raise BotError(str(e)) from e
        return [Reply("✅ " + "\n".join(lines) + "\nSee it on your sheet: /status", ephemeral=True)]

    def pick_choices(self, server: str, player: str, typed: str) -> list[str]:
        """The choices Discord suggests while a player types /character pick."""
        return [c for c in pick_choices(self.srd, self.store, server, player) if typed.strip().lower() in c][:25]

    def _cmd_story(self, server, player, backstory: str | None = None, goal: str | None = None,
                   unfinished: str | None = None):
        ch = self._own_character(server, player)
        out = []
        if any(v is not None for v in (backstory, goal, unfinished)):
            set_threads(self.store, server, ch.name, backstory=backstory, goal=goal, unfinished=unfinished)
            out.append(Reply("🧵 Saved. The DM reads these every turn.", ephemeral=True))
        p = load_profile(self.store, server, ch.name)
        threads = "\n\n".join(f"{label}: {p[k] or '(not written yet)'}" for label, k in
                               (("Old life", "backstory"), ("Goal", "goal"), ("Unfinished", "unfinished")))
        if p["leads"]:
            threads += "\n\nFrom your quests:\n" + "\n".join(f"· {line}" for line in lead_lines(p))
        return out + _replies(f"STORY THREADS ─ {ch.name}\n\n{threads}", ephemeral=True, code=True)

    def _cmd_journal(self, server, player, name: str | None = None):
        if name:
            found = self.store.character_named(server, name) or self.store.fallen_named(server, name)
            if found is None:
                raise BotError(f"There's no character called {name.strip()} on this server.")
            ch = found[1]
        else:
            ch = self.store.character_of(server, player)
            if ch is None:
                raise BotError("You don't have a character yet. Make one with /reincarnate, or take a ready-made one "
                           "with /character pregen.")
        journal = self.store.load_journal(server, ch.name)
        died = load_profile(self.store, server, ch.name).get("died")
        end = f"\n\n✝ Fell in battle: {died['reason']}" if died else ""
        if not journal:
            return [Reply(f"{ch.name}'s story hasn't been written yet. It begins when a session ends.{end}",
                          ephemeral=True)]
        n = journal.get("sessions", 0)
        return _replies(f"STORY ─ {ch.name} · {n} session{'s' if n != 1 else ''}\n\n{journal['text']}{end}",
                        ephemeral=True, code=True)

    def _cmd_admin_spend(self, server, player):
        now = self.clock()
        month = datetime.fromtimestamp(now, UTC).strftime("%B %Y")
        return [Reply(f"📅 {month} · {spend_text(self.store, server, self.settings, now)}", ephemeral=True)]

    def _cmd_admin_claims(self, server, player):
        open_ = [r for r in self.store.requests(server) if r["status"] == "pending"]
        if not open_:
            return [Reply("No open claims.", ephemeral=True)]
        return [Reply(request_text(r), ephemeral=True, buttons=claim_buttons(server, r["id"])) for r in open_]

    def request_posted(self, server: str, request_id: str, message_id: str) -> None:
        """The adapter posted a request in the admin channel: remember the message, to update it when settled."""
        request = self.store.load_request(server, request_id)
        if request is not None:
            request["message"] = message_id
            self.store.save_request(server, request)

    # --- buttons -----------------------------------------------------------------------------
    def button(self, server: str, player: str, custom_id: str, *, is_admin: bool = False,
               display: str = "") -> list[Reply]:
        """An Approve or Deny press in the admin channel, or a choice in a White Void. Admin rights and the request's
        state are checked on every press, so a decision is applied once."""
        if custom_id.startswith("isekai:void:"):
            return self._void_press(server, player, custom_id)
        if custom_id.startswith("isekai:welcome:"):
            if custom_id.split(":")[2] != server:
                return [Reply("That button belongs to another server.", ephemeral=True)]
            return self.command(server, player, "reincarnate", display=display)
        if custom_id.startswith("isekai:ticket:"):
            return self._ticket_press(server, player, custom_id, is_admin)
        if custom_id.startswith("isekai:retire:"):
            return self._retire_press(server, player, custom_id)
        if custom_id.startswith("isekai:fight:"):
            return self._fight_press(server, player, custom_id)
        if custom_id.startswith("isekai:act:"):
            return self._act_press(server, player, custom_id)
        if custom_id.startswith("isekai:tourney:"):
            return self._tourney_press(server, player, custom_id)
        if custom_id.startswith("isekai:duel:"):
            return self._duel_press(server, player, custom_id)
        if custom_id.startswith("isekai:quest:"):
            return self._quest_press(server, player, custom_id)
        if custom_id.startswith("isekai:solo:"):
            return self._solo_press(server, player, custom_id)
        if custom_id.startswith("isekai:art:"):
            return self._art_press(server, player, custom_id, is_admin)
        try:
            _prefix, action, target_server, request_id = custom_id.split(":", 3)
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target_server != server:
            return [Reply("That request belongs to another server.", ephemeral=True)]
        try:
            require_admin(is_admin, self.settings)
            request = self.store.load_request(server, request_id)
            if request is None:
                raise BotError("That request no longer exists.")
            if request["status"] != "pending":
                settled = outcome_text(request)
                what = "request" if request["kind"] == "pvp" else "claim"
                return [Reply(f"{request_text(request)}\n{settled}", edit=True),
                        Reply(f"That {what} was already settled: {settled[2:].strip()}", ephemeral=True)]
            if request["kind"] == "pvp":
                return self._decide_duel(server, player, request, action == "approve")
            dm = decide(self.store, self.srd, server, player, request, approve=(action == "approve"))
        except (BotError, GiftError) as e:
            return [Reply(str(e), ephemeral=True)]
        return [Reply(f"{request_text(request)}\n{outcome_text(request)}", edit=True), Reply(dm, dm=request["player"])]

    # --- tickets (Plan 17b) --------------------------------------------------------------------
    def _cmd_ticket_open(self, server, player, kind: str):
        tickets.may_open(self.store, server, player, kind, self.clock())      # before they write it, not after
        return [Reply("", ephemeral=True, form=kind)]

    def ticket_sent(self, server: str, player: str, kind: str) -> list[Reply]:
        """The player sent the form. The adapter keeps what they wrote, and puts it in the thread itself."""
        try:
            ticket = tickets.open_ticket(self.store, server, player, kind, self.clock())
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]
        return [Reply("", ephemeral=True, private_thread=tickets.title(ticket), for_player=player, ticket=ticket["id"])]

    def ticket_thread_created(self, server: str, ticket_id: str, thread_id: str) -> list[Reply]:
        """The ticket is open: what to say in its thread, and to the admins. Empty if it was given up on meanwhile."""
        ticket = tickets.ticket_thread_created(self.store, server, ticket_id, thread_id)
        if ticket is None:
            return []
        close = Button("Close", f"isekai:ticket:{server}:close:{ticket_id}", "danger")
        return [Reply(tickets.greeting(ticket), channel=thread_id, buttons=(close,)),
                Reply(tickets.notice(ticket), admin=True, server=server, ticket=ticket_id)]

    def ticket_abandoned(self, server: str, ticket_id: str) -> None:
        tickets.ticket_abandoned(self.store, server, ticket_id)

    def ticket_noticed(self, server: str, ticket_id: str, message_id: str) -> None:
        tickets.ticket_noticed(self.store, server, ticket_id, message_id)

    def _close_ticket(self, server: str, player: str, ticket_id: str, is_admin: bool, here: bool) -> list[Reply]:
        said = f"🔒 <@{player}> closed this ticket."
        try:
            ticket = tickets.close_ticket(self.store, server, ticket_id, player, is_admin, self.clock())
            answer = Reply(said) if here else Reply(f"Ticket {ticket_id} is closed.", ephemeral=True)
        except tickets.AlreadyClosed as e:          # Discord may have failed half-way last time: do the rest again
            ticket, answer, said = self.store.load_ticket(server, ticket_id), Reply(str(e), ephemeral=True), ""
        return [answer, Reply("" if here else said, lock=ticket["thread"]), *self._ticket_notice(server, ticket)]

    def _ticket_notice(self, server: str, ticket: dict) -> list[Reply]:
        """The admins' line, brought up to date."""
        return [Reply(tickets.notice(ticket), admin=True, server=server, message_id=ticket["notice"])] if ticket["notice"] else []

    def thread_deleted(self, server: str, thread_id: str) -> list[Reply]:
        """Someone deleted a thread. If it was a ticket's, the ticket is closed."""
        ticket = tickets.thread_deleted(self.store, server, thread_id, self.clock())
        return self._ticket_notice(server, ticket) if ticket else []

    def _ticket_press(self, server: str, player: str, custom_id: str, is_admin: bool) -> list[Reply]:
        try:
            _prefix, _kind, target, action, value = custom_id.split(":")
        except ValueError:
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        if target != server:
            return [Reply("That button belongs to another server.", ephemeral=True)]
        if action == "open":
            return self.command(server, player, "ticket_open", kind=value)
        try:
            closed = self._close_ticket(server, player, value, is_admin, here=True)
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]
        return [Reply(tickets.greeting(self.store.load_ticket(server, value)), edit=True), *closed]

    def _cmd_ticket_close(self, server, player, thread: str, number: int | None = None, admin: bool = False):
        """In the ticket's thread; or by number from anywhere, for one whose thread was deleted."""
        here = tickets.in_thread(self.store, server, thread)
        if number is None and here is None:
            raise BotError("Use this in the ticket's thread, or give the ticket's number.")
        ticket_id = here["id"] if number is None else str(number)
        return self._close_ticket(server, player, ticket_id, admin, here=here is not None and here["id"] == ticket_id)

    def _cmd_admin_tickets(self, server, player):
        now_open = tickets.open_tickets(self.store, server)
        if not now_open:
            return [Reply("No open tickets.", ephemeral=True)]
        lines = [f"{tickets.notice(t)} Opened <t:{int(t['opened'])}:R>." for t in now_open]
        return _replies("\n".join(lines), ephemeral=True)

    # --- party chat --------------------------------------------------------------------------
    def outsider(self, server: str, player: str, thread_id: str) -> bool:
        """Whether this is an adventure's thread and they're not in it: they may read along, not type. Those who fell in
        it may still say goodbye. A duel has no party, so its crowd can cheer."""
        party = party_by_thread(self.store, server, thread_id)
        return party is not None and player not in (*party["members"], *party.get("fallen", ()))

    def message(self, server: str, player: str, thread_id: str, text: str) -> list[Reply]:
        """A message in a channel the bot can read. Saved and batched in a party thread with a session; else ignored.
        Never answers directly: the batch reply comes from tick()."""
        creation = by_thread(self.store, server, thread_id)
        if creation is not None:
            return self._void_message(server, player, creation, text) if creation["player"] == player else []
        mine = next((d for d in self.store.duels(server) if d.get("foe") and d["thread"] == thread_id), None)
        if mine is not None:                         # a practice fight: what its player types is their turn
            if player in mine["players"] and mine["status"] == "on" and not text.lstrip().startswith(TABLE_TALK):
                self._plans.append(Turn(server, mine["id"], thread_id, (text,), plan=player))
            return []
        party = party_by_thread(self.store, server, thread_id)
        if party is None or player not in party["members"]:
            return []
        if active_session(self.store, server, party["name"]) is None:
            return []
        now = self.clock()
        if self.store.load_fight(server, party["name"]) is not None:
            return self._fight_message(server, player, party, thread_id, text, now)
        record_message(self.store, server, party["name"], player, now)
        self.store.append_log(server, party["name"], now, "chat", player, text)
        self.batcher.add(thread_id, self._name(server, player), text, now, player)
        self._where[thread_id] = (server, party["name"])
        return []

    def tick(self, servers: Iterable[str]) -> list[Reply]:
        """Run on a timer: pause silent sessions, then run every due DM turn. (The adapter runs the turns in a
        worker thread through due() and run(), so a model call never blocks Discord.)"""
        turns, out = self.due(servers)
        for turn in turns:
            out += self.run(turn)
        return out

    def due(self, servers: Iterable[str]) -> tuple[list[Turn], list[Reply]]:
        """The pause notices and the DM turns that are due (wrap-ups, openings, then batches). Quick: no model calls."""
        now = self.clock()
        self._beat(now)
        out: list[Reply] = []
        for server in servers:
            for party, text in check_pauses(self.store, server, now, self.settings.pause_minutes):
                if party.get("thread"):
                    self.batcher.drop(party["thread"])
                    out += _replies(f"🌙 {text}", channel=party["thread"])
        for server in servers:
            out += self._tend_quests(server, now)
        for server in set(servers) - self._tidied:   # a restart cut these paintings short
            self._tidied.add(server)
            portraits.forget_unfinished(self.store, server, self._painting)
            scenes.forget_unfinished_scenes(self.store, server, self._painting)
        turns: list[Turn] = []
        for server in servers:
            if now - self._tended.get(server, float("-inf")) >= portraits.DAY:
                self._tended[server] = now
                tickets.tidy(self.store, server, now)
                if portraits.needs_tending(self.store, server, now):
                    turns.append(Turn(server, "", "", portraits=True))
        for server in servers:                       # wrap-ups first, so a new session's recap can use them
            for job in self.store.wrapups(server):
                party = self.store.load_party(server, job["party"]) or {}
                turns.append(Turn(server, job["party"], party.get("thread") or "", wrapup=True))
        turns += self._openings
        self._openings = []
        turns += self._plans
        self._plans = []
        for server in servers:
            out += self._tend_duels(server, now)
        for server in servers:                       # fight rounds whose plans are in, or whose time is up
            deciding = {d["id"] for d in self.store.duels(server) if d["status"] != "on"}
            for doc in self.store.fights(server):
                key = (server, doc["party"])
                if doc.get("duel") and key not in self._rounds:       # never a fight without its duel: it couldn't end
                    with self.store.locked():
                        if self.store.load_duel(server, doc["duel"]) is None:
                            log.warning("Cleared away a fight without its duel: %s on %s", doc["duel"], server)
                            self.store.delete_fight(server, doc["party"])
                            continue
                if doc["party"] in deciding:         # the rounds are over: the winner chooses
                    continue
                if key in self._rounds or (not doc.get("duel") and active_session(self.store, server, doc["party"]) is None):
                    continue
                fight = load_fight(self.store, server, doc["party"], now)
                if fight is not None:
                    drop_leavers(self.store, server, fight)
                if fight is not None and round_due(fight, now):
                    self._rounds.add(key)
                    turns.append(Turn(server, doc["party"], fight.thread, fight_round=True))
                elif fight is not None and fight.duel:         # its first prompt; no DM turn comes before it
                    out += self._round_prompt(server, doc["party"], fight.thread)
                elif fight is not None and to_remind(fight, now):
                    out += self._remind(server, doc["party"], now)
        for server in servers:                       # questions waiting in a White Void
            for c in self.store.creations(server):
                if not c.get("thread"):
                    continue
                asks = take_asks(self.store, server, c["player"])
                draft = c["step"] == "draft" and c["draft"] is None
                if asks or draft:
                    turns.append(Turn(server, "", c["thread"], tuple(asks), void=c["player"], draft=draft))
        for batch in self.batcher.due(now):
            server, party_name = self._where.pop(batch.thread)
            if active_session(self.store, server, party_name) is not None:
                turns.append(Turn(server, party_name, batch.thread, tuple(batch_lines(batch)), batch.messages[0].at,
                                  said=tuple((m.player, m.text) for m in batch.messages)))
        return turns, out

    def run(self, turn: Turn) -> list[Reply]:
        """One DM turn. Each post (narration or a roll) is its own message in the party thread."""
        if turn.portraits:
            return self._tend_portraits(turn.server)
        if turn.board:
            return self._write_board(turn.server)
        if turn.void:
            return self._void_turn(turn)
        if turn.plan:
            return self._plan_turn(turn)
        if turn.fight_round:
            try:
                return self._round_turn(turn)
            finally:
                self._rounds.discard((turn.server, turn.party))
        if turn.wrapup:
            posts = self.dm.wrapup(turn.server, turn.party)
            if not turn.thread:                      # the party is gone: its records are still written
                return []
        elif turn.opening:
            posts = self.dm.opening(turn.server, turn.party)
        elif turn.said and load_fight(self.store, turn.server, turn.party, self.clock()) is not None:
            return self._early_moves(turn)
        else:
            posts = self.dm.turn(turn.server, turn.party, list(turn.lines), since=turn.since)
        out = [r for text in posts for r in _replies(text, channel=turn.thread)]
        out = self._with_cards(turn.server, out, self.dm.take_levels())
        if turn.wrapup:
            return out
        self._prizes += self.dm.take_given()
        if self._prizes:
            out = self._with_prizes(out)
        out = self._with_scene(turn.server, turn.party, turn.thread, out)
        quest = quests.quest_on(self.store, turn.server, turn.party)
        if quest is not None and quest["outcome"]:
            return out + self._close_quest(turn.server, quest, turn.thread)
        out += self._tournament_step(turn.server, turn.party, turn.thread)
        return out + self._round_prompt(turn.server, turn.party, turn.thread)

    # --- fights ----------------------------------------------------------------------------------------
    def _fight_message(self, server, player, party, thread_id, text, now) -> list[Reply]:
        """In a fight, a fighter's message is their plan (read on the worker); table talk and others' messages are
        only logged."""
        record_message(self.store, server, party["name"], player, now)
        fight = load_fight(self.store, server, party["name"], now)
        if fight is None or fight.secret or player not in fight.fighters or text.lstrip().startswith(TABLE_TALK):
            self.store.append_log(server, party["name"], now, "chat", player, text)
            return []
        self.store.append_log(server, party["name"], now, "action", player, text)
        self._plans.append(Turn(server, party["name"], thread_id, (text,), plan=player))
        return []

    def _early_moves(self, turn: Turn) -> list[Reply]:
        """Chat written while the DM was still setting up the fight: each fighter's words are their move, read in one
        call, unless they have planned since."""
        words: dict[str, list[str]] = {}
        for player, text in turn.said:
            if not text.lstrip().startswith(TABLE_TALK):
                words.setdefault(player, []).append(text)
        return [r for player, texts in words.items() for r in self._plan_turn(
            Turn(turn.server, turn.party, turn.thread, ("\n".join(texts),), plan=player, early=True))]

    def _plan_turn(self, turn: Turn) -> list[Reply]:
        fight = load_fight(self.store, turn.server, turn.party, self.clock())
        if fight is None or turn.plan not in fight.fighters:
            return []
        if turn.early and fight.fighters[turn.plan] in fight.plans:
            return []
        to = {"dm": turn.plan} if turn.private or fight.secret else {"channel": turn.thread}
        try:
            me = fighter_of(fight, turn.plan)
            ch = me.character
            board = fight.enc.board
            others = [f"{c.name} ({'ally' if c.side == me.side else 'enemy'}) at {fight.enc.position(cid)}"
                      for cid, c in fight.enc.combatants.items() if cid != me.id and cid in board.positions
                      and not fight.enc._hidden_from(me, c)]
            request = action_request(model=self.settings.helper_model, name=me.name, text=turn.lines[0],
                                     square=fight.enc.position(me.id), board=board_text(fight, me.id),
                                     weapons=attack_names(fight, me, []), spells=castable(self.srd, ch), others=others,
                                     abilities=ability_lines(self.srd, ch),
                                     items=[item_name(self.srd, i) for i in usable_items(self.srd, ch)])
            result = self.dm.helper(turn.server, request, f"fight plan {turn.party}")
            if result is None:
                return _replies(FIGHT_OFFLINE, **to)
            raw = (result.json() or {}).get("steps") or []
            about_gift = None if raw else gift_answer(self.srd, ch, turn.lines[0])
            if about_gift:
                return _replies(about_gift, **to)
            if turn.early and not raw:               # talk from before the fight, not a move
                return []
            with self.store.locked():                # the model took seconds: this may be another round, or no fight
                now = load_fight(self.store, turn.server, turn.party, self.clock())
                self._still_planning(turn.server, now)
                if (now.round, now.enc.round) != (fight.round, fight.enc.round) or turn.plan not in now.fighters:
                    raise FightError("The round played before I had read your plan. Plan again for this one.")
                if turn.early and me.name in now.plans:       # they used a command while the model read
                    return []
                fight = now
                steps = check_steps(fight, turn.plan, raw)
                first = me.name not in fight.plans or not fight.building.get(me.name, True)
                fight.building.pop(me.name, None)            # their words are the whole turn
                set_plan(self.store, turn.server, fight, turn.plan, steps)
        except BotError as e:
            return _replies(str(e), **to)
        except (DMClientError, ValueError):
            return _replies(UNREADABLE, **to)
        if "dm" in to or hidden(fight, turn.plan):    # a hidden fighter's plan names squares: only they see it
            return [*self._has_a_plan(fight, me.name, first),
                    self._echo(turn.server, fight, turn.plan, steps, dm=turn.plan)]
        return [self._echo(turn.server, fight, turn.plan, steps, channel=turn.thread)]

    def _still_planning(self, server: str, fight) -> None:
        """Refuse a plan for a fight that is over, or for a duel whose rounds are."""
        if fight is None:
            raise BotError("That fight is over.")
        if fight.duel and (self.store.load_duel(server, fight.duel) or {"status": "over"})["status"] != "on":
            raise BotError("The rounds are over.")

    def _round_turn(self, turn: Turn) -> list[Reply]:
        """Play out the round: the engine's lines, the DM's narration, then the board and the next prompt. Hidden
        fighters get their true board privately."""
        server, party = turn.server, turn.party
        fight = load_fight(self.store, server, party, self.clock())
        if fight is None:
            return []
        drop_leavers(self.store, server, fight)
        if abandoned(fight):
            return self._break_off(server, fight)
        fight.enc.auto_reactions = {n: list(load_profile(self.store, server, n)["reactions_off"])
                                    for n in fight.fighters.values()}        # switches flipped since last round
        idle = [p for p, n in fight.fighters.items() if can_plan(fight, n) and n not in fight.plans]
        planned = [p for p, n in fight.fighters.items() if n in fight.plans]
        result = resolve_round(fight, self.srd)
        now = self.clock()
        lines = result.lines
        if not any(tips_on(load_profile(self.store, server, n)) for n in fight.fighters.values()):
            lines = [line for line in lines if not line.startswith("💡")]
        save_fight(self.store, server, fight)
        out_private = [] if fight.duel else self._death_save_lessons(server, fight, result.dying)
        engine = "\n".join(lines)
        if not fight.duel:
            self.store.append_log(server, party, now, "roll", "bot", engine)
        out = _replies(engine, channel=turn.thread) if engine else []
        fighters = [fighter_line(c) for c in fight.enc.combatants.values() if c.side != "enemy" and not c.left]
        story = None if fight.practice else self.dm.narrate_round(server, party, fighters, lines)
        if story:
            out += _replies(story, channel=turn.thread)
        out += [self._board_reply(server, fight, name, dm=p) for p, name in result.private.items()]
        out += out_private
        if fight.duel:
            duels.note_misses(self.store, server, fight.duel, planned, idle)
            ended = self._duel_moves(server, fight, result.over)
            out += ended
            if (self.store.load_duel(server, fight.duel) or {"status": "over"})["status"] != "on":
                return out
        over = result.over
        if fight.practice and over is None:                  # friends in the tournament
            still = [n for p, n in fight.fighters.items() if fights_for(self.store, server, fight.fighters, party, p)]
            over = duels.side_of(still[0]) if len(still) == 1 else None
            if over is None and (not still or fight.enc.round > duels.MAX_ROUNDS):
                over = DRAW
        if over is not None and not fight.duel:
            return out + self._fight_over(server, fight, over)
        next_round(self.store, server, fight, now)
        return out + self._round_prompt(server, party, turn.thread)

    def _death_save_lessons(self, server: str, fight, dying: list[str]) -> list[Reply]:
        """The first time a graduate is dying, the death-save lesson: learned, and explained privately (if tips are
        on). Not in a raid's fight: there, whoever is dying has lost already, and nobody can help (all_fall)."""
        out = []
        for name in dying if not fight.firm else ():
            profile = load_profile(self.store, server, name)
            if DEATH_SAVES in profile.get("learned", []):
                continue
            change_profile(self.store, server, name, lambda p: p["learned"].append(DEATH_SAVES))
            if tips_on(profile):
                out.append(Reply(DEATH_SAVE_TIP.format(name=name), dm=fight.player_of(name)))
        return out

    def _break_off(self, server: str, fight) -> list[Reply]:
        """Nobody is playing a raid's fight any more. It ends here, with no reward and no deaths, before the monsters
        can kill people who aren't looking."""
        quest = quests.quest_on(self.store, server, fight.party)
        if quest is not None:
            quests.end_quest(self.srd, self.store, server, quest["id"], "unfinished", self.clock(), self.rng)
        return [Reply("🌙 Nobody has acted for three rounds, so the raid breaks off. Everyone gets away.",
                      channel=fight.thread), *self._fight_over(server, fight, "enemy")]

    def _fight_over(self, server: str, fight, winner: str) -> list[Reply]:
        """The result, HP back on the characters, the lessons, and a DM turn for the aftermath."""
        if fight.practice:
            return self._bout_over(server, fight, winner)
        now = self.clock()
        end = FIGHT_WON if winner == "party" else FIGHT_LOST
        saved = last_revivify(fight, self.srd)
        told: list[tuple[list[str], str, list]] = []
        knocked = end_fight(self.store, server, fight, spoils_of(self.srd, fight, winner, told))
        [(found, found_note, magic)] = told
        dead = [(p, n) for p, n in fight.fighters.items() if fight.enc.combatants[n].dead
                and fights_for(self.store, server, fight.fighters, fight.party, p)]
        waited = self._waited_for(server, [p for p, _ in dead])
        rested = {n: fall(self.store, server, p, n, fight.reason, fight.enc.combatants[n].died_round, now)
                  for p, n in dead}
        notes = [Reply(FALLEN_NOTE.format(name=n, label=rested[n]), dm=p) for p, n in dead]
        notes += [self._quest_post(server, q) for q in waited]
        learned = list(saved)
        learned += self._lessons(server, fight, [n for n in fight.fighters.values() if all(n != x for _, x in dead)])
        for player in fight.fighters:
            ch = self.store.character_of(server, player)
            fallen = fallen_line(ch) if ch else None
            learned += [fallen] if fallen else []
        if fight.kind == "tournament":
            lines, note = self._match_over(server, fight, winner == "party", now)
            self.store.append_log(server, fight.party, now, "note", "bot", note)
            self._plans.append(Turn(server, fight.party, fight.thread, (f"({note})",), since=now))
            return self._with_prizes(_replies("\n".join([*lines, *learned]), channel=fight.thread))
        result = "won" if winner == "party" else "fell"
        note = " ".join([f"The fight is over: the party {result}.", *saved])
        if knocked:
            note += (f" Knocked out, now awake at 1 HP: {', '.join(knocked)}. Write what being knocked out cost "
                     "them (an injury, a debt to whoever saved them), never their coins or things.")
        if dead:
            note += " " + self._death_note(server, [n for _, n in dead], rested)
        if found_note:
            note += " " + found_note
        treasure = self._with_items(_replies("\n".join(found), channel=fight.thread), magic) if found else []
        quest = quests.quest_on(self.store, server, fight.party)
        if quest is not None and winner != "party":
            quests.end_quest(self.srd, self.store, server, quest["id"], "failure", now, self.rng)
            note += " The quest has failed with it: narrate how it ends."
        elif quest is not None and fight.enc.boss is not None:
            self.store.save_quest(server, {**quest, "boss_fight": "won"})
        party = self.store.load_party(server, fight.party)
        if dead and not (party and party["members"]):     # the last ones out: no one to narrate to
            epitaph = f"🕯️ No one of {quest['title'] if quest else fight.party} is left. Their names are in the world's history."
            return _replies("\n".join([end, *learned]), channel=fight.thread) + [
                Reply(epitaph, channel=fight.thread)] + notes
        self.store.append_log(server, fight.party, now, "note", "bot", note)
        if quest is None or quest["outcome"] is None:      # a quest left in silence has no one to tell it to
            self._plans.append(Turn(server, fight.party, fight.thread, (f"({note})",), since=now))   # the aftermath
        return _replies("\n".join([end, *learned]), channel=fight.thread) + treasure + notes

    def _lessons(self, server: str, fight, names: list[str]) -> list[str]:
        """What this fight taught these fighters, kept with their story, and the lines that say so."""
        learned = []
        for name in names:
            keys = fight_lessons(True, name in fight.attacked, name in fight.hurt, name in fight.saved)
            change_profile(self.store, server, name,
                           lambda p, keys=keys: p["learned"].extend(k for k in keys if k not in p["learned"]))
            labels = [label for k, label in CORE if k in keys]
            known = load_profile(self.store, server, name)["learned"]
            new = [x for x in features_used(self.srd, fight.enc.combatants[name].character, fight.used.get(name, []))
                   if x.key not in known]
            change_profile(self.store, server, name, lambda p, new=new: p["learned"].extend(x.key for x in new))
            labels += [x.label for x in new]
            learned.append(f"📚 {name} learned: {', '.join(labels)}.")
        return learned

    def _death_note(self, server: str, names: list[str], rested: dict[str, str] | None = None) -> str:
        """The aftermath's request for a death: who died, their story threads, and the rule that it stands."""
        who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        threads = []
        for n in names:
            p = load_profile(self.store, server, (rested or {}).get(n, n))
            bits = [f"{label}: {p[k]}" for k, label in (("backstory", "old life"), ("goal", "goal"),
                                                         ("unfinished", "unfinished")) if p.get(k)]
            if bits:
                threads.append(f"{n} ({'; '.join(bits)})")
        story = f" Their story threads: {' | '.join(threads)}." if threads else ""
        return (f"{who} {'has' if len(names) == 1 else 'have'} died.{story} Give the death its weight in one moment, "
                "honoring what they were reaching for. Don't undo it: the death is final.")

    def _match_over(self, server: str, fight, won: bool, now: float) -> tuple[list[str], str]:
        """A tournament match against a challenger: the bracket moves on, a loser gains a rival, and at the end the Hall
        of Champions and graduation. Returns the posted lines and the note for the DM's aftermath."""
        t = load_tournament(self.store, server, fight.party)
        d = t.divisions[t.current]
        me, them = (d.seats[s] for s in entry_and_foe(t))
        note = f"{round_name(t.round, rounds(d))} of {t.name}: {me} {'beat' if won else 'lost to'} {them}."
        lines = match_over(t, won)
        if not won:
            fighters = ", ".join(fight.fighters.values())
            record_fact(self.store, server, "person", them,
                        f"Knocked {fighters} out of {t.name}; a rival of theirs now.", "tournament", now)
            note += (f" {fighters} {'is' if len(fight.fighters) == 1 else 'are'} out of the tournament, never dead: "
                     f"{them} is now a rival (it's in the world bible). Narrate what the loss costs: a nickname, "
                     "a debt, or how the rivalry starts.")
        else:
            note += " Narrate the win briefly; the next match follows."
        more, ending = self._tournament_over(server, t, now)
        save_tournament(self.store, server, t)
        return lines + more, note + ending

    def _entrant(self, server: str, t, player: str):
        """The character this player entered with. None if they have gone since: a new one didn't enter, and stays safe."""
        ch = self.store.character_of(server, player)
        return ch if ch is not None and ch.level >= 3 and entered_as(t, player) in (None, ch.name) else None

    def _tournament_over(self, server: str, t, now: float) -> tuple[list[str], str]:
        """Once the last match is played: the champions' prizes and their place in the Hall, and graduation."""
        lines, note = [], ""
        if not t.done:
            return lines, note
        hall = hall_entry(t)
        if hall:
            won = {self._name(server, p): award(self.srd, self.store, server, p, t.name, self.rng, self._prizes)
                   for p in champion_players(t)
                   if self._entrant(server, t, p) is not None and not fighting(self.store, server, p)}
            prizes = "Prizes: " + "; ".join(f"{who}, {counted(what)}" for who, what in won.items()) + "."
            record_fact(self.store, server, "event", hall[0], f"{hall[1]} {prizes}", "tournament", now)
            lines.append(f"🏆 {hall[1]} Their names go into the Hall of Champions.")
            lines += [prize_line(who, what) for who, what in won.items()]
            note += f" {hall[1]} {prizes} Celebrate the champion."
        for player, _entered in graduates(t):
            ch = self._entrant(server, t, player)
            if ch is None:
                continue
            name = ch.name
            change_profile(self.store, server, name, lambda p: p.__setitem__("graduated", True))
            lines.append(f"🎓 {name} has finished the tutorial.")
        bye, farewell = goodbye(self.store, server, t.party, self.senpai, now)
        return lines + bye, (note + " The tournament is over, and with it the tutorial: they live in this world now."
                             + farewell)

    def _bout_over(self, server: str, fight, side: str) -> list[Reply]:
        """Two friends' match is decided. A draw is played again once; after a second, the higher d20 wins."""
        now, names = self.clock(), list(fight.fighters.values())
        end_fight(self.store, server, fight)
        t = load_tournament(self.store, server, fight.party)
        winner, lines = duels.winner_of(fight, side), []
        if winner is None and t.draws == 0:
            t.draws = 1
            save_tournament(self.store, server, t)
            out = _replies(f"🤝 A draw: {duels.names_text(names)} fight it again.", channel=fight.thread)
            out += self._tournament_step(server, fight.party, fight.thread)
            return out + self._round_prompt(server, fight.party, fight.thread)
        while winner is None:
            rolls = [self.rng.randint(1, 20) for _ in names]
            lines.append(f"🎲 Another draw, so the dice decide: {names[0]} rolls {rolls[0]}, {names[1]} rolls {rolls[1]}.")
            winner = None if rolls[0] == rolls[1] else names[rolls.index(max(rolls))]
        lines += self._friends_result(server, t, winner, now)
        lines += self._lessons(server, fight, [n for p, n in fight.fighters.items() if self._name(server, p) == n])
        return self._with_prizes(_replies("\n".join(lines), channel=fight.thread))

    def _friends_result(self, server: str, t, winner: str, now: float) -> list[str]:
        """One of the party beat another: the bracket moves on, and nobody gains a rival. Queues the DM's aftermath."""
        d = t.divisions[t.current]
        [loser] = [d.seats[s] for s in next_match(t).seats if d.seats[s] != winner]
        note = (f"{round_name(t.round, rounds(d))} of {t.name}: {winner} beat {loser}. It was a friend's win between party "
                "members, with nobody hurt. Narrate it warmly and briefly; they stay friends.")
        lines = match_over(t, winner=d.seats.index(winner))
        more, ending = self._tournament_over(server, t, now)
        save_tournament(self.store, server, t)
        self._aftermath(server, t.party, note + ending, now)
        return lines + more

    def _aftermath(self, server: str, party: str, note: str, now: float) -> None:
        self.store.append_log(server, party, now, "note", "bot", note)
        thread = (self.store.load_party(server, party) or {}).get("thread") or ""
        self._plans.append(Turn(server, party, thread, (f"({note})",), since=now))

    def _forfeits(self, server: str, t) -> list[str]:
        """Matches of characters who are gone (retired, or out of the party): whoever they'd have met goes on. Without this,
        everyone else would wait for them for ever."""
        lines, now = [], self.clock()
        while t.fmt != "team" and not t.done:
            d, m = t.divisions[t.current], next_match(t)
            here = dict(self._members(server, t.party)).items()
            names = {p: d.seats[s] for s, ps in d.entrants().items() if s in m.seats for p in ps}
            gone = [n for p, n in names.items() if (p, n) not in here]
            if not gone:
                break
            lines.append(f"🚪 {duels.names_text(gone)} {'is' if len(gone) == 1 else 'are'} gone, and forfeit"
                         f"{'s' if len(gone) == 1 else ''} the match.")
            left = next((s for s in m.seats if d.seats[s] not in gone), m.seats[0])
            lines += match_over(t, winner=left)
            more, ending = self._tournament_over(server, t, now)
            lines += more
            save_tournament(self.store, server, t)
            if ending:
                self._aftermath(server, t.party, f"{t.name} has ended.{ending}", now)
        return lines

    def _fight_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        target_server, _, rest = custom_id.removeprefix("isekai:fight:").partition(":")
        parts = rest.rsplit(":", 4)
        if len(parts) == 5 and parts[1] in ("anyway", "disengage"):
            party, action, owner, round_no, digest = parts
        else:
            party, _, action = rest.rpartition(":")
            owner = round_no = digest = ""
        if not party or action not in ("can", "more", "anyway", "disengage"):
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        fight = load_fight(self.store, server, party, self.clock()) if target_server == server else None
        if fight is None:
            return [Reply("That fight is over.", ephemeral=True)]
        if action == "can":
            if player not in fight.fighters:
                return [Reply("You're not in this fight.", ephemeral=True)]
            card = _replies(fight_options(self.srd, fight, player), ephemeral=True)
            return [*card[:-1], replace(card[-1], buttons=self._act_menu(server, fight, player, new=True))]
        if action != "more":
            return self._warning_press(server, fight, player, action, owner, round_no, digest)
        try:
            text = extend(self.store, server, fight, player)
        except FightError as e:
            return [Reply(str(e), ephemeral=True)]
        prompt = round_prompt(fight)                 # the one clock, put right where it stands
        if board_image(fight, faces=self._faces(server, fight)) is None:
            prompt = f"{board_text(fight)}\n{prompt}"
        can = Button("What can I do?", f"isekai:fight:{server}:{fight.party}:can", "success")
        return [Reply(prompt, edit=True, buttons=(can,)), Reply(text, channel=fight.thread)]

    # --- the buttons that build a turn ------------------------------------------------------------------
    def _act_id(self, server: str, fight, player: str, path: tuple[str, ...], *, new: bool = False) -> str:
        """`new`: the press opens a message of its own, so the card it's on stays."""
        return ":".join(("isekai:act", server, acting.stamp(fight), acting.plan_mark(fight, player),
                         ".".join(("n" if new else "e", *path))))

    def _act_menu(self, server: str, fight, player: str, *, new: bool = False) -> tuple[Button, ...]:
        """A button for each kind of action, or none for someone who can't plan."""
        try:
            return self._act_buttons(server, fight, player, (), acting.follow(fight, self.srd, player, ()), 0, new=new)
        except FightError:
            return ()

    def _act_buttons(self, server: str, fight, player: str, path: tuple[str, ...], question, page: int, *,
                     new: bool = False) -> tuple[Button, ...]:
        def to(*more: str) -> str:
            return self._act_id(server, fight, player, (*path, *more), new=new)
        out = [Button(c.label if len(c.label) <= acting.LABEL else f"{c.label[:acting.LABEL - 1]}…", to(acting.token(c)))
               for c in acting.page_of(question, page)]
        if question.typed:
            out.append(Button("Pick a square…", to("?")))
        if acting.pages(question) > 1:
            out.append(Button("More…", to(f"p{(page + 1) % acting.pages(question)}")))
        if path:
            out.append(Button("← Back", self._act_id(server, fight, player, path[:-1])))
        elif fight.plans.get(name := fight.fighters[player]) and (not new or name in fight.building):
            out.append(Button("End turn", to("z"), "success"))
            if not new and not fight.secret:                       # a duel's thread would hear that the plan changed
                out.append(Button("Start over", to("x"), "danger"))
        return tuple(out)

    def typed(self, server: str, player: str, custom_id: str, text: str) -> list[Reply]:
        """What a player wrote in the form for a square."""
        return self._act_press(server, player, custom_id, "=" + "".join(text.split())[:10])

    def _act_press(self, server: str, player: str, custom_id: str, typed: str | None = None) -> list[Reply]:
        parts = custom_id.split(":")
        if len(parts) != 6 or parts[2] != server or parts[5][:1] not in ("n", "e"):
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        mark, plan, (how, *path) = parts[3], parts[4], parts[5].split(".")
        shown = {"ephemeral": True} if how == "n" else {"edit": True}
        try:
            fight = self._wait_while_choosing(server, player)
            fighter_of(fight, player)
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]

        def menu(text: str) -> list[Reply]:
            return [Reply(text, buttons=self._act_menu(server, fight, player), **shown)]
        if mark != acting.stamp(fight):
            return menu("That was for an earlier round. What do you do now?")
        page = int(path.pop()[1:]) if path and re.fullmatch(r"p\d{1,2}", path[-1]) else 0
        if path == ["x"]:
            return self._start_over(server, player) if plan == acting.plan_mark(fight, player) else menu(PLAN_CHANGED)
        if path == ["z"]:
            return self._end_turn(server, player, shown) if plan == acting.plan_mark(fight, player) else menu(PLAN_CHANGED)
        if path and path[-1] == "?":
            path.pop()
            if typed is None:
                return [Reply("", ask=custom_id, ephemeral=True)]
            answers = (*path, typed)
        else:
            answers = tuple(path)
        try:
            found = acting.follow(fight, self.srd, player, answers)
        except FightError as e:
            if typed is None:
                return menu(f"⛔ {e}" if plan == acting.plan_mark(fight, player) else PLAN_CHANGED)
            found, trouble = acting.follow(fight, self.srd, player, tuple(path)), f"⛔ {e}\n"      # ask for the square again
            return [Reply(trouble + found.text, buttons=self._act_buttons(server, fight, player, tuple(path), found, 0), **shown)]
        if not isinstance(found, dict):
            return [Reply(found.text, buttons=self._act_buttons(server, fight, player, answers, found, page), **shown)]
        if plan != acting.plan_mark(fight, player):          # pressed twice, or a command came in between
            return menu(PLAN_CHANGED)
        try:
            fight, _ = self._grow_plan(server, player, found, building=True)
        except BotError as e:
            return menu(f"⛔ {e}")
        return [self._tree(server, fight, player, **shown)]

    def _tree(self, server: str, fight, player: str, **shown) -> Reply:
        """The turn so far as a branch, and what can come next. Only the player sees it."""
        steps = fight.plans[fight.fighters[player]]
        warn = warning(fight, self.srd, player, steps)
        lines = ["🌿 **Your turn**", plan_tree(fight, steps), *([warn] if warn else []),
                 "What next? The round waits for you to press **End turn**."]
        first = tuple(b for b in self._echo(server, fight, player, steps).buttons if b.label != "Move anyway")
        return Reply("\n".join(lines), buttons=(*first, *self._act_menu(server, fight, player)), **shown)

    def _end_turn(self, server: str, player: str, shown: dict) -> list[Reply]:
        """The turn is built: the round no longer waits for them, and the thread hears what they do."""
        with self.store.locked():
            fight = self._fight_to_plan(server, player)
            name = fight.fighters[player]
            heard = fight.building.pop(name, True)
            if self.command_grace:                           # nothing left to wait for on their account
                fight.ready_at = min(fight.ready_at, self.clock() + self.command_grace)
            save_fight(self.store, server, fight)
        steps = fight.plans[name]
        done = Reply(f"✅ **Your turn is set**\n{plan_tree(fight, steps)}\nTo change it before the round plays, press "
                     "**What can I do?** again.", **shown)
        if fight.secret or hidden(fight, player):
            return [done, *self._has_a_plan(fight, name, not heard)]
        return [done, Reply(f"📝 {name}: {plan_text(fight, steps)}.", channel=fight.thread)]

    def _wait_while_choosing(self, server: str, player: str):
        """The player's fight. If their turn was set and would let the round play, it waits a little: they may change it."""
        with self.store.locked():
            fight = self._fight_to_plan(server, player)
            name = fight.fighters[player]
            if self.command_grace and name in fight.plans and name not in fight.building:
                fight.ready_at = max(fight.ready_at, self.clock() + 2 * self.command_grace)
                save_fight(self.store, server, fight)
        return fight

    def _start_over(self, server: str, player: str) -> list[Reply]:
        with self.store.locked():
            fight = self._fight_to_plan(server, player)
            if fight.secret:
                return [Reply("In a duel, use /plan to replace your plan.", ephemeral=True)]
            had = fight.plans.pop(fight.fighters[player], None) and fight.building.pop(fight.fighters[player], True)
            save_fight(self.store, server, fight)
        heard = [Reply(f"📝 {fight.fighters[player]} starts over.", channel=fight.thread)] if had else []
        return [Reply("Your plan is empty. What do you do?", edit=True, buttons=self._act_menu(server, fight, player)), *heard]

    def _warning_press(self, server, fight, player, action, owner, round_no, digest) -> list[Reply]:
        """Move anyway or Disengage first, on a plan's opportunity-attack warning: only its own player, once."""
        if player != owner:
            return [Reply("That's someone else's plan.", ephemeral=True)]
        name = fight.fighters.get(player)
        steps = fight.plans.get(name) if name else None
        if str(fight.round) != round_no or not steps or plan_digest(steps) != digest:
            return [Reply("That plan has changed; post again.", ephemeral=True)]
        if action == "anyway" and name in fight.building:
            return [self._tree(server, fight, player, edit=True)]
        if action == "anyway":
            return [Reply(f"{echo(fight, self.srd, player, steps)}\n👍 {name} moves anyway.", edit=True)]
        try:
            with self.store.locked():
                fight = self._fight_to_plan(server, player)
                steps = check_steps(fight, player, disengage_first(steps))
                set_plan(self.store, server, fight, player, steps)
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]
        if name in fight.building:
            return [self._tree(server, fight, player, edit=True)]
        return [Reply(echo(fight, self.srd, player, steps), edit=True)]

    # --- duels ----------------------------------------------------------------------------------------
    def _cmd_practice(self, server, player):
        duel = practice.ask(self.store, server, player, self.rng, self.clock())
        name = duel["players"][player]
        return [Reply(f"🎯 A practice fight for {name}, against {a_or_an(duel['foe'])}. It begins in a thread of its own, in "
                      f"#{self.settings.adventures_channel}.\nNothing is at stake: a rested copy of {name} fights, and your "
                      "real HP, spells and things don't change (a house rule).", ephemeral=True,
                      thread=f"🎯 {name}'s practice"[:100], duel=duel["id"])]

    def _cmd_practice_stop(self, server, player):
        duel = practice.stop(self.store, server, player)
        return [Reply("🏁 Your practice fight ends in a moment." if duel["status"] == "on" else "Your practice fight is off.",
                      ephemeral=True)]

    def _cmd_duel_challenge(self, server, me, /, player: str, player2: str | None = None, player3: str | None = None):
        others = [p for p in (player, player2, player3) if p]
        duel = duels.challenge(self.store, server, me, others, self.clock())
        return [Reply(duels.challenge_text(self.srd, self.store, server, duel), buttons=self._answer_buttons(server, duel))]

    def _cmd_duel_lethal(self, server, me, /, player: str, reason: str):
        request = duels.ask_lethal(self.srd, self.store, server, me, player, reason, self.clock())
        return [Reply(f"☠️ Your request is with the admins, and {request['target_name']}'s player has been told. Take it "
                      "back with /duel withdraw.", ephemeral=True),
                Reply(request_text(request), admin=True, buttons=claim_buttons(server, request["id"])),
                Reply(duels.told_text(request), dm=player)]

    def _cmd_duel_answer(self, server, player, text: str):
        request = duels.answer_request(self.store, server, player, text)
        out = [Reply("✅ The admins can read your answer.", ephemeral=True)]
        if request["message"]:
            out.append(Reply(request_text(request), admin=True, message_id=request["message"],
                             buttons=claim_buttons(server, request["id"])))
        return out

    def _cmd_duel_withdraw(self, server, player):
        duel = duels.duel_of(self.store, server, player)
        if duel is not None and duel["status"] == "on":
            raise BotError("It's already begun. /duel yield ends it as a loss.")
        return self._cmd_duel_yield(server, player)

    def _decide_duel(self, server: str, admin: str, request: dict, yes: bool) -> list[Reply]:
        """Approve or Deny on a fight to the death. Approving opens its thread, where both must press Ready."""
        with self.store.locked():
            request = self.store.load_request(server, request["id"])
            duel = self.store.load_duel(server, request["duel"])
            if request["status"] != "pending" or duel is None:         # settled a moment ago
                return [Reply("That request was already settled.", ephemeral=True)]
            why = duels.unfit(self.store, server, duel)
            if why:
                request, told = self._close_duel(server, duel, "closed", why=why)
            elif not yes:
                request, told = self._close_duel(server, duel, "denied", by=admin, why="The admins said no.")
            else:
                duel = duels.approve(self.store, server, admin, request, self.clock())
                title = f"☠️ {duels.names_text(list(duel['players'].values()))}"[:100]
                return [Reply(f"{request_text(request)}\n{outcome_text(request)}", edit=True, thread=title, duel=duel["id"])]
        return [Reply(f"{request_text(request)}\n{outcome_text(request)}", edit=True), *told]

    def _close_duel(self, server: str, duel: dict, status: str, *, by: str = "", why: str) -> tuple[dict, list[Reply]]:
        """A fight to the death that won't happen: both players hear why, but not the one who did it."""
        request = duels.close_lethal(self.store, server, duel, status, by, why)
        text = f"☠️ The fight to the death between {duels.names_text(list(duel['players'].values()))} is off. {why}"
        told = [Reply(text, dm=p) for p in duel["players"] if p != by]
        if duel["thread"]:
            told.append(Reply(text, channel=duel["thread"], archive=True))
        return request, told

    def _ready_press(self, server: str, player: str, duel_id: str) -> list[Reply]:
        now = self.clock()
        with self.store.locked():
            duel, result = duels.press_ready(self.store, server, duel_id, player, now)
            if result == "over":
                return [Reply("That fight is over, or already on.", edit=True)]
            if result == "unfit":
                why = duels.unfit(self.store, server, duel)
                return [Reply(f"☠️ It can't happen: {why}", edit=True),
                        *self._close_duel(server, duel, "closed", why=why)[1]]
            if result == "waiting":
                return [Reply(duels.ready_text(duel, now), edit=True, buttons=self._ready_button(server, duel))]
            return [Reply(f"☠️ {duels.names_text(list(duel['players'].values()))} are both ready.", edit=True),
                    *self._begin_duel(server, duel)]

    def _choice_press(self, server: str, player: str, duel_id: str, choice: str) -> list[Reply]:
        with self.store.locked():
            duel = self.store.load_duel(server, duel_id)
            if duel is None:
                return [Reply("That fight is over.", edit=True)]
            if duel["status"] != "choice":
                raise BotError("There's nothing to decide yet.")
            if duel["players"].get(player) != duel["winner"]:
                raise BotError(f"Only {duel['winner']} decides.")
            return [Reply(f"☠️ {duel['winner']} has decided.", edit=True), *self._settle_duel(server, duel, choice)]

    def _settle_duel(self, server: str, duel: dict, choice: str | None) -> list[Reply]:
        """The winner's choice, or None when nobody chose in time. Call it under the store's lock."""
        fight = load_fight(self.store, server, duel["id"], self.clock())
        if fight is None:
            self.store.delete_duel(server, duel["id"])
            return [Reply("⚔️ The duel is called off: I lost track of the fight.", channel=duel["thread"], archive=True)]
        return self._finish_duel(server, fight, duel["winner"], duels.settle(fight, duel["winner"], choice))

    def _finish_duel(self, server: str, fight, winner: str | None, lines: list[str]) -> list[Reply]:
        """The result, the characters saved, what was learned, and the dead laid to rest."""
        now, names = self.clock(), dict(fight.fighters)
        why = (self.store.load_duel(server, fight.duel) or {}).get("reason", "")
        dead = {p: n for p, n in names.items() if not fight.practice and fight.enc.combatants[n].dead}
        lines = [*lines, *duels.finish_duel(self.store, server, fight, winner)]
        lines += self._lessons(server, fight, [n for p, n in names.items() if p not in dead and self._name(server, p) == n])
        notes = []
        for p, name in dead.items():
            killer = next(n for n in names.values() if n != name)
            reason = f"killed by {killer} in a fight to the death. Why they fought: {why}"
            label = fall(self.store, server, p, name, reason, fight.enc.combatants[name].died_round, now)
            notes.append(Reply(FALLEN_NOTE.format(name=name, label=label), dm=p))
        posts = _replies("\n".join(lines), channel=fight.thread)
        return [*posts[:-1], replace(posts[-1], archive=True), *notes]

    def _ready_button(self, server: str, duel: dict) -> tuple[Button, ...]:
        return (Button("Ready", f"isekai:duel:{server}:{duel['id']}:ready", "danger"),)

    def _answer_buttons(self, server: str, duel: dict) -> tuple[Button, ...]:
        key = f"isekai:duel:{server}:{duel['id']}"
        return Button("Accept", f"{key}:accept", "success"), Button("Decline", f"{key}:decline", "danger")

    def _cmd_duel_yield(self, server, player):
        if (duels.duel_of(self.store, server, player) or {}).get("foe"):
            return self._cmd_practice_stop(server, player)
        duel = duels.give_up(self.store, server, player)
        if duel["lethal"] and duel["status"] != "on":
            name = duel["players"][player]
            request, told = self._close_duel(server, duel, "withdrawn", by=player, why=f"{name} withdrew.")
            out = [Reply("☠️ It's off. The other player has been told.", ephemeral=True), *told]
            if request["message"]:
                out.append(Reply(f"{request_text(request)}\n{outcome_text(request)}", admin=True,
                                 message_id=request["message"]))
            return out
        if duel["status"] == "on":
            return [Reply("🏳️ You yield. The duel's thread will say so in a moment.", ephemeral=True)]
        return [Reply("The challenge is off.", ephemeral=True)]

    def _duel_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        target, duel_id, what = (custom_id.removeprefix("isekai:duel:").split(":") + ["", ""])[:3]
        if target != server or what not in ("accept", "decline", "ready", "spare", "finish"):
            return [Reply("That button isn't one of mine.", ephemeral=True)]
        try:
            if what == "ready":
                return self._ready_press(server, player, duel_id)
            if what in ("spare", "finish"):
                return self._choice_press(server, player, duel_id, what)
            duel, result = duels.answer(self.store, server, duel_id, player, what == "accept", self.clock())
        except BotError as e:
            return [Reply(str(e), ephemeral=True)]
        if result == "over":
            return [Reply(duels.OVER, edit=True)]
        if result == "declined":
            return [Reply(f"⚔️ {duel['players'][player]} declines the duel.", edit=True)]
        text = duels.challenge_text(self.srd, self.store, server, duel)
        if result == "accepted":
            return [Reply(text, edit=True, buttons=self._answer_buttons(server, duel))]
        title = f"⚔️ {duels.names_text(list(duel['players'].values()))}"[:100]
        return [Reply(text, edit=True, thread=title, duel=duel_id)]

    def duel_thread_created(self, server: str, duel_id: str, thread_id: str) -> list[Reply]:
        """The duel's thread is there. A friendly duel begins; a fight to the death waits for both to press Ready."""
        with self.store.locked():
            duel = self.store.load_duel(server, duel_id)
            if duel is not None and duel["status"] == "approved" and not duel["thread"]:
                duel["thread"] = thread_id
                self.store.save_duel(server, duel)
                call = " ".join(f"<@{p}>" for p in duel["players"])
                return [Reply(call, channel=thread_id), Reply(duels.ready_text(duel, self.clock()), channel=thread_id,
                                                              buttons=self._ready_button(server, duel))]
            if duel is None or duel["status"] != "waiting":
                return []
            duel.update(status="on", thread=thread_id, at=self.clock())
            self.store.save_duel(server, duel)
            return self._begin_duel(server, duel)

    def _begin_duel(self, server: str, duel: dict) -> list[Reply]:
        """The opening posts; the board follows on the next tick. Call it under the store's lock."""
        try:
            start = practice.start if duel.get("foe") else duels.start_duel
            fight = start(self.srd, self.store, server, duel, self.rng, self.clock())
        except FightError as e:
            log.warning("A duel on %s couldn't start: %s", server, e)
            self.store.delete_duel(server, duel["id"])
            return [Reply(f"⚔️ The {_bout(duel)} is called off: it couldn't start.", channel=duel["thread"])]
        call = " ".join(f"<@{p}>" for p in duel["players"])
        return _replies(f"{call}\n{opening_text(fight)}", channel=duel["thread"])

    def duel_abandoned(self, server: str, duel_id: str) -> list[Reply]:
        """Its thread couldn't be made."""
        duel, told = self.store.load_duel(server, duel_id), []
        if duel is not None and duel["lethal"]:
            told = self._close_duel(server, duel, "closed", why="Its thread couldn't be opened.")[1]
        self.store.delete_duel(server, duel_id)
        return [Reply(f"⚔️ The {_bout(duel)} is called off: I couldn't open a thread in #{self.settings.adventures_channel}. Ask an "
                      "admin to check that the channel is there and I can make threads in it."), *told]

    def _tend_duels(self, server: str, now: float) -> list[Reply]:
        """Challenges that lapse, and duels that end between rounds: a yield, a retirement, a party's fight."""
        out: list[Reply] = []
        for duel in self.store.duels(server):
            if (server, duel["id"]) in self._rounds:         # the worker is playing its round
                continue
            why = "Its time ran out." if duels.lapsed(duel, now) else None
            if duel["lethal"] and duel["status"] in ("asked", "approved"):
                why = why or duels.unfit(self.store, server, duel)
                out += self._close_duel(server, duel, "closed", why=why)[1] if why else []
            elif why:
                self.store.delete_duel(server, duel["id"])
            if duel["status"] == "choice" and now - duel["at"] >= duels.CHOICE_LASTS:
                with self.store.locked():
                    duel = self.store.load_duel(server, duel["id"])
                    if duel is not None and duel["status"] == "choice":
                        out += self._settle_duel(server, duel, None)
                continue
            if duel["status"] != "on":
                continue
            fight = load_fight(self.store, server, duel["id"], now)
            if fight is None:
                self.store.delete_duel(server, duel["id"])
                out.append(Reply(f"⚔️ The {_bout(duel)} is called off: I lost track of the fight.", channel=duel["thread"],
                                 archive=True))
                continue
            out += self._duel_moves(server, fight, None)
        return out

    def _duel_moves(self, server: str, fight, over: str | None) -> list[Reply]:
        """Between two rounds: who gives up, and whether the duel is decided. `over` is the side that won the round just
        played. The duel is gone afterwards if it ended."""
        with self.store.locked():
            why = duels.called_off(self.store, server, fight) if fight.practice else None
            if why:
                duels.drop_duel(self.store, server, fight)
                return [Reply(f"⚔️ {why}", channel=fight.thread, archive=True)]
            duel = self.store.load_duel(server, fight.duel)
            if duel is None or duel["status"] != "on":
                return []
            if duel.get("foe"):
                return self._practice_moves(server, fight, duel, over)
            lines: list[str] = []
            if over is None:
                going = duels.leavers(self.store, server, duel, fight)
                lines += going.values()
                if len(going) == len(fight.fighters):        # everyone at once: nobody has lost
                    over = DRAW
                elif going and not fight.practice:           # the real characters: nobody leaves the board for dead
                    over = duels.side_of(next(n for p, n in fight.fighters.items() if p not in going))
                else:
                    for p in going:
                        name = fight.fighters[p]
                        if self._name(server, p) == name:
                            lines += self._lessons(server, fight, [name])
                        duels.let_go(self.store, server, duel, fight, p)
                    if going:
                        save_fight(self.store, server, fight)
                    over = fight.enc.is_over() or (DRAW if fight.enc.round > duels.MAX_ROUNDS else None)
            if over is None:
                return _replies("\n".join(lines), channel=fight.thread) if lines else []
            winner = duels.winner_of(fight, over)
            dying = [n for n in fight.fighters.values() if fight.enc.dying(fight.enc.combatants[n])]
            if dying and winner:
                now = self.clock()
                duels.offer_choice(self.store, server, fight, winner, now)
                save_fight(self.store, server, fight)
                key = f"isekai:duel:{server}:{fight.duel}"
                return [Reply("\n".join([*lines, (f"☠️ {dying[0]} is down and dying. {winner} (<@{fight.player_of(winner)}>), what do you do? Without an "
                                         f"answer <t:{int(now) + duels.CHOICE_LASTS}:R>, the dice decide.")]),
                              channel=fight.thread, buttons=(Button(f"Spare {dying[0]}"[:80], f"{key}:spare", "success"),
                                                             Button(f"Finish {dying[0]}"[:80], f"{key}:finish", "danger")))]
            if dying:                                        # both fell at once
                lines += duels.settle_dying(fight)
            return self._finish_duel(server, fight, winner, lines)

    def _practice_moves(self, server: str, fight, duel: dict, over: str | None) -> list[Reply]:
        """Whether a practice fight ends now. Nothing is counted; what it taught is remembered."""
        end = practice.ending(self.store, server, duel, fight, over, duels.MAX_ROUNDS)
        if end is None:
            return []
        duels.drop_duel(self.store, server, fight)
        learned = self._lessons(server, fight, [n for p, n in fight.fighters.items() if self._name(server, p) == n])
        return [Reply("\n".join([end, *learned, "Nothing real has changed. For another, use /practice."]),
                      channel=fight.thread, archive=True)]

    # --- the tournament -------------------------------------------------------------------------------
    def _members(self, server: str, party: str) -> list[tuple[str, str]]:
        members = self.store.load_party(server, party)["members"]
        return [(p, ch.name) for p in members if (ch := self.store.character_of(server, p))]

    def _tournament_step(self, server: str, party: str, thread: str) -> list[Reply]:
        """Move the tournament on when nothing else is happening: the format vote, the bracket reveal, the next
        match. Matches start only in a session, with their fighters here."""
        t = load_tournament(self.store, server, party)
        if t is None or t.done or self.store.load_fight(server, party) is not None:
            return []
        thread = thread or (self.store.load_party(server, party) or {}).get("thread") or ""
        out: list[Reply] = []
        if t.fmt is None:
            if not t.announced:
                t.announced = True
                save_tournament(self.store, server, t)
                buttons = tuple(Button(FORMAT_NAMES[f], f"isekai:tourney:{server}:{party}:{f}") for f in FORMAT_NAMES)
                out.append(Reply(VOTE_TEXT.format(name=t.name), channel=thread, buttons=buttons))
            return out
        if not t.revealed:
            t.revealed = True
            save_tournament(self.store, server, t)
            out += self._bracket(t, channel=thread)
        session = active_session(self.store, server, party)
        if session is None:
            return out
        gone = self._forfeits(server, t)
        out += self._with_prizes(_replies("\n".join(gone), channel=thread)) if gone else []
        if t.done:
            return out
        d, m = t.divisions[t.current], next_match(t)
        here_now = [p for p in m.players if p in session["players"]]
        friends = {p: d.seats[s] for s in m.seats for p in d.entrants().get(s, ())} if t.fmt == "rivals" else {}
        if len(friends) == 2 and len(here_now) < 2:
            away = duels.names_text([n for p, n in friends.items() if p not in here_now])
            return out + [Reply(f"⏸️ {duels.names_text(list(friends.values()))}'s match waits until {away} "
                                f"{'is' if len(here_now) else 'are'} here.", channel=thread)]
        if not here_now:
            return out + [Reply(f"⏸️ {d.seats[entry_and_foe(t)[0]]}'s match waits until they're here.", channel=thread)]
        try:
            if len(friends) == 2:
                fight = duels.start_bout(self.srd, self.store, server, party, thread, friends,
                                         match_reason(t, *friends.values()), self.rng, self.clock(), practice=True,
                                         kind="tournament")
            else:
                fight = start_fight(self.srd, self.store, server, party, match_spec(t), self.rng, self.clock(),
                                    players=set(here_now), kind="tournament")
        except FightError as e:
            log.warning("A tournament match on %s couldn't start: %s", server, e)
            return out
        return out + _replies(opening_text(fight), channel=thread)

    def _tourney_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        target_server, _, rest = custom_id.removeprefix("isekai:tourney:").partition(":")
        party, _, choice = rest.rpartition(":")
        t = load_tournament(self.store, server, party) if target_server == server and party else None
        if t is None:
            return [Reply("That tournament is over.", ephemeral=True)]
        session = active_session(self.store, server, party)
        entering = entrants(self.store, server, party)
        here = list(session["players"]) if session else []
        if player in here and player not in dict(entering):
            return [Reply("This one is for the newcomers: you watch from the stands.", ephemeral=True)]
        present = [p for p in here if p in dict(entering)]
        try:
            decided = vote_format(t, player, choice, present)
        except TournamentError as e:
            return [Reply(str(e), ephemeral=True)]
        if decided is None:
            save_tournament(self.store, server, t)
            counts = " · ".join(f"{FORMAT_NAMES[f]}: {sum(v == f for v in t.votes.values())}" for f in FORMAT_NAMES)
            return [Reply(f"🗳️ {self._name(server, player)} votes {FORMAT_NAMES[choice]}. ({counts})",
                          channel=(self.store.load_party(server, party) or {}).get("thread"))]
        make_divisions(t, entering)
        save_tournament(self.store, server, t)
        out = [Reply(f"{VOTE_TEXT.format(name=t.name)}\n✅ Decided: {FORMAT_NAMES[decided]}.", edit=True)]
        out += self._tournament_step(server, party, "")
        return out + self._round_prompt(server, party, "")

    def _round_prompt(self, server: str, party: str, thread: str) -> list[Reply]:
        """The round's prompt and its button, once per round."""
        fight = load_fight(self.store, server, party, self.clock())
        if fight is None or fight.announced:
            return []
        fight.announced = True
        hints = self._ability_hints(server, fight)
        save_fight(self.store, server, fight)
        buttons = (Button("What can I do?", f"isekai:fight:{server}:{party}:can", "success"),)
        if not fight.firm:
            buttons += (Button("Need more time (+2 min)", f"isekai:fight:{server}:{party}:more"),)
        to, image = thread or fight.thread, board_image(fight, faces=self._faces(server, fight))
        if image is None:
            return [*hints, Reply(f"{board_text(fight)}\n{round_prompt(fight)}", channel=to, buttons=buttons)]
        # Discord shows a message's words above its picture, so the clock and the buttons come in one below the board
        return [*hints, Reply("", channel=to, image=image), Reply(round_prompt(fight), channel=to, buttons=buttons)]

    def _remind(self, server: str, party: str, now: float) -> list[Reply]:
        """A raid's round is about to end: call those who haven't planned."""
        with self.store.locked():                    # a plan may be on its way in
            fight = load_fight(self.store, server, party, now)
            if fight is not None:
                drop_leavers(self.store, server, fight)
            players = to_remind(fight, now) if fight else []
            if not players:
                return []
            fight.reminded = True
            save_fight(self.store, server, fight)
        who = " ".join(f"<@{p}>" for p in players)
        return [Reply(f"⏰ {who} The round is about to end. What do you do? Without a plan you take "
                      "the Dodge action.", channel=fight.thread)]

    def _ability_hints(self, server: str, fight) -> list[Reply]:
        """At most one ability per fighter this round that they haven't tried, as a direct message (/tips off stops
        it). Marks them as given; the caller saves the fight."""
        out = []
        for player, name in fight.fighters.items():
            c, profile = fight.enc.combatants[name], load_profile(self.store, server, name)
            if not c.conscious or not tips_on(profile):
                continue
            tried = [*fight.used.get(name, []), *fight.hinted.get(name, [])]
            hint = ability_hint(self.srd, c.character, profile["learned"], tried)
            if hint is not None:
                fight.hinted.setdefault(name, []).append(hint[0])
                out.append(Reply(hint[1], dm=player))
        return out

    def _faces(self, server: str, fight) -> dict[str, bytes]:
        """The portraits of everyone on the board who has one. Being drawn counts as being used."""
        for name in fight.fighters.values():
            portraits.touch(self.store, server, name, self.clock())
        faces = portraits.portraits_of(self.store, self.gallery, server, list(fight.fighters.values()))
        if SENPAI in fight.enc.combatants:
            s = assigned(self.store.load_party(server, fight.party) or {}, self.senpai)
            if s and (png := house(senpai_key(s))):
                faces[SENPAI] = png
        return faces

    def _board_reply(self, server: str, fight, viewer: str, *, overlay=None, glow: bool = False, **kw) -> Reply:
        """A viewer's own board: the image, or the text board without Pillow."""
        image = board_image(fight, viewer, glow=glow, overlay=overlay, faces=self._faces(server, fight))
        return Reply("" if image else board_text(fight, viewer), image=image, **kw)

    def _my_fight(self, server: str, player: str):
        fight = fight_of(self.store, server, player, self.clock())
        if fight is None:
            raise BotError("You're not in a fight.")
        return fight

    def _fight_to_plan(self, server: str, player: str):
        """The player's fight, if it takes plans now: one given while a round plays out would be lost with it."""
        fight = self._my_fight(server, player)
        self._still_planning(server, fight)
        if (server, fight.party) in self._rounds:
            raise BotError("The round is playing out. Plan again when the next one is posted.")
        return fight

    def _add_step(self, server, player, step: dict) -> list[Reply]:
        fight, first = self._grow_plan(server, player, step)
        name = fight.fighters[player]
        steps = fight.plans[name]
        if fight.secret or hidden(fight, player):
            return [*self._has_a_plan(fight, name, first),
                    self._echo(server, fight, player, steps, ephemeral=True)]
        return [self._echo(server, fight, player, steps, channel=fight.thread)]

    def _grow_plan(self, server, player, step: dict, *, building: bool = False):
        """One more step. After a button the round waits for End turn, and the thread hears nothing yet; after a command it
        waits a moment. Returns the fight, and whether this is the first the thread would hear of a plan."""
        ready_at = self.clock() + self.command_grace if self.command_grace and not building else 0.0
        with self.store.locked():
            fight = self._fight_to_plan(server, player)
            name = fight.fighters[player]
            heard = fight.building.get(name, name in fight.plans)
            if building or name in fight.building:
                fight.building[name] = heard or not building
            add_step(self.store, server, fight, player, step, ready_at)
            if not fight.duel:                       # playing by command is playing: the session isn't silent
                self.store.update_session(server, fight.party, lambda s: s.update(last=self.clock()))
        return fight, not heard

    def _has_a_plan(self, fight, name: str, first: bool) -> list[Reply]:
        """All the thread hears of a private plan. Between duelists it is said once a round: a second time would tell
        that the plan changed."""
        return [Reply(f"📝 {name} has a plan.", channel=fight.thread)] if first or not fight.secret else []

    def _cmd_plan(self, server, player, text: str):
        """A plan in the player's own words, which nobody else sees."""
        fight = self._fight_to_plan(server, player)
        fighter_of(fight, player)
        words = " ".join(text.split())
        if not words:
            raise BotError("What do you do? Say it in your own words, like: I move to C4 and attack the goblin.")
        if getattr(self.dm.client, "offline", False):
            raise BotError(FIGHT_OFFLINE)
        self._plans.append(Turn(server, fight.party, fight.thread, (words[:PLAN_LIMIT],), plan=player, private=True))
        return [Reply("📝 Reading your plan… the answer comes as a direct message.", ephemeral=True)]

    def _echo(self, server: str, fight, player: str, steps: list[dict], **kw) -> Reply:
        """The plan's echo; with the opportunity-attack warning it carries Move anyway and Disengage first."""
        text = echo(fight, self.srd, player, steps)
        if fight.ready_at > self.clock() and everyone_planned(fight):
            text += "\nAdd more now, or the round plays in a moment."
        buttons = ()
        if warning(fight, self.srd, player, steps):
            base = f"isekai:fight:{server}:{fight.party}:{{}}:{player}:{fight.round}:{plan_digest(steps)}"
            buttons = (Button("Move anyway", base.format("anyway")), Button("Disengage first", base.format("disengage")))
        return Reply(text, buttons=buttons, **kw)

    def _cmd_move(self, server, player, square: str):
        return self._add_step(server, player, {"kind": "move", "square": square})

    def _cmd_attack(self, server, player, target: str, weapon: str | None = None):
        return self._add_step(server, player, {"kind": "attack", "target": target, "weapon": weapon})

    def _cmd_cast(self, server, player, spell: str, target: str | None = None, square: str | None = None,
                  slot: int | None = None):
        return self._add_step(server, player, {"kind": "cast", "spell": spell, "target": target, "square": square,
                                               "slot": slot})

    def _cmd_ability(self, server, player, name: str | None = None, target: str | None = None,
                     option: str | None = None, amount: int | None = None):
        """Add a class ability or Gift to the plan; without a name, the private list; a reaction's name with on or off
        switches it."""
        try:
            fight = self._my_fight(server, player)
        except BotError:
            fight = None
        ch = self._own_character(server, player)
        if fight is not None:
            ch = fight.enc.combatants[fight.fighters[player]].character      # what is left right now
        if not name:
            off = load_profile(self.store, server, ch.name)["reactions_off"]
            return _replies(abilities_text(self.srd, ch, off), ephemeral=True, code=True)
        try:
            reaction = find_reaction(self.srd, ch, name)
            if reaction is not None:
                return [Reply(switch_reaction(self.store, server, ch, reaction, option), ephemeral=True)]
            if fight is None:
                return [Reply(f"{find_ability(self.srd, ch, name).name} is for fights. Nothing was spent.",
                              ephemeral=True)]
        except ActionError as e:
            raise BotError(str(e)) from e
        return self._add_step(server, player, {"kind": "ability", "name": name, "target": target, "option": option,
                                               "amount": amount})

    def ability_choices(self, server: str, player: str, typed: str) -> list[str]:
        """The names Discord suggests while a player types /ability: their own character's, at most 25."""
        ch = self.store.character_of(server, player)
        if ch is None:
            return []
        names = [x.name for x in [*abilities_for(self.srd, ch), *reactions_of(self.srd, ch), ALLIES_GIFTS]]
        return [n for n in names if fold(typed) in fold(n)][:25]

    def _cmd_do(self, server, player, action: str, target: str | None = None):
        return self._add_step(server, player, do_step(action, target))

    def _cmd_bracket(self, server, player):
        """The party's tournament bracket, privately."""
        party = party_of(self.store, server, player)
        t = load_tournament(self.store, server, party["name"]) if party else None
        if t is None:
            raise BotError("Your party has no tournament yet: it opens at level 3.")
        return self._bracket(t, ephemeral=True)

    # --- the quest board (Plan 17) -------------------------------------------------------------------
    def _tend_quests(self, server: str, now: float) -> list[Reply]:
        """Quests that end by themselves: decided before a restart, everyone gone, or 30 minutes of silence. Threads that
        never came are given up on, and ended groups forgotten."""
        out = [r for q in quests.lapse_starting(self.store, server, now) for r in self._back_on_board(server, q)]
        waiting = {t.party for t in (*self._plans, *self._openings) if t.server == server}
        for quest in self.store.quests(server):
            name = quests.quest_name(quest["id"])
            if quest["kind"] == quests.RAID and quest["status"] == "open":
                group = quests.group_of(self.store, server, quest["id"]) or {}
                # everyone_here: the last one it waited for has died or retired
                if raids.call_ran_out(group, now) or raids.everyone_here(group):
                    out += self._settle_call(server, quest)
                continue
            if quest["status"] != "on" or name in waiting:
                continue
            group = quests.group_of(self.store, server, quest["id"]) or {"members": [], "thread": None}
            session, thread = self.store.load_session(server, name), group["thread"]
            if not quest["outcome"]:
                gone = not group["members"] or session is None
                if not gone and (now - session["last"] < self.settings.pause_minutes * 60 or (server, name) in self._rounds):
                    continue
                beaten = quest["kind"] == quests.RAID and quest.get("boss_fight") == "won"
                quests.end_quest(self.srd, self.store, server, quest["id"], "success" if beaten else "unfinished", now,
                                 self.rng)
                fight = load_fight(self.store, server, name, now)
                if fight is not None and not gone:               # it's lost, and the dying still roll
                    out += self._fight_over(server, fight, "enemy")
            late = quests.pay_quest(self.srd, self.store, server, quest["id"])
            if late:                                 # a restart came between the ending and the reward
                out += _replies(f"💰 The guild pays what it owes. {'; '.join(late)}.", channel=thread)
            out += self._close_quest(server, self.store.load_quest(server, quest["id"]), thread)
        quests.forget_groups(self.store, server)
        return out

    def _close_quest(self, server: str, quest: dict, thread: str) -> list[Reply]:
        self.batcher.drop(thread)
        ended = quests.close_quest(self.store, server, quest["id"], self.clock())
        return [Reply(quests.ending_text(ended), channel=thread), self._quest_post(server, ended)] if ended else []

    def quest_thread_created(self, server: str, quest_id: str, thread_id: str) -> list[Reply]:
        """The quest's thread is there: it begins, and the DM opens the scene on the next tick."""
        now = self.clock()
        lines = quests.begin_quest(self.store, server, quest_id, thread_id, now, self.rng)
        if lines is None:
            quest = self.store.load_quest(server, quest_id)
            return [Reply("This quest can't start now: it was given up, or someone has begun something else. See /quest "
                          "board.", channel=thread_id, archive=True),
                    *(self._back_on_board(server, quest) if quest else [])]
        group = quests.group_of(self.store, server, quest_id)
        for name in member_names(self.store, server, group):
            portraits.touch(self.store, server, name, now)
        self._openings.append(Turn(server, group["name"], thread_id, opening=True))
        return [*_replies("\n".join(lines), channel=thread_id),
                self._quest_post(server, self.store.load_quest(server, quest_id))]

    def quest_abandoned(self, server: str, quest_id: str) -> list[Reply]:
        """Its thread couldn't be made."""
        quests.quest_abandoned(self.store, server, quest_id)
        quest = self.store.load_quest(server, quest_id)
        return [Reply("The quest couldn't start: I couldn't open a thread for it. Ask an admin to run /admin setup, then "
                      "try again.", ephemeral=True), *self._back_on_board(server, quest)]

    def _back_on_board(self, server: str, quest: dict) -> list[Reply]:
        """The posts that change when a quest couldn't start: its own, a raid's call, and the adventures its raiders
        have their seats in again."""
        group = quests.group_of(self.store, server, quest["id"]) or {}
        others = [q for i in group.get("rejoined", []) if (q := self.store.load_quest(server, i))]
        return [*self._call_post(server, quest), *(self._quest_post(server, q) for q in (quest, *others))]

    def quest_posted(self, server: str, quest_id: str, message_id: str) -> None:
        """The adapter put the quest's post up: remember it, to edit it later."""
        with self.store.locked():
            quest = self.store.load_quest(server, quest_id)
            if quest is not None:
                self.store.save_quest(server, {**quest, "message": message_id})

    def quest_post(self, server: str, quest_id: str) -> Reply | None:
        """The quest's post as it should read now, for the adapter: presses can cross, and the last edit must be right."""
        quest = self.store.load_quest(server, quest_id)
        return self._quest_post(server, quest) if quest is not None else None

    # --- calling a raid together (Plan 18)
    def _call_raid(self, server: str, player: str) -> list[Reply]:
        group = raids.call_raid(self.store, server, player, self.clock(), self._no_new_quests(server))
        quest = self.store.load_quest(server, group["quest"])
        return [Reply("You've called the raid together, and you're marked as here.", ephemeral=True),
                *self._call_post(server, quest)]

    def _answer_call(self, server: str, player: str, quest_id: str) -> list[Reply]:
        _, everyone = raids.answer_call(self.store, server, player, quest_id, self.clock())
        quest = self.store.load_quest(server, quest_id)
        said = Reply("You're here. Stay close: it starts soon.", ephemeral=True)
        return [said, *(self._settle_call(server, quest) if everyone else self._call_post(server, quest))]

    def _settle_call(self, server: str, quest: dict) -> list[Reply]:
        """The call is over: the raid sets out, or is called off. Nothing if another press has just settled it."""
        group = quests.group_of(self.store, server, quest["id"]) or {"members": []}
        elsewhere = {g["quest"] for p in group["members"] if (g := quest_group(self.store, server, p))}
        going = raids.settle_call(self.store, server, quest["id"], self.clock())
        if going == []:
            return []
        quest = self.store.load_quest(server, quest["id"])
        out = self._call_post(server, quest)
        if going:
            others = [q for i in sorted(elsewhere) if (q := self.store.load_quest(server, i))["status"] == "open"]
            out += [self._begin_now(server, quest, ephemeral=True), self._quest_post(server, quest),
                    *(self._quest_post(server, q) for q in others)]
        return out

    def _call_post(self, server: str, quest: dict) -> list[Reply]:
        """The post of the raid's call as it should read now, if there was one."""
        group = quests.group_of(self.store, server, quest["id"]) or {}
        if group.get("call"):
            return [Reply(raids.call_text(self.store, server, group), call=quest["id"], server=server,
                          buttons=(Button("I'm here", f"isekai:quest:{server}:{quest['id']}:here", "success"),),
                          message_id=group["call"]["message"])]
        over = group.get("call_over")
        return [Reply(over["text"], call=quest["id"], server=server, message_id=over["message"])] if over else []

    def call_post(self, server: str, quest_id: str) -> Reply | None:
        """The call's post as it should read now, for the adapter: presses can cross. None once the group is gone."""
        quest = self.store.load_quest(server, quest_id)
        return next(iter(self._call_post(server, quest)), None) if quest else None

    def call_posted(self, server: str, quest_id: str, message_id: str) -> None:
        raids.call_posted(self.store, server, quest_id, message_id)

    def _call_gone(self, server: str, quest: dict, group: dict | None, why: str) -> list[Reply]:
        """The raid's group is gone while it was being called: say so in the call's post."""
        call = (group or {}).get("call")
        return [Reply(f"📣 The call for **{quest['title']}** is over: {why}.", call=quest["id"], server=server,
                      message_id=call["message"])] if call and call["message"] else []

    def _leave_raid(self, server: str, player: str) -> list[Reply]:
        """Give up a seat. If the others were only waiting for this one, the call is settled."""
        before = raid_seat(self.store, server, player)
        raid = quests.leave_raid(self.store, server, player)
        out = [Reply(f"You've left {raid['title']}.", ephemeral=True), self._quest_post(server, raid)]
        group = quests.group_of(self.store, server, raid["id"])
        if group is None:
            return [*out, *self._call_gone(server, raid, before, "everyone has left")]
        if raids.everyone_here(group):
            return [*out, *self._settle_call(server, raid)]
        return [*out, *(self._call_post(server, raid) if group.get("call") else [])]

    def _begin_now(self, server: str, quest: dict, **kw) -> Reply:
        return Reply(f"📜 {quest['title']} begins. Its thread is opening now.", thread=quest["title"], quest=quest["id"],
                     server=server, **kw)

    def _join_quest(self, server: str, player: str, quest_id: str, *, sure: bool = False) -> list[Reply]:
        """A Join press or /quest take. A Deadly one asks first."""
        quest = quests.may_join(self.store, server, player, quest_id)
        who = self._name(server, player)
        if (quest["difficulty"] == "deadly" or quest["kind"] == quests.RAID) and not sure:
            key = f"isekai:quest:{server}:{quest_id}"
            warning = (f"⚔️ **{quest['title']}** is a raid. Whoever falls is out cold until someone heals them or the "
                       f"fight is won. If the whole raid falls, {who} can die for good, items and all. (That's a "
                       "house rule.)"
                       if quest["kind"] == quests.RAID else
                       f"☠ **{quest['title']}** is Deadly. If {who} falls and doesn't get up, {who} dies for good, items "
                       "and all. Leaving a fight while still standing saves them, but gives up the quest and its reward.")
            return [Reply(warning,
                          ephemeral=True, buttons=(Button("I'm sure", f"{key}:sure:{player}", "danger"),
                                                   Button("Not today", f"{key}:no:{player}")))]
        group, starts = quests.join_quest(self.store, server, player, quest_id, self.clock(), self._no_new_quests(server))
        post = self._quest_post(server, self.store.load_quest(server, quest_id))
        if starts:
            return [self._begin_now(server, quest, ephemeral=not sure, edit=sure), post]
        n, (fewest, most) = len(group["members"]), quests.SEATS[quest["kind"]]
        if quest["kind"] == quests.RAID:
            ready = ("Anyone in it can press Call everyone." if n >= fewest else
                     f"It can be called together once {fewest} are in.")
        else:
            ready = "Anyone in it can press Start." if n >= fewest else f"It can start with {fewest}."
        return [Reply(f"You're in for {quest['title']}: {n} of {most}. {ready} /quest leave gives up your place.",
                      ephemeral=True, edit=sure), post]

    def _quest_press(self, server: str, player: str, custom_id: str) -> list[Reply]:
        target, _, rest = custom_id.removeprefix("isekai:quest:").partition(":")
        quest_id, _, choice = rest.partition(":")
        choice, _, owner = choice.partition(":")
        if target != server or (owner and owner != player):
            return [Reply("That isn't your choice to make.", ephemeral=True)]
        try:
            if choice == "no":
                return [Reply("Left on the board.", edit=True)]
            if choice == "start":
                mine = quest_group(self.store, server, player)
                if mine is None or mine["quest"] != quest_id:
                    raise BotError("Only someone who has joined can start it. Press Join first.")
                return self._cmd_quest_start(server, player)
            if choice == "leave":
                seat = raid_seat(self.store, server, player)
                if seat is None or seat["quest"] != quest_id:
                    raise BotError("You haven't joined this raid.")
                return self._leave_raid(server, player)
            if choice == "here":
                return self._answer_call(server, player, quest_id)
            if choice == "call":
                seat = raid_seat(self.store, server, player)
                if seat is None or seat["quest"] != quest_id:
                    raise BotError("Only someone who has joined the raid can call it. Press Join first.")
                return self._call_raid(server, player)
            return self._join_quest(server, player, quest_id, sure=choice == "sure")
        except (BotError, GiftError) as e:
            return [Reply(str(e), ephemeral=True)]

    def _cmd_quest_take(self, server, player, name: str):
        return self._join_quest(server, player, quests.named(self.store, server, name)["id"])

    def _cmd_quest_start(self, server, player):
        if quest_group(self.store, server, player) is None and raid_seat(self.store, server, player) is not None:
            return self._call_raid(server, player)
        group = quests.start_group(self.store, server, player, self.clock(), self._no_new_quests(server))
        quest = self.store.load_quest(server, group["quest"])
        return [self._begin_now(server, quest, ephemeral=True), self._quest_post(server, quest)]

    def _cmd_quest_leave(self, server, player):
        if quest_group(self.store, server, player) is None and raid_seat(self.store, server, player) is not None:
            return self._leave_raid(server, player)
        quest = quests.leave_quest(self.store, server, player, self.clock())
        out = [Reply(f"You've left {quest['title']}.", ephemeral=True)]
        group = quests.group_of(self.store, server, quest["id"])
        if quest["status"] == "on" and group["members"]:
            out.append(Reply(f"🚪 {self._name(server, player)} has left the quest.", channel=group["thread"]))
        return [*out, self._quest_post(server, self.store.load_quest(server, quest["id"]))]

    def _cmd_admin_quest_add(self, server, player, **quest):
        made = quests.add_quest(self.store, server, quest, f"admin:{player}", self.clock())
        return [Reply(f"📜 {made['title']} is on the board.", ephemeral=True), self._quest_post(server, made)]

    def _cmd_admin_quest_remove(self, server, player, name: str):
        groups = {p["quest"]: p for p in self.store.parties(server) if "quest" in p}
        gone = quests.remove_quest(self.store, server, name, self.clock())
        return [Reply(f"📜 {gone['title']} is off the board.", ephemeral=True), self._quest_post(server, gone),
                *self._call_gone(server, gone, groups.get(gone["id"]), "it was taken down")]

    def quest_choices(self, server: str, current: str) -> list[str]:
        """The titles on the board that hold what's been typed."""
        found = [q["title"] for q in quests.on_board(self.store, server)]
        return [t for t in found if current.casefold() in t.casefold()][:25]

    def _no_new_quests(self, server: str) -> str:
        """Why no quest can be written or started now, or ""."""
        if getattr(self.dm.client, "offline", False):
            return "the DM isn't connected"
        if quests.stopped(self.store, server, self.settings, self.clock()):
            return "quests have used their part of this month's AI limit"
        return ""

    def _quest_post(self, server: str, quest: dict) -> Reply:
        key, buttons = f"isekai:quest:{server}:{quest['id']}", ()
        if quest["status"] == "open":
            buttons = (Button("Join", f"{key}:join", "success"),)
            group = quests.group_of(self.store, server, quest["id"])
            if quest["kind"] == quests.RAID:
                buttons += (Button("Leave", f"{key}:leave"),) if group else ()
                if group and len(group["members"]) >= raids.FEWEST:
                    buttons += (Button("Call everyone", f"{key}:call"),)
            elif group and len(group["members"]) >= quests.SEATS["adventure"][0]:
                buttons += (Button("Start", f"{key}:start"),)
        return Reply(quests.post_text(self.store, server, quest), board=quest["id"], server=server, buttons=buttons,
                     message_id=quest["message"])

    def _cmd_quest_board(self, server, player):
        """What's on the board, privately. Looking is what fills its empty places, once a day."""
        now = self.clock()
        gone = quests.expire(self.store, server, now)
        lines = ["📜 **The Adventurers' Guild**"]
        mine = quest_group(self.store, server, player)
        if mine is not None:
            on = self.store.load_quest(server, mine["quest"])["status"] == "on"
            lines.append(f"Your quest: **{mine['title']}**, " + (f"under way in <#{mine['thread']}>." if on else
                                                                 "waiting to start.") + " /quest leave gives it up.")
        seat = raid_seat(self.store, server, player)
        if seat is not None:
            lines.append(f"You have a seat in the raid **{seat['title']}**. " +
                         ("/quest leave gives it up." if mine is None else "Its Leave button gives it up."))
        shown = len(lines)
        for q in quests.on_board(self.store, server):
            lines.append(f"• **{q['title']}** · {quests.headline(q)} · {quests.seats_text(self.store, server, q)}\n  "
                         f"{q['hook']} {quests.danger(q)}")
        if len(lines) == shown:
            lines.append("The board is empty.")
        if quests.wanted(self.store, server, now):
            why = self._no_new_quests(server)
            if why:
                lines.append(f"No new quests are being written: {why}.")
            elif quests.needs_restock(self.store, server, now):
                self._plans.append(Turn(server, "", "", board=True))
                lines.append("✍️ New quests are being written. Look again in a minute.")
        # every post, so a channel made (or made again) since they were written fills up
        return _replies("\n".join(lines), ephemeral=True) + [
            self._quest_post(server, q) for q in (*gone, *quests.on_board(self.store, server))]

    def _write_board(self, server: str) -> list[Reply]:
        places = quests.claim_restock(self.store, server, self.clock())
        if not places:
            return []
        try:
            written = self.dm.write_quests(server, places, quests.titles(self.store, server),
                                           quests.next_boss(self.store, server))
        except (DMClientError, ValueError) as e:
            log.warning("No quests were written on %s: %s", server, e)
            written = None
        if not written:
            quests.restock_failed(self.store, server, self.clock())
            return []
        return [self._quest_post(server, q) for q in quests.restock(self.store, server, written, self.clock())]

    # --- places (Plan 16b) ---------------------------------------------------------------------------
    def _own_party(self, server: str, player: str) -> dict:
        party = playing_with(self.store, server, player)
        if party is None:
            raise BotError("You're not in a party. Make one with /party create, or ask a leader for an invite.")
        return party

    def _scene_reply(self, name: str, png: bytes, **where) -> Reply:
        from isekai_dm.present.pixels import enlarge
        return Reply(f"🖼️ **{name}**", image=enlarge(png), image_name="place.png", **where)

    def _was_shown(self, server: str, party: str, picture: str) -> None:
        """The DM shows a picture once a session; /look shows it any time."""
        self.store.update_session(server, party, lambda s: s.update(shown=[*s.get("shown", []), picture]))

    def _start_scene(self, server: str, party: dict, key: str, asker: str = "") -> scenes.SceneJob | None:
        with self.store.locked():
            job = scenes.ask_scene(self.store, server, party["name"], key, self.settings, self.clock(),
                                   thread=party.get("thread") or "", asker=asker)
            if job:
                self._painting.add(job.id)
            return job

    def _with_scene(self, server: str, party: str, thread: str, out: list[Reply]) -> list[Reply]:
        """A DM turn's posts, with the place it wants shown: its picture now, or a painting to make once these are
        sent. When there can't be one, nobody is told: the story stands on its own."""
        key = self.dm.take_scene(server, party)
        if key is None or not out or self.painter is None:
            return out
        place, session = self.store.load_place(server, key), self.store.load_session(server, party)
        if place is None or session is None:
            return out
        if place["picture"]:
            png = None if place["picture"] in session.get("shown", []) else scenes.scene_of(self.gallery, server, place)
            if png is None:
                return out
            self._was_shown(server, party, place["picture"])
            return [*out, self._scene_reply(place["name"], png, channel=thread)]
        try:
            job = self._start_scene(server, {"name": party, "thread": thread}, key)
        except BotError as e:
            log.info("No scene of %s: %s", key, e)
            return out
        return [*out[:-1], replace(out[-1], job=job)] if job else out

    def _paint_scene(self, job: scenes.SceneJob) -> list[Reply]:
        where = {"channel": job.thread} if job.thread else {"ephemeral": True}
        try:
            png = scenes.paint_scene(self.store, self.gallery, self.painter, self.settings, job, self.clock())
        except BotError as e:
            alert = self._purse_alert(job.server) if isinstance(e, portraits.PurseEmpty) else []
            return [*([Reply(f"🎨 {e}", ephemeral=True)] if job.asker else []), *alert]
        finally:
            self._painting.discard(job.id)
        self._purse_told.pop(job.server, None)
        if png is None:
            return [Reply("🎨 That place has changed since you asked. Look again.", ephemeral=True)] if job.asker else []
        if job.party:
            self._was_shown(job.server, job.party, job.id)
        return [self._scene_reply(job.name, png, **where)]

    def _cmd_look(self, server, player):
        """What's around the party: its place's picture and words. The first to look has it painted for everyone."""
        party = self._own_party(server, player)
        text = around(self.store, server, party["name"])
        if not text:
            return [Reply("👀 The DM hasn't said where you are yet.", ephemeral=True)]
        key = self.store.load_travels(server, party["name"])["here"]
        text, shown = f"👀 {text}", {}
        png = scenes.scene_of(self.gallery, server, self.store.load_place(server, key))
        if png:
            from isekai_dm.present.pixels import enlarge
            shown = {"image": enlarge(png), "image_name": "place.png"}
        elif self.painter is not None:
            try:
                shown = {"job": self._start_scene(server, party, key, asker=player)}
                text += ("\n🎨 The artist is painting it for your party. It takes up to a minute." if shown["job"]
                         else "\n🎨 Its picture can't be fetched just now. Try again in a while.")
            except BotError as e:
                text += f"\n🎨 {e}"
        *first, last = _replies(text, ephemeral=True)
        return [*first, replace(last, **shown)]

    def _cmd_admin_place_edit(self, server, player, name: str, look: str):
        place = edit_look(self.store, server, name, look, self.clock())
        return [Reply(f"🗺️ {place['name']} now reads: {place['look']} Its picture stays as it is; /admin place repaint "
                      "makes a new one.", ephemeral=True)]

    def _cmd_admin_place_repaint(self, server, player, name: str):
        if self.painter is None:
            raise BotError(portraits.NO_ARTIST)
        key = place_key(place_named(self.store, server, name)["name"])
        with self.store.locked():
            job = scenes.ask_repaint(self.store, server, key, self.settings, self.clock(), asker=player)
            self._painting.add(job.id)
        return [Reply(portraits.AT_WORK, ephemeral=True, job=job)]

    def _cmd_admin_place_undo(self, server, player, name: str):
        place, picture = undo_change(self.store, server, name, self.clock())
        scenes.drop(self.gallery, server, [picture])
        return [Reply(f"🗺️ {place['name']} is as it was before its last change: {place['look']}", ephemeral=True)]

    def _cmd_admin_place_remove(self, server, player, name: str):
        place, pictures = remove_place(self.store, server, name, self.clock())
        scenes.drop(self.gallery, server, pictures)
        return [Reply(f"🗺️ {place['name']} is off every map, and its pictures are deleted.", ephemeral=True)]

    def _known_places(self, server: str, party: str) -> tuple[dict, dict, dict[str, str]]:
        """(every place, the party's travels, the known places with something known inside them, by key)."""
        places, travels = self.store.places(server), self.store.load_travels(server, party)
        known = {k: v for k, v in travels["known"].items() if k in places}
        holding = {holder_known(places, known, k) for k in known}
        return places, {**travels, "known": known}, {k: places[k]["name"] for k in places if k in holding}

    def map_choices(self, server: str, player: str, text: str) -> list[str]:
        party = playing_with(self.store, server, player)
        if party is None:
            return []
        holding = self._known_places(server, party["name"])[2]
        return [n for n in holding.values() if text.casefold() in n.casefold()][:25]

    def _cmd_map(self, server, player, place: str | None = None, view: str | None = None):
        """What the party knows of the world, or of the inside of one place. Only the player sees it."""
        places, travels, holding = self._known_places(server, self._own_party(server, player)["name"])
        if not travels["known"]:
            return [Reply("🗺️ No places on your map yet. They appear as you travel.", ephemeral=True)]
        within = place_key(place) if place and place.strip() else None
        if within and within not in holding:
            name = places[within]["name"] if within in travels["known"] else place.strip()[:40]
            there = f" You can look inside: {', '.join(holding.values())}." if holding else ""
            return [Reply(f"🗺️ There's nothing on your map inside {name}.{there}", ephemeral=True)]
        page = map_layout(places, travels["known"], travels["here"], within)
        if view != "text":
            try:
                from isekai_dm.present.map_image import map_image
            except ImportError:                      # no Pillow: the map in words
                pass
            else:
                inside = [n for k, n in holding.items() if k in {s.key for s in page.spots}]
                more = f" There's a map of the inside of {', '.join(inside)}: /map place." if inside else ""
                return [Reply(f"🗺️ {page.title}.{more}", ephemeral=True, image=map_image(page), image_name="map.png")]
        return _replies(map_text(page), ephemeral=True)

    def _bracket(self, t, **kw) -> list[Reply]:
        """The bracket in words, and in pictures once the arena is painted: one for each member who fights alone."""
        out = _replies(bracket_text(t), **kw)
        if house("arena") is None:
            return out
        from isekai_dm.present.bracket_image import bracket_image
        pictures = [png for n in range(len(t.divisions)) if (png := bracket_image(t, n))]
        if pictures:
            out[-1] = replace(out[-1], image=pictures[0], image_name="bracket.png")
        return out + [Reply("", image=png, image_name="bracket.png", **kw) for png in pictures[1:]]

    def _with_items(self, replies: list[Reply], items: list[Item]) -> list[Reply]:
        """The same posts, with a strip of these things under the last, if any has a picture."""
        if not replies or not any(house(item_key(i)) for i in items):
            return replies
        from isekai_dm.present.item_image import item_strip
        return [*replies[:-1], replace(replies[-1], image=item_strip(self.srd, items), image_name="treasure.png")]

    def _with_cards(self, server: str, posts: list[Reply], ups: list) -> list[Reply]:
        """A milestone's posts with everyone's cards under the last line about it, then each player's own card and
        Status Update, privately. Without the pictures if they can't be drawn."""
        cards, together = {}, None
        if ups:
            try:
                from isekai_dm.present import level_card
                faces = portraits.portraits_of(self.store, self.gallery, server, [u.name for u in ups])
                cards = {u.player: level_card.level_card(self.srd, u.before, u.after, faces.get(u.name), u.awakened)
                         for u in ups}
                together = level_card.party_cards(list(cards.values()))
            except Exception:                            # a picture must never cost them their level-up
                log.exception("Couldn't draw the level-up cards on %s", server)
                cards = {}
        lines = {f"⬆️ {u.name} reaches level {u.level}." for u in ups} | {f"🌀 {u.name}'s Gift awakens." for u in ups}
        at = max((n for n, r in enumerate(posts) if r.text in lines), default=None)
        if together and at is not None:
            posts = [*posts[:at], replace(posts[at], image=together, image_name="level-up.png"), *posts[at + 1:]]
        own = [r for u in ups for r in (
            *([Reply("", dm=u.player, image=cards[u.player], image_name="level-up.png")] if u.player in cards else []),
            *_replies(u.update, dm=u.player))]
        return [*posts, *own]

    def _with_prizes(self, replies: list[Reply]) -> list[Reply]:
        """The same posts, with the prizes just won under the last one that names a prize."""
        given, self._prizes = self._prizes, []
        at = max((n for n, r in enumerate(replies) if "🎁" in r.text), default=None)
        return replies if at is None else [*self._with_items(replies[:at + 1], given), *replies[at + 1:]]

    def _cmd_senpai(self, server, player, swap: bool = False):
        """Who looks after the party, or (its leader, once) someone else."""
        if not swap:
            mine = senpai_text(self.store, server, player, self.senpai)
            return self._with_face(_replies(mine, ephemeral=True), party_of(self.store, server, player))
        new = swap_senpai(self.store, server, player, self.senpai)
        party = party_of(self.store, server, player)
        line = f"🌸 {new.title} looks after {party['name']} from now on. {new.personality}"
        self.store.append_log(server, party["name"], self.clock(), "note", "bot", line)
        return self._with_face(_replies(line), self.store.load_party(server, party["name"]))

    def _with_face(self, replies: list[Reply], party: dict) -> list[Reply]:
        """The party's Senpai's picture under what's said of them, once it's been painted."""
        s = assigned(party, self.senpai)
        png = house(senpai_key(s)) if s else None
        if png is None:
            return replies
        from isekai_dm.present.pixels import enlarge
        return [*replies[:-1], replace(replies[-1], image=enlarge(png), image_name="senpai.png")]

    def _cmd_board(self, server, player, view: str | None = None):
        """Your own board, privately: the image with the teaching overlays for your plan, or `view="text"`."""
        fight = self._my_fight(server, player)
        name = fight.fighters[player]
        if view == "text":
            return [Reply(board_text(fight, name), ephemeral=True)]
        overlay = None
        if fight.enc.combatants[name].conscious:
            from isekai_dm.present.board_overlay import overlay_for
            overlay = overlay_for(fight.enc, self.srd, name, fight.plans.get(name))
        return [self._board_reply(server, fight, name, overlay=overlay, glow=True, ephemeral=True)]