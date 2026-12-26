from pathlib import Path

import pytest

from isekai_dm.bot.config import MissingToken, Settings

ROOT = Path(__file__).resolve().parents[1]


def test_settings_from_env():
    s = Settings.from_env({"DISCORD_TOKEN": "abc"})
    assert s.discord_token == "abc"
    assert (s.batch_seconds, s.batch_max_seconds, s.pause_minutes) == (4, 12, 30)
    assert s.database_url == "sqlite:///isekai.db" and s.adventures_channel == "adventures"
    s = Settings.from_env({"BATCH_SECONDS": "2", "DATABASE_URL": "postgresql://x/y", "ADVENTURES_CHANNEL": "quests"})
    assert s.batch_seconds == 2 and s.database_url == "postgresql://x/y" and s.adventures_channel == "quests"


def test_missing_token_message():
    with pytest.raises(MissingToken, match=r"Set DISCORD_TOKEN \(see .env.example\)."):
        Settings.from_env({}).require_token()


def test_env_example_has_no_values():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("DISCORD_TOKEN=") for line in lines)
    for line in lines:
        assert not line.strip() or line.startswith("#") or line.endswith("="), line
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


# --- Task 3: ready-made characters --------------------------------------------------------------

def test_pregen_builds_each(srd):
    from isekai_dm.bot.pregens import PREGENS, build_pregen
    from isekai_dm.present.status import render_status
    assert sorted(PREGENS) == ["goro", "kaito", "mei", "mira", "rin", "sora"]
    for key in PREGENS:
        ch = build_pregen(srd, key)
        assert ch.name.lower() == key and ch.level == 1
        assert "STATUS" in render_status(srd, ch)
    assert build_pregen(srd, "rin").prepared_spells


def test_pregen_takes_a_gift_from_the_pool(srd):
    import random

    from isekai_dm.bot.pregens import take_pregen
    from isekai_dm.bot.store import SqliteStore
    from isekai_dm.gifts.parts import RANKS
    store = SqliteStore()
    ch, offers = take_pregen(srd, store, "s1", "u1", "Kaito", random.Random(1))
    assert len(offers) == 3
    best = max(offers, key=lambda g: RANKS.index(g.rank))
    assert ch.gift_id == best.id
    assert store.character_of("s1", "u1") == ch
    pool = store.load_pool("s1")
    assert pool.gift_of("Kaito") == best.id and pool.offers == {}


def test_one_character_per_player(srd):
    import random

    from isekai_dm.bot import BotError
    from isekai_dm.bot.pregens import take_pregen
    from isekai_dm.bot.store import SqliteStore
    store = SqliteStore()
    take_pregen(srd, store, "s1", "u1", "kaito", random.Random(1))
    with pytest.raises(BotError, match="already play Kaito"):
        take_pregen(srd, store, "s1", "u1", "mira", random.Random(2))
    with pytest.raises(BotError, match="Kaito is already played"):
        take_pregen(srd, store, "s1", "u2", "Kaito", random.Random(3))
    with pytest.raises(BotError, match="Choose one of: Goro, Kaito, Mei, Mira, Rin, Sora"):
        take_pregen(srd, store, "s1", "u2", "Bob", random.Random(3))
    take_pregen(srd, store, "s2", "u2", "Kaito", random.Random(4))  # another server is another world


# --- Task 7: the bot core -------------------------------------------------------------------------

class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def core(srd):
    import random

    from isekai_dm.bot.core import BotCore
    from isekai_dm.bot.store import SqliteStore
    clock = Clock()
    c = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1))
    c.clock_ = clock
    return c


def _party(core):
    """Kaito (u1) leads Lanterns in thread t9, with Mira (u2) joined: a session can start with both here."""
    core.command("g", "u1", "pregen", name="Kaito")
    core.command("g", "u2", "pregen", name="Mira")
    [r] = core.command("g", "u1", "party_create", name="Lanterns")
    core.thread_created("g", "Lanterns", "t9")
    core.command("g", "u1", "party_invite", invitee="u2")
    core.command("g", "u2", "party_join", name="Lanterns")
    return r


def test_party_create_asks_for_a_thread(core):
    r = _party(core)
    assert r.thread == "Lanterns" and "Party Lanterns created" in r.text
    assert core.store.load_party("g", "Lanterns")["thread"] == "t9"


def test_status_is_private(core):
    core.command("g", "u1", "pregen", name="Kaito")
    [card, words] = core.command("g", "u1", "status")
    assert card.ephemeral and "STATUS · Kaito" in card.alt and words.ephemeral and "🌀" in words.text
    [r] = core.command("g", "u7", "status")
    assert r.ephemeral and "/character pregen" in r.text


def test_refusals_are_private(core):
    [r] = core.command("g", "u1", "party_join", name="Nowhere")
    assert r.ephemeral and "no party called Nowhere" in r.text


def test_the_bot_stays_quiet(core):
    _party(core)
    assert core.message("g", "u1", "elsewhere", "hello?") == []
    assert core.message("g", "u1", "t9", "anyone?") == []         # no session yet
    core.clock_.now = 100.0
    assert core.tick(["g"]) == []
    assert core.store.read_log("g", "Lanterns") == []


def test_a_burst_gets_one_dm_turn_and_everything_is_logged(core):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result
    core.dm.client = client = ScriptedClient([text_result("Morning mist over the harbor.", Usage(10, 5)),
                                              text_result("The door groans open.", Usage(10, 5))])
    _party(core)
    core.command("g", "u2", "here")
    r, _senpai = core.command("g", "u1", "session_start")
    assert "Session started for Lanterns with Kaito, Mira" in r.text and not r.ephemeral
    assert "the DM opens the scene there" in r.text
    [r] = core.tick(["g"])                                         # the opening scene
    assert r.channel == "t9" and r.text == "Morning mist over the harbor."
    for i, (who, text) in enumerate((("u1", "I open the door"), ("u2", "I follow"), ("u1", "quietly"))):
        core.clock_.now = float(i)
        assert core.message("g", who, "t9", text) == []
    assert [e.text for e in core.store.read_log("g", "Lanterns") if e.kind == "chat"] == [
        "I open the door", "I follow", "quietly"]
    core.clock_.now = 5.9
    assert core.tick(["g"]) == []
    core.clock_.now = 6.0
    [r] = core.tick(["g"])
    assert r.channel == "t9" and r.text == "The door groans open."
    text = client.requests[1].messages[0]["content"]
    assert "Kaito: I open the door\nMira: I follow\nKaito: quietly" in text
    assert "DM: Morning mist over the harbor." in text and text.count("I open the door") == 1
    assert core.store.read_log("g", "Lanterns")[-1].kind == "dm"
    [r] = core.command("g", "u1", "session_end")
    assert r.text.startswith("🌙 Session ended")
    assert core.message("g", "u1", "t9", "hello?") == []


def test_without_a_key_the_dm_is_offline(core):
    from isekai_dm.ai.client import OFFLINE_TEXT, AnthropicClient, OfflineClient
    from isekai_dm.bot.core import make_client
    assert isinstance(core.dm.client, OfflineClient)
    assert isinstance(make_client(Settings()), OfflineClient)
    assert isinstance(make_client(Settings(anthropic_api_key="sk-test")), AnthropicClient)
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    [r] = core.tick(["g"])
    assert r.text == OFFLINE_TEXT
    from isekai_dm.bot.admin import month_totals
    assert month_totals(core.store, "g", 0.0)["ai"] == (0, 0)


