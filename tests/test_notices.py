"""The welcome, the FAQ and the command list (Plan 17b): the words, and how they're cut into posts."""
import random
import re
from pathlib import Path

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.discord_app import IsekaiBot
from isekai_dm.bot.notices import GROUPS, command_posts, notice_posts, read_notice, with_links
from isekai_dm.bot.store import TABLES, SqliteStore

FILES = ("lore/welcome.md", "lore/faq.md")
QUESTIONS = """Do I need to know D&D? · How do I make a character? · Can I play alone? · Can I have more than one character? · Where can we just talk?
How do I say what I do? · Can I read other people's adventures? · Who rolls the dice? · How long is a session? · What if I miss one? · What's the difference between a quest and a campaign?
Can my character die? · What happens then? · Can players fight each other?
How do I level up? · What is a Gift, and can I change it? · How do I get gold and items? · How do portraits work?
Is the DM a real person? · Why has the DM stopped answering? · What does the bot do with what I write? · Something's wrong. Who do I tell?"""


@pytest.fixture
def tree(srd):
    return IsekaiBot(BotCore(SqliteStore(), srd, Settings(), clock=lambda: 0.0, rng=random.Random(1)), Settings()).tree


def commands(cmds, prefix=""):
    for c in cmds:
        if isinstance(c, discord.app_commands.Group):
            yield from commands(c.commands, f"{prefix}{c.name} ")
        else:
            yield prefix + c.name, c.description


def headed_last(post):
    return re.match(r"#+ ", post.rstrip().split("\n")[-1]) is not None


@pytest.mark.parametrize("text", [
    *(Path(f).read_text(encoding="utf-8") for f in FILES),
    "# Long\n" + "word " * 2_000, "# One\n" + "\n".join(f"## Part {i}\n" + "x" * 900 for i in range(10)),
    "# A\n## B\n## C\n" + "y" * 1_995, "z" * 10_000])
def test_posts_fit(text):
    posts = notice_posts(text)
    assert posts and all(0 < len(p) < 2000 and not headed_last(p) for p in posts)
    assert "".join("".join(posts).split()) == "".join(text.split())                       # nothing is lost


def test_no_file(tmp_path):
    text, note = read_notice(tmp_path / "gone.md")
    assert text == "" and "gone.md" in note


def test_an_empty_file(tmp_path):
    (tmp_path / "blank.md").write_text(" \n\n", encoding="utf-8")
    text, note = read_notice(tmp_path / "blank.md")
    assert text == "" and "blank.md" in note and notice_posts(" \n") == []
    (tmp_path / "odd.md").write_bytes(b"\xff\xfe\x00bad")
    assert "odd.md" in read_notice(tmp_path / "odd.md")[1]


def test_links():
    said = with_links("# Hi\nTry #faq, not #faqs or #shop. (#party-finder)", {"faq": 12, "party-finder": 34})
    assert said == "# Hi\nTry <#12>, not #faqs or #shop. (<#34>)"


def test_every_command_is_listed(tree):
    top = [c.name for c in tree.get_commands() if c.name != "admin"]
    grouped = [n for names in GROUPS.values() for n in names]
    assert sorted(top) == sorted(grouped)                    # a new command needs a group in notices.GROUPS
    said = "\n".join(command_posts(tree))
    for name, what in commands(c for c in tree.get_commands() if c.name != "admin"):
        assert said.count(f"`/{name}` {what}") == 1, name
    assert "/admin" not in said and all(len(p) < 2000 for p in command_posts(tree))


def test_the_command_list_has_room_to_grow(tree):
    """A new command must fit in its own post: a new post would land under what players typed in #commands."""
    assert all(len(p) < 1500 for p in command_posts(tree)) and len(command_posts(tree)) == 5


def test_ticket_help_is_listed(tree):
    assert "`/ticket open`" in "\n".join(command_posts(tree))


def test_the_texts_are_true(tree):
    real = {name for name, _ in commands(tree.get_commands())}
    s = Settings()
    channels = {s.welcome_channel, s.faq_channel, s.commands_channel, s.tickets_channel, s.quest_channel,
                s.party_finder_channel, s.adventures_channel, s.tavern_channel, s.patch_notes_channel}
    for f in (*FILES, s.patch_notes_file):
        text = Path(f).read_text(encoding="utf-8")
        assert set(re.findall(r"`/([a-z ]+)`", text)) <= real
        assert set(re.findall(r"#([a-z][a-z-]+)", text)) <= channels
        assert "/admin" not in text


def test_every_question_is_answered():
    text = Path("lore/faq.md").read_text(encoding="utf-8")
    answers = dict(re.findall(r"^\*\*(.+?)\*\*\n(.+)$", text, flags=re.MULTILINE))
    assert list(answers) == [q.strip() for q in re.split(r"·|\n", QUESTIONS)]
    assert all(5 <= len(a.split()) <= 60 for a in answers.values())


def test_the_settings():
    s = Settings.from_env({"WELCOME_CHANNEL": "hi", "FAQ_CHANNEL": "help", "COMMANDS_CHANNEL": "bot", "TICKETS_CHANNEL": "desk",
                           "WELCOME_FILE": "a.md", "FAQ_FILE": "b.md"})
    assert (s.welcome_channel, s.faq_channel, s.commands_channel, s.tickets_channel) == ("hi", "help", "bot", "desk")
    assert (s.welcome_file, s.faq_file) == ("a.md", "b.md")


def test_old_backup():
    old = SqliteStore()
    old.save_party("g", {"name": "Lanterns", "members": []})
    data = export_all(old, 1.0)
    for table in ("notices", "tickets"):
        assert table in TABLES
        del data["tables"][table]
    new = SqliteStore()
    import_all(new, data)
    assert new.load_party("g", "Lanterns") and new.notices("g") == {} and new.tickets("g") == []


def test_the_words_are_true(tree):
    """Raids (Plan 18): the welcome, the FAQ and the command list know of them."""
    welcome, faq = (Path(f).read_text(encoding="utf-8") for f in FILES)
    answers = dict(re.findall(r"^\*\*(.+?)\*\*\n(.+)$", faq, flags=re.MULTILINE))
    assert "raid" in welcome and "raid" in answers["What's the difference between a quest and a campaign?"]
    assert "In a raid, only if everyone falls." in answers["Can my character die?"]
    quest = next(c for c in tree.get_commands() if c.name == "quest")
    assert "raid" in quest.description and "raid" in quest.get_command("start").description
