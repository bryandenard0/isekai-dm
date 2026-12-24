"""The welcome dry run: what greets a new player, as it would be posted, then a ticket opened, one too many, and one
closed. It needs the `bot` extra, because the command list is made from the bot's own commands. No key, and no cost."""
from __future__ import annotations

import random

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.notices import TICKET_DESK, command_posts, notice_posts, patch_notes, read_notice
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.tickets import KINDS
from isekai_dm.cli_bot import SERVER, DemoClock
from isekai_dm.srd import load_srd


def _posts(channel: str, posts: list[str], buttons: str = "") -> None:
    print(f"=== #{channel} ===\n")
    print("\n\n--- next message ---\n\n".join(posts))
    print(f"\n{buttons}\n" if buttons else "")


def _show(replies: list[Reply]) -> None:
    for r in replies:
        where = ("(#isekai-admin, edited) " if r.message_id else "(#isekai-admin) ") if r.admin else (
            "(only you) " if r.ephemeral else "(thread, edited) " if r.edit else "(thread) ")
        if r.lock:
            print(f"(locked) <#{r.lock}>")
        else:
            print(where + r.text + "".join(f"  [{b.label}]" for b in r.buttons))


def welcome_dry_run() -> None:
    from isekai_dm.bot.discord_app import IsekaiBot
    s = Settings()
    core = BotCore(SqliteStore(), load_srd(), s, clock=DemoClock(), rng=random.Random(1))
    _posts(s.welcome_channel, notice_posts(read_notice(s.welcome_file)[0]), "[Wake in the White Void]")
    _posts(s.faq_channel, notice_posts(read_notice(s.faq_file)[0]))
    _posts(s.commands_channel, command_posts(IsekaiBot(core, s).tree))
    _posts(s.tickets_channel, [TICKET_DESK], "  ".join(f"[{label}]" for label in KINDS.values()))
    _posts(s.patch_notes_channel, [body for _title, body in patch_notes(read_notice(s.patch_notes_file)[0])[:1]])

    def send(kind: str, thread: str, words: str) -> None:
        [r] = core.ticket_sent(SERVER, "u1", kind)
        print(f'(new private thread: "{r.private_thread}", with <@u1>)')
        print(f"(thread) {words}")
        _show(core.ticket_thread_created(SERVER, r.ticket, thread))
        core.ticket_noticed(SERVER, r.ticket, f"9{r.ticket}")

    print("=== A ticket ===")
    send("broken", "501", "My sword vanished after I gave Mira a potion.")
    print("\n=== One too many ===")
    send("rules", "502", "Can I hide behind a friend?")
    send("story", "503", "I'd like to change my goal.")
    print("> /ticket open")
    _show(core.command(SERVER, "u1", "ticket_open", kind="private"))
    print("\n=== Closing it ===")
    print("(someone else presses Close)")
    _show(core.button(SERVER, "u2", f"isekai:ticket:{SERVER}:close:1"))
    print("(an admin presses Close)")
    _show(core.button(SERVER, "u9", f"isekai:ticket:{SERVER}:close:1", is_admin=True))
    print("\n=== What's still open ===\n> /admin tickets")
    _show(core.command(SERVER, "u9", "admin_tickets", is_admin=True))