def test_a_batch_whose_session_ended_is_dropped(core):
    from isekai_dm.ai.client import ScriptedClient
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    core.dm.client = client = ScriptedClient([])
    core.message("g", "u1", "t9", "one more thing")
    core.store.delete_session("g", "Lanterns")
    core.clock_.now = 20.0
    assert core.tick(["g"]) == [] and client.requests == []


def test_due_then_run_is_the_same_as_tick(core):
    from isekai_dm.ai.client import ScriptedClient, text_result
    core.dm.client = ScriptedClient([text_result("Scene.")])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    turns, notices = core.due(["g"])
    assert notices == [] and len(turns) == 1 and turns[0].opening and turns[0].thread == "t9"
    assert core.due(["g"]) == ([], [])
    assert [r.text for r in core.run(turns[0])] == ["Scene."]


def test_an_unpriced_model_is_a_startup_error(srd):
    import pytest as _pytest

    from isekai_dm.ai.pricing import UnknownModel
    from isekai_dm.bot.core import BotCore
    from isekai_dm.bot.store import SqliteStore
    with _pytest.raises(UnknownModel):
        BotCore(SqliteStore(), srd, Settings(dm_model="claude-unknown"))


def test_silence_pauses_the_session_in_its_thread(core):
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.message("g", "u1", "t9", "brb")
    core.clock_.now = 30 * 60.0
    out = core.tick(["g"])
    assert out[-1].channel == "t9" and "paused after 30 minutes" in out[-1].text


def test_credits(core):
    [r] = core.command("g", "u1", "credits")
    assert "System Reference Document 5.2.1" in r.text and "5e-database" in r.text
    assert "OpenAI image model" in r.text and "game-icons" not in r.text


def test_long_replies_split_on_line_breaks():
    from isekai_dm.bot.core import split_message
    text = "\n".join(f"line {i:03d} " + "x" * 40 for i in range(50))     # 50 lines of 49 chars: 2,499
    parts = split_message(text)
    assert len(parts) == 2 and all(len(p) <= 2000 for p in parts)
    assert "\n".join(parts) == text
    fenced = split_message(text, code=True)
    assert all(p.startswith("```\n") and p.endswith("\n```") and len(p) <= 2000 for p in fenced)


def test_credits_match_the_readme():
    from isekai_dm.bot.core import SRD_ATTRIBUTION
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert SRD_ATTRIBUTION in readme and "OpenAI image model" in readme and "game-icons" not in readme


# --- Plan 5b, Task 1: admin settings and reply targets ---------------------------------------------

def test_admin_settings():
    s = Settings.from_env({})
    assert (s.admin_role, s.admin_channel, s.ai_cap_usd, s.image_cap_usd) == ("isekai-admin", "isekai-admin", 20, 5)
    s = Settings.from_env({"ADMIN_ROLE": "GM", "ADMIN_CHANNEL": "gm-desk", "MONTHLY_AI_CAP_USD": "35.5",
                           "MONTHLY_IMAGE_CAP_USD": "2"})
    assert (s.admin_role, s.admin_channel, s.ai_cap_usd, s.image_cap_usd) == ("GM", "gm-desk", 35.5, 2)
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in ("ADMIN_ROLE=", "ADMIN_CHANNEL=", "MONTHLY_AI_CAP_USD=", "MONTHLY_IMAGE_CAP_USD="):
        assert key in text


def test_reply_targets():
    from isekai_dm.bot.core import Button, Reply
    r = Reply("x", admin=True, buttons=(Button("Approve", "isekai:approve:g:claim-1", "success"),))
    assert r.admin and r.buttons[0].custom_id == "isekai:approve:g:claim-1" and r.dm is None and not r.edit
    assert Reply("y", dm="u3").dm == "u3"


def test_session_end_then_the_wrapup_posts_in_the_thread(core):
    from isekai_dm.ai.client import ScriptedClient, Usage, json_result, text_result
    summary = {"summary": "Kaito opened the gate.", "journals": [], "facts": [], "spotlight": []}
    core.dm.client = ScriptedClient([text_result("Scene."), text_result("Gate."),
                                     json_result(summary, Usage(10, 5))])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    for i, text in enumerate(("a", "b", "c")):
        core.clock_.now = float(i)
        core.message("g", "u1", "t9", text)
    core.clock_.now = 10.0
    core.tick(["g"])
    [r] = core.command("g", "u1", "session_end")
    assert r.text.startswith("🌙 Session ended")
    [r] = core.tick(["g"])
    assert r.channel == "t9" and r.text == "📖 Session summary: Kaito opened the gate."


def test_a_pause_queues_a_wrapup(core):
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    core.clock_.now = 31 * 60.0
    out = core.tick(["g"])
    assert "paused after 30 minutes" in out[0].text
    assert core.store.wrapups("g") == []          # offline: noted in the log, not retried
    assert core.store.read_log("g", "Lanterns")[-1].text in ("No summary: the DM is not connected.",
                                                            "Nothing to summarize: fewer than 3 messages.")


# --- Plan 6b: journals and admin lore ------------------------------------------------------------
def test_journal(core):
    core.command("g", "u1", "pregen", name="Kaito")
    core.command("g", "u2", "pregen", name="Mira")
    [r] = core.command("g", "u1", "journal")
    assert r.ephemeral and r.text == "Kaito's story hasn't been written yet. It begins when a session ends."
    core.store.save_journal("g", "Kaito", {"text": "Kaito fell through a floor and lived.", "sessions": 2})
    [r] = core.command("g", "u1", "journal")
    assert r.ephemeral and r.code and "STORY ─ Kaito · 2 sessions" in r.text and "fell through a floor" in r.text
    [r] = core.command("g", "u2", "journal", name="kaito")
    assert "STORY ─ Kaito" in r.text
    [r] = core.command("g", "u2", "journal", name="Nobody")
    assert r.ephemeral and r.text == "There's no character called Nobody on this server."
    [r] = core.command("g", "u7", "journal")
    assert r.ephemeral and "/character pregen" in r.text


def test_admin_lore_commands(core):
    [r] = core.command("g", "u1", "admin_lore_list")
    assert r.ephemeral and "isekai-admin role" in r.text
    [r] = core.command("g", "a1", "admin_lore_list", is_admin=True)
    assert r.ephemeral and r.text == "The world bible is empty. Sessions add to it when they end."
    [r] = core.command("g", "a1", "admin_lore_add", is_admin=True, kind="place", name="Lantern Quay",
                       text="Fog and storehouses.")
    assert r.ephemeral and r.text == "📜 Added Lantern Quay (place)."
    assert core.store.load_entry("g", "lantern quay")["source"] == "admin:a1"
    [r] = core.command("g", "a1", "admin_lore_add", is_admin=True, kind="place", name="lantern quay", text="x")
    assert r.text == "Lantern Quay already exists; use /admin lore edit."
    [r] = core.command("g", "a1", "admin_lore_edit", is_admin=True, name="Lantern Quay", text="Rebuilt.")
    assert r.text == "✏️ Lantern Quay now reads: Rebuilt."
    [r] = core.command("g", "a1", "admin_lore_show", is_admin=True, name="lantern quay")
    assert r.text == "Lantern Quay (place, from admin:a1)\nRebuilt."
    core.command("g", "a1", "admin_lore_add", is_admin=True, kind="person", name="Aya", text="A guide.")
    [r] = core.command("g", "a1", "admin_lore_list", is_admin=True)
    assert r.text == "📚 World bible · 2 entries\nPlaces\n- Lantern Quay: Rebuilt.\nPeople\n- Aya: A guide."
    [r] = core.command("g", "a1", "admin_lore_list", is_admin=True, kind="person")
    assert r.text == "📚 World bible · 1 entry\nPeople\n- Aya: A guide."
    [r] = core.command("g", "a1", "admin_lore_remove", is_admin=True, name="Aya")
    assert r.text == "🗑️ Removed Aya." and core.store.load_entry("g", "Aya") is None


def test_a_long_lore_list_splits(core):
    for i in range(40):
        core.command("g", "a1", "admin_lore_add", is_admin=True, kind="event", name=f"Event {i:02d}",
                     text="Something happened that the whole town still talks about. " * 4)
    replies = core.command("g", "a1", "admin_lore_list", is_admin=True)
    assert len(replies) > 1 and all(len(r.text) <= 2000 and r.ephemeral for r in replies)


# --- Plan 6c: tips, lessons and story threads ------------------------------------------------------
def test_tips_command(core):
    core.command("g", "u1", "pregen", name="Kaito")
    [r] = core.command("g", "u1", "tips", setting="off")
    assert r.ephemeral and r.text == ("💡 Tips are off. You'll still get one tip the first time you meet a rule "
                                      "you've never seen.")
    [r] = core.command("g", "u1", "tips", setting="on")
    assert r.text == "💡 Tips are on. The bot explains each roll the first time it comes up in a session."
    assert core.store.load_profile("g", "Kaito")["tips"] is True
    [r] = core.command("g", "u7", "tips", setting="on")
    assert "/character pregen" in r.text


def test_lessons_command(core):
    from isekai_dm.bot.profiles import change_profile
    core.command("g", "u1", "pregen", name="Kaito")
    change_profile(core.store, "g", "Kaito", lambda p: p["learned"].append("saving-throw"))
    [r] = core.command("g", "u2", "lessons", name="kaito")
    assert r.ephemeral and r.code
    lines = r.text.split("\n")[1:]                 # past the code fence
    assert lines[:5] == ["LESSONS ─ Kaito", "", "⬜ Ability checks", "✅ Saving throws",
                         "⬜ Attack rolls and AC"]
    assert "⬜ Sneak Attack · comes with fights" in lines
    [r] = core.command("g", "u2", "lessons", name="Nobody")
    assert r.text == "There's no character called Nobody on this server."


def test_character_story_command(core):
    core.command("g", "u1", "pregen", name="Kaito")
    [r] = core.command("g", "u1", "story")
    assert r.ephemeral and r.code and r.text.startswith("```\nSTORY THREADS ─ Kaito\n\nOld life: A night-shift clerk")
    assert "Goal: Become someone people tell stories about." in r.text
    replies = core.command("g", "u1", "story", goal="Find my brother's number.")
    assert replies[0].text == "🧵 Saved. The DM reads these every turn." and replies[0].ephemeral
    assert "Goal: Find my brother's number." in replies[1].text and replies[1].code
    [r] = core.command("g", "u1", "story", unfinished="word " * 30)
    assert r.text == "Keep the unfinished thing under 25 words."


# --- Plan 7: the White Void ------------------------------------------------------------------------

def _void(core, player="u5", thread="v1"):
    [r] = core.command("g", player, "reincarnate", display="Haru")
    posts = core.void_thread_created("g", player, thread)
    return r, posts


def _press(core, posts, label, player="u5"):
    b = next(b for p in posts for b in p.buttons if b.label == label)
    return core.button("g", player, b.custom_id)


def test_reincarnate_opens_a_private_thread(core):
    r, posts = _void(core)
    assert r.ephemeral and r.text == "✨ The White Void opens for you."
    assert r.private_thread == "✨ The White Void · Haru" and r.for_player == "u5"
    assert all(p.channel == "v1" for p in posts) and len(posts[-1].buttons) == 14
    assert posts[-1].buttons[0].custom_id == "isekai:void:g:u5:class:Barbarian"
    assert posts[-1].text.endswith("Ask me anything about this before you choose.")
    [again] = core.command("g", "u5", "reincarnate", display="Haru")
    assert again.ephemeral and again.text == "Your White Void is still open: <#v1>."


def test_presses_walk_the_steps(core):
    _r, posts = _void(core)
    out = _press(core, posts, "Rogue")
    assert out[0].edit and out[0].text.endswith("✔️ Rogue") and not out[0].buttons
    assert out[1].text.startswith("Rogue it is. Your class sets your hit points")
    assert [b.label for b in out[-1].buttons] == ["Acolyte", "Criminal", "Sage", "Soldier", "← Back"]
    out = _press(core, out[1:], "Criminal")
    out = _press(core, out[1:], "Human")
    out = _press(core, out[1:], "Female")
    assert "Dexterity 15 + 2 → 17 (+3)" in out[-1].text
    out = _press(core, out[1:], "Use this")
    skills = out[1:]
    assert skills[-1].buttons[-2].label == "Done" and skills[-1].buttons[-2].disabled
    toggled = _press(core, skills, skills[-1].buttons[0].label)
    assert len(toggled) == 1 and toggled[0].edit and toggled[0].buttons[0].label.startswith("✅ ")
    assert "Picked: " in toggled[0].text


def test_stale_and_foreign_presses(core):
    _r, posts = _void(core)
    out = _press(core, posts, "Rogue")
    [stale] = _press(core, posts, "Bard")
    assert stale.ephemeral and stale.text == "That choice has passed."
    [foreign] = _press(core, out[1:], "Sage", player="u6")
    assert foreign.ephemeral and foreign.text == "This isn't your White Void."


def test_a_player_with_a_character_is_refused(core):
    core.command("g", "u1", "pregen", name="Kaito")
    [r] = core.command("g", "u1", "reincarnate", display="Kai")
    assert r.ephemeral and r.text == ("You already play Kaito. One character per player per server. "
                                      "To start over, use /character retire.")


def test_cancel_closes_the_void(core):
    _void(core)
    out = core.command("g", "u5", "reincarnate_cancel")
    assert out[0].ephemeral and out[1].channel == "v1" and out[1].archive
    assert core.store.load_creation("g", "u5") is None
    [r] = core.command("g", "u5", "reincarnate_cancel")
    assert r.text == "You don't have a White Void open. Use /reincarnate."


def _walk_to(core, step, player="u5"):
    """Press through the button steps (Rogue, Criminal, Human, Female) and type through the typed ones up to `step`."""
    _r, posts = _void(core, player)
    for label in ("Rogue", "Criminal", "Human", "Female", "Use this"):
        posts = _press(core, posts, label, player)[1:]
    from isekai_dm.bot.void import skill_choice
    count = skill_choice(core.srd, core.store.load_creation("g", player))[0]
    for b in posts[-1].buttons[:count]:
        core.button("g", player, b.custom_id)
    posts = core.button("g", player, f"isekai:void:g:{player}:skills:done")[1:]
    posts = _press(core, posts, "Take it", player)[1:]
    for text in ("Haru", "Tall, with a scar.", "A clerk.", "A truck.", "My brother."):
        if core.store.load_creation("g", player)["step"] == step:
            return posts
        posts = core.message("g", player, "v1", text)
    return posts


def test_typed_answers_and_questions(core):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result
    _void(core)
    assert core.message("g", "u5", "v1", "What's a Rogue for?") == []          # a question at a button step
    assert core.message("g", "u6", "v1", "Hello?") == []                       # not their void: ignored
    core.dm.client = ScriptedClient([text_result("Rogues sneak and strike.", Usage(100, 50),
                                                 model="claude-haiku-5-5")])
    turns, _ = core.due(["g"])
    [turn] = turns
    assert turn.void == "u5" and turn.lines == ("What's a Rogue for?",)
    [r] = core.run(turn)
    assert r.channel == "v1" and r.text == "✨ Rogues sneak and strike."
    req = core.dm.client.requests[0]
    assert req.model == core.settings.helper_model and "Rogue: Sneaky, precise" in req.messages[0]["content"]
    assert core.store.spend_since("g", 0)[0].note == "void question u5"
    assert core.due(["g"])[0] == []


def test_the_name_step_takes_the_message(core):
    posts = _walk_to(core, "name")
    assert posts[-1].text == "What is your name in this world? Type it here."
    [bad] = core.message("g", "u5", "v1", "X")
    assert bad.text.startswith("Names are 2 to 24 letters")
    out = core.message("g", "u5", "v1", "Haru")
    assert out[-1].text.startswith("Haru. How do you look?")
    out = core.message("g", "u5", "v1", "Tall, with a scar.")
    assert out[0].text.startswith("Kept. When portraits arrive, the artist will draw from this.")
    assert out[-1].text.endswith("Who were you in your old life?")


def test_ten_questions_then_trust_yourself(core):
    _void(core)
    for i in range(10):
        assert core.message("g", "u5", "v1", f"Question {i}?") == []
    [r] = core.message("g", "u5", "v1", "One more?")
    assert r.text == "The goddess smiles. 'You know enough to choose. Trust yourself.'"
    turns, _ = core.due(["g"])
    assert len(turns[0].lines) == 10


def test_offline_goddess_is_silent(core):
    _void(core)
    core.message("g", "u5", "v1", "What's a Bard?")
    turns, _ = core.due(["g"])
    [r] = core.run(turns[0])
    assert r.text == "The goddess smiles but says nothing. (The DM is not connected yet.)"


DRAFT_JSON = '{"backstory": "You kept the books.", "goal": "Find your brother.", "unfinished": "A missed call."}'


def _haiku(*texts):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result
    return ScriptedClient([text_result(t, Usage(200, 100), model="claude-haiku-5-5") for t in texts])


def test_the_draft_after_the_third_answer(core):
    posts = _walk_to(core, "draft")
    assert posts[-1].text.endswith("The goddess writes your story…") and not posts[-1].buttons
    core.dm.client = _haiku(DRAFT_JSON)
    [turn] = core.due(["g"])[0]
    assert turn.draft and turn.lines == ()
    out = core.run(turn)
    assert "Goal: Find your brother." in out[-1].text
    assert [b.label for b in out[-1].buttons] == ["Keep it", "Redraft (once)", "I'll write my own", "← Back"]
    assert "A clerk." in core.dm.client.requests[0].messages[0]["content"]
    [edit] = _press(core, out, "Redraft (once)")
    assert edit.edit and edit.text == "The goddess writes your story…" and not edit.buttons
    core.dm.client = _haiku(DRAFT_JSON)
    out = core.run(core.due(["g"])[0][0])
    assert [b.label for b in out[-1].buttons] == ["Keep it", "I'll write my own", "← Back"]


def test_bad_json_retries_once_then_keeps_the_answers(core):
    _walk_to(core, "draft")
    core.dm.client = _haiku("not json", "still not json")
    assert core.run(core.due(["g"])[0][0]) == []
    out = core.run(core.due(["g"])[0][0])
    assert out[0].text.startswith("The goddess can't put pen to paper right now.")
    assert core.store.load_creation("g", "u5")["draft"]["backstory"] == "A clerk. Death: A truck."


def test_offline_draft(core):
    _walk_to(core, "draft")
    out = core.run(core.due(["g"])[0][0])
    assert out[0].text.startswith("The goddess can't put pen to paper right now. I kept your answers")
    assert out[-1].buttons[0].label == "Keep it"
    story = "\n".join(r.text for r in out)
    assert "\nGoal: \n" not in story and "Unfinished: —" in story      # nothing shown as a bare label


def _arrive(core, player="u5"):
    _walk_to(core, "draft", player)
    out = core.run(core.due(["g"])[0][0])                     # offline: the answers become the backstory
    out = _press(core, out, "Keep it", player)                # the Gift is the last choice
    assert out[1].text == "Then it's yours." and out[-1].text.startswith("One last thing: my gift to you.")
    return core.button("g", player, out[-1].buttons[0].custom_id)


def test_keep_arrives_in_aetheris(core):
    out = _arrive(core)
    ch = core.store.character_of("g", "u5")
    assert ch.name == "Haru" and ch.class_index == "rogue" and ch.gift_id
    texts = [r.text for r in out]
    status = next(r for r in out if r.image)
    assert "STATUS · Haru" in status.alt and status.channel == "v1"
    guide = next(t for t in texts if t.startswith("### 📖 How to read your Status"))
    for part in (f"❤️ **HP {ch.max_hp}**", "🛡️ **AC ", "👟 **Speed 30 ft**", "💪 **STR to CHA**", "🎓 **Prof +2**",
                 "🟡 **Saves**", "**Dexterity** and **Intelligence**", "🌀 **Gift**"):
        assert sum(part in line for line in guide.splitlines()) == 1, part        # one idea to a line
    assert [r.nick for r in out if r.nick] == ["Haru"]                       # their name on the server
    assert texts[-2] == "Haru opens their eyes in Aetheris." and not any(r.archive for r in out)
    assert out[-1].channel == "v1" and [b.label for b in out[-1].buttons] == ["Start on my own", "Find a party"]
    assert all(len(b.custom_id) <= 100 for b in out[-1].buttons)
    p = core.store.load_profile("g", "Haru")
    assert p["appearance"] == "Tall, with a scar." and p["backstory"] == "A clerk. Death: A truck."
    assert p["goal"] == "My brother."     # the longing answer is the goal, not lost
    [r] = core.command("g", "u5", "reincarnate", display="Haru")
    assert r.text.startswith("You already play Haru.")


def test_write_my_own_points_to_character_story(core):
    _walk_to(core, "draft")
    out = core.run(core.due(["g"])[0][0])
    out = _press(core, out, "I'll write my own")
    assert out[1].text == "Then it's yours. If it ever stops fitting, rewrite any of it with /character story."


def test_retire_then_reincarnate(core):
    _party(core)
    [r] = core.command("g", "u1", "retire")
    assert r.ephemeral and r.text == ("Retiring is permanent: Kaito leaves the story, and you start over in the White "
                                      "Void. Kaito's Gift returns to the world.")
    assert [b.label for b in r.buttons] == ["Retire Kaito", "Keep playing"] and r.buttons[0].style == "danger"
    [keep] = core.button("g", "u1", r.buttons[1].custom_id)
    assert keep.edit and keep.text == "Kaito keeps going." and core.store.character_of("g", "u1")
    [other] = core.button("g", "u2", r.buttons[0].custom_id)
    assert other.ephemeral and other.text == "That isn't your choice to make."
    gift_id = core.store.character_of("g", "u1").gift_id
    [done] = core.button("g", "u1", r.buttons[0].custom_id)
    assert done.edit and done.text == "🕯️ Kaito has retired. Use /reincarnate when you're ready."
    assert core.store.character_of("g", "u1") is None
    assert core.store.load_pool("g").is_free(gift_id)
    assert core.store.load_profile("g", "Kaito (retired)")["retired"] is True
    party = core.store.load_party("g", "Lanterns")
    assert party["members"] == ["u2"] and party["leader"] == "u2"
    assert any(e.text == "🕯️ Kaito retired from adventuring." for e in core.store.read_log("g", "Lanterns"))
    [again] = core.button("g", "u1", r.buttons[0].custom_id)
    assert again.ephemeral and again.text == "That choice has passed."
    [r] = core.command("g", "u1", "reincarnate", display="Kai")
    assert r.text == "✨ The White Void opens for you."


def test_no_pregen_or_sibling_claim_while_the_void_is_open(core):
    _void(core)
    [r] = core.command("g", "u5", "pregen", name="Mira")
    assert r.ephemeral and r.text == ("Your White Void is still open: <#v1>. Finish it, or close it with "
                                      "/reincarnate cancel.")
    core.command("g", "u1", "pregen", name="Kaito")
    [r] = core.command("g", "u5", "sibling", name="Mei", of="Kaito")
    assert r.text.startswith("Your White Void is still open")
    assert core.store.character_of("g", "u5") is None


# --- Plan 8a: fights ------------------------------------------------------------------------------

FIGHT = {"enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["D4"]}], "size": [8, 8],
         "terrain": [{"kind": "wall", "squares": ["C1", "C2"]}], "party_start": ["A4", "A5"], "light": "bright",
         "surprise": "none", "reason": "A goblin leaps from the reeds."}


def _fight(core, *more):
    """Lanterns in a session, and the DM's first turn starts a fight; `more` are the scripted replies after it."""
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
    core.dm.client = ScriptedClient([tool_result("", ("f1", FIGHT, "start_fight"), usage=Usage(10, 5)),
                                     text_result("Steel flashes.", Usage(10, 5)), *more])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    return core.tick(["g"])


def _steps(*steps):
    from isekai_dm.ai.client import Usage, json_result
    full = [{"kind": None, "square": None, "target": None, "weapon": None, "spell": None, "aim": None} | s
            for s in steps]
    return json_result({"steps": full}, Usage(10, 5))


def test_a_fight_opens_with_the_board_and_the_round_prompt(core):
    replies = _fight(core)
    assert replies[0].text.startswith("⚔️ A fight! A goblin leaps from the reeds.")
    assert replies[1].text == "Steel flashes."
    prompt = replies[-1]
    assert prompt.text.startswith("Round 1. Post what you do, in any order") and prompt.text.endswith(":R>.")
    assert [b.label for b in prompt.buttons] == ["What can I do?", "Need more time (+2 min)"]
    assert prompt.buttons[1].custom_id == "isekai:fight:g:Lanterns:more"
    assert core.tick(["g"]) == []                       # the prompt is posted once


def test_words_become_a_plan_with_the_warning(core):
    _fight(core, _steps({"kind": "move", "square": "B4"}, {"kind": "attack", "target": "goblin warrior 1"}))
    from isekai_dm.bot.fights import load_fight, save_fight
    fight = load_fight(core.store, "g", "Lanterns")
    fight.enc.board.positions["Kaito"] = fight.enc.board.square("C4")   # next to the goblin
    save_fight(core.store, "g", fight)
    assert core.message("g", "u1", "t9", "I back off to B4 and stab the goblin") == []
    [r] = core.tick(["g"])
    assert r.channel == "t9"
    assert r.text.startswith("📝 Kaito: move to B4, then attack Goblin Warrior 1 with the Katana.\n⚠️ Moving out of "
                             "Goblin Warrior 1's reach provokes an opportunity attack.")
    request = core.dm.client.requests[-1]
    assert request.output_schema is not None and "I back off to B4" in request.messages[0]["content"]
    assert load_fight(core.store, "g", "Lanterns").plans["Kaito"][0] == {"kind": "move", "square": "B4"}


def test_a_newer_message_replaces_the_plan_and_table_talk_is_ignored(core):
    _fight(core, _steps({"kind": "dodge"}), _steps({"kind": "dash"}))
    from isekai_dm.bot.fights import load_fight
    core.message("g", "u1", "t9", "I dodge")
    core.tick(["g"])
    core.message("g", "u1", "t9", "(brb, pizza)")
    core.message("g", "u1", "t9", "no wait, I dash")
    [r] = core.tick(["g"])
    assert r.text == "📝 Kaito: dash."
    assert load_fight(core.store, "g", "Lanterns").plans["Kaito"] == [{"kind": "dash"}]
    assert [e.text for e in core.store.read_log("g", "Lanterns") if e.kind == "chat"][-1] == "(brb, pizza)"


def test_a_plan_with_a_target_not_on_the_board(core):
    _fight(core, _steps({"kind": "attack", "target": "the dragon"}))
    core.message("g", "u2", "t9", "I hit the dragon")
    [r] = core.tick(["g"])
    assert r.text == "There's no the dragon on the board."


def test_commands_add_steps_without_a_call(core):
    _fight(core)
    calls = len(core.dm.client.requests)
    [r] = core.command("g", "u2", "move", square="B5")
    assert r.text == "📝 Mira: move to B5." and r.channel == "t9"
    [r] = core.command("g", "u2", "attack", target="Goblin Warrior 1")
    assert r.text == "📝 Mira: move to B5, then attack Goblin Warrior 1 with the Katana."
    [r] = core.command("g", "u2", "do", action="dodge")
    assert r.text.endswith("then dodge.")
    [r] = core.command("g", "u2", "cast", spell="Fire Bolt", target="Goblin Warrior 1")
    assert r.ephemeral and r.text == "Mira can't cast Fire Bolt."
    [r] = core.command("g", "u2", "move", square="Z9")
    assert r.ephemeral
    assert len(core.dm.client.requests) == calls
    [r] = core.command("g", "u2", "board")
    assert r.ephemeral and r.image.startswith(b"\x89PNG")
    assert len(core.dm.client.requests) == calls                  # drawing costs no call


def test_outside_a_fight_the_commands_refuse(core):
    _party(core)
    [r] = core.command("g", "u1", "move", square="B5")
    assert r.ephemeral and r.text == "You're not in a fight."


def test_offline_words_get_the_command_hint(core):
    from isekai_dm.ai.client import OfflineClient
    _fight(core)
    core.dm.client = OfflineClient()
    core.message("g", "u1", "t9", "I attack")
    [r] = core.tick(["g"])
    assert r.text == "The DM can't read plans right now. Use /move, /attack, /cast, /ability and /do."


def test_need_more_time_once_per_round(core):
    from isekai_dm.bot.fights import load_fight
    _fight(core)
    deadline = load_fight(core.store, "g", "Lanterns").deadline
    clock, r = core.button("g", "u2", "isekai:fight:g:Lanterns:more")
    assert clock.edit and f"<t:{int(deadline) + 120}:R>" in clock.text and [b.label for b in clock.buttons] == ["What can I do?"]
    assert r.channel == "t9" and r.text == "⏳ Mira asked for more time: 2 more minutes."
    [r] = core.button("g", "u1", "isekai:fight:g:Lanterns:more")
    assert r.ephemeral and r.text == "Someone already asked for more time this round."
    [r] = core.button("g", "u3", "isekai:fight:g:Lanterns:more")
    assert r.ephemeral and r.text == "Only the fighters can ask for more time."
    assert load_fight(core.store, "g", "Lanterns").deadline == deadline + 120


def test_the_round_is_due_when_everyone_has_a_plan_or_time_is_up(core):
    from isekai_dm.bot.fights import load_fight, round_due
    _fight(core)
    fight = load_fight(core.store, "g", "Lanterns")
    now = core.clock_.now
    assert not round_due(fight, now)
    core.command("g", "u1", "do", action="dodge")
    assert core.due(["g"])[0] == []
    core.command("g", "u2", "do", action="dash")
    [turn], _ = core.due(["g"])
    assert turn.fight_round and turn.party == "Lanterns" and turn.thread == "t9"
    assert core.due(["g"])[0] == []                      # queued once
    assert round_due(load_fight(core.store, "g", "Lanterns"), fight.deadline)


def test_a_fighter_with_no_plan_at_the_deadline_dodges(core):
    from isekai_dm.ai.client import Usage, text_result
    from isekai_dm.bot.fights import load_fight
    _fight(core, text_result("Kaito freezes.", Usage(10, 5)))
    core.command("g", "u2", "do", action="dash")
    fight = load_fight(core.store, "g", "Lanterns")
    core.clock_.now = fight.deadline - 1
    assert core.due(["g"])[0] == []
    core.clock_.now = fight.deadline
    [turn], _ = core.due(["g"])
    out = core.run(turn)
    assert any("⌛ Kaito hesitates and takes the Dodge action." in r.text for r in out)


def test_a_round_posts_the_engine_the_narration_the_board_and_the_next_prompt(core):
    from isekai_dm.ai.client import Usage, text_result
    _fight(core, text_result("Blades ring in the reeds.", Usage(10, 5)))
    core.command("g", "u1", "do", action="dodge")
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    texts = [r.text for r in out]
    engine = texts[0]
    assert "🛡️ Kaito takes the Dodge action." in engine and "🛡️ Mira takes the Dodge action." in engine
    assert texts[1] == "Blades ring in the reeds."
    assert len(out) == 4 and texts[3].startswith("Round 2. Post what you do") and "<t:" in texts[3]
    assert out[3].buttons[1].custom_id == "isekai:fight:g:Lanterns:more" and out[3].image is None
    assert out[2].image.startswith(b"\x89PNG") and not out[2].text and not out[2].buttons       # the board, then its clock
    request = core.dm.client.requests[-1]
    assert "never change who hit" in request.system[-1]["text"]
    assert "🛡️ Kaito takes the Dodge action." in request.messages[0]["content"]
    kinds = [e.kind for e in core.store.read_log("g", "Lanterns")][-2:]
    assert kinds == ["roll", "dm"]


def test_offline_the_engine_lines_stand_alone(core):
    from isekai_dm.ai.client import OfflineClient
    _fight(core)
    core.dm.client = OfflineClient()
    core.command("g", "u1", "do", action="dodge")
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    assert len(out) == 3 and out[1].image is not None and out[2].text.startswith("Round 2.")


def test_a_hidden_fighter_gets_the_board_privately(core):
    from isekai_dm.ai.client import OfflineClient
    from isekai_dm.bot.fights import load_fight, save_fight
    _fight(core)
    core.dm.client = OfflineClient()
    fight = load_fight(core.store, "g", "Lanterns")
    fight.enc.board.terrain[fight.enc.board.positions["Kaito"]] = "fog"
    fight.enc.hide_totals["Kaito"] = 20                       # Kaito is already hidden, in fog
    save_fight(core.store, "g", fight)
    core.command("g", "u1", "do", action="dodge")
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    private = [r for r in out if r.dm]
    assert [r.dm for r in private] == ["u1"] and private[0].image.startswith(b"\x89PNG")


def _last_round(core, hp_goblin=None, knock=None):
    """Lanterns' fight, rigged so one round ends it."""
    from isekai_dm.bot.fights import load_fight, save_fight
    fight = load_fight(core.store, "g", "Lanterns")
    if hp_goblin is not None:
        fight.enc.combatants["goblin-warrior-1"].hp = hp_goblin
    for name in knock or ():
        c = fight.enc.combatants[name]
        c.hp, c.knocked_out = 1, True
        c.conditions.add("unconscious")
    save_fight(core.store, "g", fight)


def test_winning_ends_the_fight_with_the_lessons_and_an_aftermath(core):
    from isekai_dm.ai.client import OfflineClient
    from isekai_dm.bot.fights import load_fight, save_fight
    _fight(core)
    core.dm.client = OfflineClient()
    _last_round(core, hp_goblin=1)
    fight = load_fight(core.store, "g", "Lanterns")
    fight.enc.board.positions["Kaito"] = fight.enc.board.square("C4")      # next to the goblin at D4
    save_fight(core.store, "g", fight)
    for _ in range(20):                                                     # Kaito swings until it falls
        core.command("g", "u1", "attack", target="Goblin Warrior 1")
        core.command("g", "u2", "do", action="dodge")
        out = core.tick(["g"])
        if any(r.text.startswith("🏁") for r in out):
            break
    end = next(r for r in out if r.text.startswith("🏁"))
    assert end.text.startswith("🏁 The fight is over: the party wins.\n📚 Kaito learned: Attack rolls and AC, "
                               "Initiative, Damage and hit points.")
    assert "\n📚 Mira learned: Initiative" in end.text
    assert core.store.load_fight("g", "Lanterns") is None
    assert {"initiative", "attack", "damage"} <= set(load_profile_of(core, "Kaito")["learned"])
    log = core.store.read_log("g", "Lanterns")
    assert any(e.kind == "note" and e.text.startswith("The fight is over: the party won. What they found") for e in log)
    [r] = core.tick(["g"])                                                  # the DM's aftermath turn
    assert r.channel == "t9"


def load_profile_of(core, name):
    from isekai_dm.bot.profiles import load_profile
    return load_profile(core.store, "g", name)


def test_falling_wakes_the_knocked_out_and_tells_the_dm(core):
    from isekai_dm.ai.client import OfflineClient
    core.senpai = ()                                               # no one is left standing
    _fight(core)
    core.dm.client = OfflineClient()
    _last_round(core, knock=["Kaito", "Mira"])
    core.clock_.now += 1000
    out = core.tick(["g"])
    assert any(r.text.startswith("🏁 The fight is over: the party falls.") for r in out)
    assert core.store.character_of("g", "u1").current_hp == 1
    note = [e.text for e in core.store.read_log("g", "Lanterns") if e.kind == "note"][-1]
    assert note.startswith("The fight is over: the party fell. Knocked out, now awake at 1 HP: Kaito, Mira.")


def test_a_fight_resumes_next_session(core):
    from isekai_dm.bot.fights import load_fight
    _fight(core)
    core.command("g", "u1", "session_end")
    assert load_fight(core.store, "g", "Lanterns") is not None
    core.clock_.now = 5000.0
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    fight = load_fight(core.store, "g", "Lanterns")
    assert fight.deadline == 5000.0 + 120 and not fight.announced
    from isekai_dm.ai.client import OfflineClient
    core.dm.client = OfflineClient()
    out = core.tick(["g"])
    assert out[-1].text.startswith("Round 1. Post what you do")
    assert "A fight is still on: round 1 resumes now. Open the scene mid-fight." in [
        e.text for e in core.store.read_log("g", "Lanterns")]


def test_a_hidden_fighters_plan_and_moves_stay_private(core):
    from isekai_dm.ai.client import OfflineClient
    from isekai_dm.bot.fights import load_fight, save_fight
    _fight(core)
    core.dm.client = OfflineClient()
    fight = load_fight(core.store, "g", "Lanterns")
    board = fight.enc.board
    for sq in ("A6", "A7", "A8"):
        board.terrain[board.square(sq)] = "fog"
    board.positions["Kaito"] = board.square("A6")
    fight.enc.hide_totals["Kaito"] = 25
    save_fight(core.store, "g", fight)
    public, private = core.command("g", "u1", "move", square="A7")
    assert public.text == "📝 Kaito has a plan." and public.channel == "t9"
    assert private.ephemeral and private.text == "📝 Kaito: move to A7."
    core.command("g", "u2", "do", action="dodge")
    out = core.tick(["g"])
    thread = "\n".join(r.text for r in out if r.channel)
    assert "🏃 Kaito moves, unseen." in thread and "A7" not in thread



def test_the_prompt_carries_the_board_image_with_everyone_glowing(core):
    replies = _fight(core)
    assert "```" not in replies[0].text and "Initiative:" in replies[0].text
    board = replies[-2]
    assert board.image.startswith(b"\x89PNG") and board.image_name == "board.png"
    from isekai_dm.bot.fights import load_fight, waiting
    assert waiting(load_fight(core.store, "g", "Lanterns")) == ["Kaito", "Mira"]


def test_without_pillow_the_prompt_carries_the_text_board(core, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "isekai_dm.present.board_image", None)
    prompt = _fight(core)[-1]
    assert prompt.image is None and prompt.text.startswith("```") and "Round 1. Post what you do" in prompt.text


def test_your_own_board_is_private_with_the_overlays_for_your_plan(core, monkeypatch):
    _fight(core)
    core.command("g", "u1", "move", square="B6")
    seen = {}
    import isekai_dm.present.board_overlay as bo
    real = bo.overlay_for

    def spy(enc, srd, viewer, plan):
        seen["call"] = (viewer, plan)
        return real(enc, srd, viewer, plan)
    monkeypatch.setattr(bo, "overlay_for", spy)
    [r] = core.command("g", "u1", "board")
    assert r.ephemeral and r.image.startswith(b"\x89PNG") and not r.text
    assert seen["call"] == ("Kaito", [{"kind": "move", "square": "B6"}])


def test_a_hidden_players_board_shows_their_true_square(core):
    from isekai_dm.bot.fights import load_fight, save_fight
    from isekai_dm.present.board_image import render_board_image
    _fight(core)
    f = load_fight(core.store, "g", "Lanterns")
    f.enc.hide_totals["Kaito"] = 20
    save_fight(core.store, "g", f)
    [r] = core.command("g", "u1", "board")
    assert r.image != render_board_image(f.enc, f.names)          # not the public view
    [t] = core.command("g", "u1", "board", view="text")
    assert t.ephemeral and t.text.startswith("```") and "(hidden)" in t.text


def test_board_text_and_outside_a_fight(core):
    _party(core)
    [r] = core.command("g", "u1", "board")
    assert r.text == "You're not in a fight." and r.ephemeral


def _next_to_goblin(core):
    from isekai_dm.bot.fights import load_fight, save_fight
    _fight(core)
    f = load_fight(core.store, "g", "Lanterns")
    f.enc.board.positions["Kaito"] = f.enc.board.square("C4")       # next to the goblin at D4
    save_fight(core.store, "g", f)


def test_a_warning_carries_move_anyway_and_disengage_first(core):
    _next_to_goblin(core)
    [r] = core.command("g", "u1", "move", square="A4")
    assert "⚠️" in r.text
    labels = [b.label for b in r.buttons]
    assert labels == ["Move anyway", "Disengage first"]
    assert r.buttons[0].custom_id.startswith("isekai:fight:g:Lanterns:anyway:u1:1:")
    [plain] = core.command("g", "u2", "move", square="A6")
    assert "⚠️" not in plain.text and plain.buttons == ()


def test_move_anyway_keeps_the_plan(core):
    from isekai_dm.bot.fights import load_fight
    _next_to_goblin(core)
    [r] = core.command("g", "u1", "move", square="A4")
    [out] = core.button("g", "u1", r.buttons[0].custom_id)
    assert out.edit and out.text.endswith("👍 Kaito moves anyway.") and out.buttons == ()
    assert load_fight(core.store, "g", "Lanterns").plans["Kaito"] == [{"kind": "move", "square": "A4"}]


def test_disengage_first_puts_it_before_the_move(core):
    from isekai_dm.bot.fights import load_fight
    _next_to_goblin(core)
    [r] = core.command("g", "u1", "move", square="A4")
    [out] = core.button("g", "u1", r.buttons[1].custom_id)
    assert out.edit and out.text == "📝 Kaito: disengage, then move to A4." and out.buttons == ()
    assert load_fight(core.store, "g", "Lanterns").plans["Kaito"][0] == {"kind": "disengage"}
    [again] = core.button("g", "u1", r.buttons[1].custom_id)
    assert again.ephemeral and again.text == "That plan has changed; post again."


def test_warning_buttons_refuse_others_and_stale_plans(core):
    _next_to_goblin(core)
    [r] = core.command("g", "u1", "move", square="A4")
    [other] = core.button("g", "u2", r.buttons[0].custom_id)
    assert other.ephemeral and other.text == "That's someone else's plan."
    core.command("g", "u1", "move", square="A3")
    [stale] = core.button("g", "u1", r.buttons[0].custom_id)
    assert stale.text == "That plan has changed; post again."
    [bad] = core.button("g", "u1", "isekai:fight:g:Lanterns:dance")
    assert bad.text == "That button isn't one of mine."


def test_a_milestone_posts_in_the_thread_and_status_updates_privately(core):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
    core.dm.client = ScriptedClient([tool_result("", ("m1", {"reason": "a"}, "milestone"), usage=Usage(10, 5)),
                                     text_result("You feel it.", Usage(10, 5))])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    out = core.tick(["g"])
    assert any(r.text == "⬆️ Kaito reaches level 2." and r.channel for r in out)
    private = [r for r in out if r.dm]
    assert [r.dm for r in private] == ["u1", "u1", "u2", "u2"]               # each one's card, then their update
    assert all(r.image and r.image_name == "level-up.png" and not r.text for r in private[::2])
    assert all(r.text.startswith("⬆️ Level 2") and r.image is None for r in private[1::2])
    pictures = [r for r in out if r.image and not r.dm]
    assert [(r.text, bool(r.channel)) for r in pictures] == [("⬆️ Mira reaches level 2.", True)]     # one for them all
    assert not [r for r in core.tick(["g"]) if r.image]


def test_a_level_up_without_its_card(core, monkeypatch):
    """A picture that can't be drawn takes nothing else with it."""
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
    from isekai_dm.present import level_card

    def broken(*_a, **_kw):
        raise OSError("no picture today")
    monkeypatch.setattr(level_card, "level_card", broken)
    core.dm.client = ScriptedClient([tool_result("", ("m1", {"reason": "a"}, "milestone"), usage=Usage(10, 5)),
                                     text_result("You feel it.", Usage(10, 5))])
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    out = core.tick(["g"])
    assert not [r for r in out if r.image] and any(r.text == "You feel it." for r in out)
    assert [r.dm for r in out if r.dm] == ["u1", "u2"]


def test_the_last_card_sits_under_an_awakening(core):
    from isekai_dm.bot.core import Reply
    from isekai_dm.bot.levelups import LevelUp, apply_level_up
    _party(core)
    before = core.store.character_of("g", "u2")
    after, _ = apply_level_up(core.srd, before)
    ups = [LevelUp("u2", "Mira", 2, "⬆️ Level 2 Fighter", "Ember Veins", before, after)]
    posts = [Reply("⬆️ Mira reaches level 2.", channel="t"), Reply("🌀 Mira's Gift awakens.", channel="t"),
             Reply("The wind turns.", channel="t")]
    out = core._with_cards("g", posts, ups)
    assert [bool(r.image) for r in out[:3]] == [False, True, False]
    assert [r.dm for r in out[3:]] == ["u2", "u2"] and out[3].image == out[1].image


# --- the tournament ------------------------------------------------------------------------------------------------
CUP = {"name": "the Ember Cup", "place": "the arena at Saltmere"}


def _level_3(core, players=("u1", "u2")):
    from isekai_dm.bot.levelups import apply_level_up
    for p in players:
        ch = core.store.character_of("g", p)
        while ch.level < 3:
            ch, _ = apply_level_up(core.srd, ch)
        core.store.save_character("g", p, ch)


def _cup(core, solo=False):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
    core.dm.client = ScriptedClient([tool_result("", ("t1", CUP, "start_tournament"), usage=Usage(10, 5)),
                                     text_result("Banners snap over the sand.", Usage(10, 5))])
    if solo:
        core.command("g", "u1", "pregen", name="Kaito")
        core.command("g", "u1", "party_create", name="Lanterns")
        core.thread_created("g", "Lanterns", "t9")
        _level_3(core, ("u1",))
    else:
        _party(core)
        _level_3(core)
        core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    return core.tick(["g"])


def test_the_tournament_opens_with_a_format_vote(core):
    out = _cup(core)
    texts = [r.text for r in out]
    assert texts[0] == "🏟️ the Ember Cup opens at the arena at Saltmere."
    assert texts[1] == "Banners snap over the sand."
    vote = out[2]
    assert vote.text.startswith("🏟️ How does the party enter the Ember Cup?") and vote.channel == "t9"
    assert [b.custom_id for b in vote.buttons] == ["isekai:tourney:g:Lanterns:team", "isekai:tourney:g:Lanterns:alone",
                                                  "isekai:tourney:g:Lanterns:rivals"]


def test_a_majority_decides_and_the_first_match_starts(core):
    from isekai_dm.bot.fights import load_fight
    _cup(core)
    [first] = core.button("g", "u1", "isekai:tourney:g:Lanterns:alone")
    assert first.text.startswith("🗳️ Kaito votes Each of us alone.") and first.channel == "t9"
    out = core.button("g", "u2", "isekai:tourney:g:Lanterns:alone")
    assert out[0].edit and out[0].text.endswith("✅ Decided: Each of us alone.")
    assert out[1].text.startswith("🏟️ the Ember Cup, the arena at Saltmere") and "— Kaito's bracket —" in out[1].text
    assert out[2].text.startswith("⚔️ A fight! Round 1 of the Ember Cup: Kaito against ")
    assert out[-1].text.startswith("Round 1. Post what you do")
    fight = load_fight(core.store, "g", "Lanterns")
    assert fight.kind == "tournament" and fight.fighters == {"u1": "Kaito"}
    [late] = core.button("g", "u1", "isekai:tourney:g:Lanterns:team")
    assert late.ephemeral and late.text == "The format is decided."


def test_a_tie_goes_to_the_team(core):
    from isekai_dm.bot.fights import load_fight
    _cup(core)
    core.button("g", "u1", "isekai:tourney:g:Lanterns:alone")
    out = core.button("g", "u2", "isekai:tourney:g:Lanterns:team")
    assert out[0].text.endswith("✅ Decided: As a team.")
    assert set(load_fight(core.store, "g", "Lanterns").fighters) == {"u1", "u2"}


def test_absent_members_cant_vote(core):
    core.command("g", "u3", "pregen", name="Goro")
    _cup(core)
    [r] = core.button("g", "u3", "isekai:tourney:g:Lanterns:team")
    assert r.ephemeral and r.text == "Only members who are here can vote."


def test_a_party_of_one_goes_straight_to_the_bracket(core):
    out = _cup(core, solo=True)
    texts = [r.text for r in out]
    assert not any(t.startswith("🏟️ How does") for t in texts)
    assert any(t.startswith("🏟️ the Ember Cup, the arena at Saltmere") for t in texts)
    assert any(t.startswith("⚔️ A fight! Round 1 of the Ember Cup: Kaito against ") for t in texts)


def _end_match(core, won=True, narration="The crowd roars."):
    from isekai_dm.ai.client import ScriptedClient, Usage, text_result
    from isekai_dm.bot.fights import load_fight
    fight = load_fight(core.store, "g", "Lanterns")
    lines = core._fight_over("g", fight, "party" if won else "enemies")
    core.dm.client = ScriptedClient([text_result(narration, Usage(10, 5))])
    after = core.tick(["g"])
    return [line for r in lines for line in r.text.split("\n")], [r.text for r in after], core.dm.client.requests


def test_a_won_match_posts_the_result_and_the_next_match_starts(core):
    _cup(core, solo=True)
    lines, after, _ = _end_match(core)
    assert lines[0].startswith("🏆 Kaito beat ")
    assert "The crowd roars." in after
    assert any(t.startswith("⚔️ A fight! The quarterfinal of the Ember Cup: Kaito against ") for t in after)


def test_a_lost_match_knocks_out_and_makes_a_rival(core):
    from isekai_dm.bot.tournament import load_tournament
    _cup(core)
    core.button("g", "u1", "isekai:tourney:g:Lanterns:alone")
    core.button("g", "u2", "isekai:tourney:g:Lanterns:alone")
    t = load_tournament(core.store, "g", "Lanterns")
    rival = t.divisions[0].seats[1]
    lines, after, requests = _end_match(core, won=False, narration="Kaito limps off.")
    assert lines[0] == f"💫 {rival} beat Kaito: Kaito is out of the Ember Cup."
    assert core.store.load_entry("g", rival)["text"].startswith("Knocked Kaito out of the Ember Cup")
    asked = str(requests[0].messages)
    assert "never dead" in asked and "rival" in asked
    assert core.store.character_of("g", "u1").current_hp >= 1
    assert any(t.startswith("⚔️ A fight! Round 1 of the Ember Cup: Mira against ") for t in after)   # Mira's turn


def test_a_champion_enters_the_hall_and_everyone_graduates(core):
    from isekai_dm.bot.profiles import load_profile
    _cup(core, solo=True)
    for _ in range(3):
        _end_match(core)
    lines, after, requests = _end_match(core, narration="The Ember Cup is Kaito's.")
    assert "🏆 Kaito won the Ember Cup at the arena at Saltmere. Their names go into the Hall of Champions." in lines
    assert "🎓 Kaito has finished the tutorial." in lines
    assert core.store.load_entry("g", "Hall of Champions: the Ember Cup")["kind"] == "event"
    assert load_profile(core.store, "g", "Kaito")["graduated"] is True
    assert "Celebrate the champion" in str(requests[0].messages)
    assert not any(t.startswith("⚔️") for t in after)


def test_a_tournament_match_survives_a_restart(core):
    from isekai_dm.bot.fights import load_fight
    _cup(core, solo=True)
    core.command("g", "u1", "session_end")
    core.command("g", "u1", "session_start")
    assert load_fight(core.store, "g", "Lanterns").kind == "tournament"


def test_bracket_command(core):
    _cup(core, solo=False)
    core.command("g", "u5", "pregen", name="Goro")
    core.command("g", "u5", "party_create", name="Ravens")
    [r] = core.command("g", "u5", "bracket")
    assert r.ephemeral and r.text == "Your party has no tournament yet: it opens at level 3."
    [r] = core.command("g", "u2", "bracket")
    assert r.ephemeral and r.text.startswith("🏟️ the Ember Cup, the arena at Saltmere")
