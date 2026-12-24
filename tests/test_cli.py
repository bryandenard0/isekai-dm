import pytest

from isekai_dm.cli import main


def test_demo_is_reproducible(capsys):
    assert main(["demo", "--seed", "7"]) == 0
    first = capsys.readouterr().out
    main(["demo", "--seed", "7"])
    assert capsys.readouterr().out == first
    assert "STATUS · Kaito · Lv 1 Rogue" in first
    assert "📘 Your Dex save is +5" in first
    assert "Kunai (Dagger rules)" in first


def test_different_seeds_can_differ(capsys):
    outputs = set()
    for seed in range(5):
        main(["demo", "--seed", str(seed)])
        outputs.add(capsys.readouterr().out)
    assert len(outputs) > 1


def test_fight_demo_is_reproducible(capsys):
    assert main(["fight", "--seed", "3"]) == 0
    first = capsys.readouterr().out
    main(["fight", "--seed", "3"])
    assert capsys.readouterr().out == first
    assert "Initiative" in first
    assert "defeated" in first or "falls unconscious" in first or "knocked out" in first


def test_spells_demo_is_reproducible(capsys):
    main(["spells", "--seed", "2"])
    first = capsys.readouterr().out
    main(["spells", "--seed", "2"])
    assert capsys.readouterr().out == first
    assert "✨" in first and "Slots left" in first


def test_classes_demo_is_reproducible(capsys):
    main(["classes", "--seed", "4"])
    first = capsys.readouterr().out
    main(["classes", "--seed", "4"])
    assert capsys.readouterr().out == first
    assert "🔥" in first and "Level 3 Barbarian" in first


def test_party_2_demo_is_reproducible(capsys):
    main(["classes", "--party", "2"])
    first = capsys.readouterr().out
    main(["classes", "--party", "2"])
    assert capsys.readouterr().out == first
    for shown in ("Level 3 Monk", "Flurry of Blows", "🛡️", "✨ Aria smites", "Hunter's Mark", "👁️", "party wins"):
        assert shown in first


def test_party_3_demo_is_reproducible(capsys):
    main(["classes", "--party", "3"])
    first = capsys.readouterr().out
    main(["classes", "--party", "3"])
    assert capsys.readouterr().out == first
    for shown in ("Level 3 Bard", "🎵", "adds Bardic Inspiration", "✂️", "☀️", "🌿", "damage (half).", "party wins"):
        assert shown in first


def test_party_4_demo_is_reproducible(capsys):
    main(["classes", "--party", "4"])
    first = capsys.readouterr().out
    main(["classes", "--party", "4"])
    assert capsys.readouterr().out == first
    for shown in ("Level 3 Druid", "Wild Shape forms", "Metamagic", "Invocations", "🐾", "🌸", "✨", "🔮",
                  "Agonizing Blast", "😈", "party wins"):
        assert shown in first, shown


def test_board_demo_is_reproducible(capsys):
    main(["board"])
    first = capsys.readouterr().out
    main(["board"])
    assert capsys.readouterr().out == first
    for shown in ("    A  B  C", "███", "🏃", "⚠️", "opportunity attack", "Disadvantage:", "party wins"):
        assert shown in first, shown


def test_main_survives_a_cp1252_stdout(monkeypatch):
    import io
    import sys

    raw = io.BytesIO()
    fake = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", fake)
    main(["spells"])
    fake.flush()
    assert "⚔️" in raw.getvalue().decode("utf-8")


def test_night_demo_is_reproducible(capsys):
    main(["board", "--scene", "night"])
    first = capsys.readouterr().out
    main(["board", "--scene", "night"])
    assert capsys.readouterr().out == first
    for needle in (" ? ", "(only Kaito sees this)", "hides", "cover from", "👂", "💡", "drops the torch"):
        assert needle in first, needle
    assert "spots" in first or "finds" in first
    assert "party wins" in first or "knocked out" in first


def test_spells_board_demo_is_reproducible(capsys):
    main(["board", "--scene", "spells"])
    first = capsys.readouterr().out
    main(["board", "--scene", "spells"])
    assert capsys.readouterr().out == first
    for needle in ("Cone east from Rin catches Goblin 1 and Goblin 2.", " * ", "Key: ███ wall · ▒ rubble · * spell area",
                   "🌑 Rin's Darkness fills", "▓ Darkness (Rin)", "can't see", "out of Divine Spark's range (30 ft)",
                   "💡"):
        assert needle in first, needle
    assert "party wins" in first or "knocked out" in first


def test_gifts_build_prints_summary(capsys, tmp_path):
    import json

    from isekai_dm.gifts.generate import DATA_PATH
    out = tmp_path / "gifts.json"
    assert main(["gifts", "build", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Kept: C 500 · B 300 · A 150 · S 50" in text
    assert "Rejected as over budget" in text
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(DATA_PATH.read_text(encoding="utf-8"))


def test_gifts_demo_is_reproducible(capsys):
    assert main(["gifts"]) == 0
    first = capsys.readouterr().out
    main(["gifts"])
    assert capsys.readouterr().out == first
    for needle in ("The library: 120 Gifts, 70 for fights and 50 for the story.", "🌀 Offer 1 · ", "🌀 Offer 2 · ",
                   "🌀 Offer 3 · ", "STATUS · Hana", "🌀 Gift:", "Drawback:", "💡 Gifts are this world's house rules",
                   "return to the pool"):
        assert needle in first, needle
    assert first.count(" · Rank ") >= 3
    fight = first.split("⚔️ Three goblins hold a shrine gate.")[1]
    at = 0
    for moment, name in (("As the fight starts", "Marching Song"), ("On your turn", "Nail Rain"),
                         ("When you miss", "Second Glance"), ("When you're hit", "Mirror Wound"),
                         ("When an ally falls", "Returning Tide")):
        at = fight.index(f"— {moment}: {name} —", at)
        assert f"🌀 {name}: " in fight[at:].split("\n— ")[0], name
    assert "⛔" not in first


def test_gifts_list_prints_all_120(capsys):
    from isekai_dm.gifts.library import unique_library
    assert main(["gifts", "list"]) == 0
    first = capsys.readouterr().out
    main(["gifts", "list"])
    assert capsys.readouterr().out == first
    assert all(f"🌀 {g.name} · Rank {g.rank}" in first for g in unique_library())
    assert [first.index(f"=== Rank {r}") for r in "CBAS"] == sorted(first.index(f"=== Rank {r}") for r in "CBAS")
    assert "house rule" in first and "{" not in first


def test_bot_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run"]) == 0
    first = capsys.readouterr().out
    main(["bot", "--dry-run"])
    assert capsys.readouterr().out == first
    for needle in ("Party Lanterns created", "2 of 4 here; a session needs 3", "🎲 The DM is not connected yet",
                   "Session ended", "paused after 30 minutes", "STATUS · Kaito", "only Kaito sees this"):
        assert needle in first, needle
    shown = first.split("=== The party log")[0]
    # with no API key the DM is offline: two opening scenes and three bursts, one reply each
    assert shown.count("[#Lanterns thread] 🎲 The DM is not connected yet") == 5


def test_bot_without_token(capsys, monkeypatch, tmp_path):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)                             # no .env here
    assert main(["bot"]) == 2
    assert "Set DISCORD_TOKEN (see .env.example)." in capsys.readouterr().err


def test_admin_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "admin"]) == 0
    first = capsys.readouterr().out
    main(["bot", "--dry-run", "admin"])
    assert capsys.readouterr().out == first
    for needle in ("The goddess considers the claim.", "🩸 Sibling claim", "[Approve] [Deny]",
                   "Only members with the isekai-admin role", "✅ Approved", "STATUS · Mei", "switched off",
                   "🤖 AI: $0.00 of $20.00", "📨 DM to"):
        assert needle in first, needle
    assert "<@" not in first                                 # mentions are shown as names


def test_dm_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "dm"]) == 0
    first = capsys.readouterr().out
    main(["bot", "--dry-run", "dm"])
    assert capsys.readouterr().out == first
    for needle in ("Aetheris", "🎲 Kaito · Dexterity save", "vs DC 12", "🤖 AI: $0.0", "run out of ink",
                   "## New messages", "the DM opens the scene there"):
        assert needle in first, needle
    roll = next(line for line in first.splitlines() if "🎲 Kaito · Dexterity save" in line)
    assert roll.index("🎲") < first.index("You catch the lip of the hole")    # the roll comes before the story
    assert "Aetheris is a world reborn" not in first.split("=== What the DM read")[1]   # the primer is cached, not shown


def test_live_check_without_a_key(capsys, monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)                             # no .env here
    assert main(["bot", "--live-check"]) == 2
    assert "Set ANTHROPIC_API_KEY (see .env.example)." in capsys.readouterr().err


def test_story_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "story"]) == 0
    first = capsys.readouterr().out
    main(["bot", "--dry-run", "story"])
    assert capsys.readouterr().out == first
    for needle in ("📖 Session summary", "📜 Previously on…", "STORY ─ Kaito", "/admin lore list",
                   "Another party's account of The Ferryman was kept.", "✏️", "# World bible"):
        assert needle in first, needle
    assert first.index("📖 Session summary: Rin") < first.index("📖 Session summary: Kaito")   # Embers finish first
    assert first.index("📜 Previously on…") < first.index("Morning on Lantern Quay")


def test_teach_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "teach"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "teach"])
    assert capsys.readouterr().out == out
    steps = ["🎲 Kaito · Dexterity save", "💡 A saving throw is Kaito resisting something.",
             "🎲 Mira · Perception (Wisdom) check", "because Mira is trained in Perception",
             "🎲 Kaito · Dexterity save", "🎲 Kaito · Acrobatics (Dexterity) check", "💡 An ability check tests what Kaito",
             "Mira: /tips off", "LESSONS ─ Kaito", "STORY THREADS ─ Kaito", "🧵 Saved.",
             "📖 Session summary", "## Spotlight\nMira has gone 1 session without a story moment of their own.",
             "## Lessons still to learn\nMira hasn't made a saving throw yet."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1
    second_save = out.index("🎲 Kaito · Dexterity save", out.index("🎲 Mira"))
    assert not out[second_save:].split("\n", 2)[1].strip().startswith("[#Lanterns thread] 💡")


def test_void_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "void"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "void"])
    assert capsys.readouterr().out == out
    steps = ["Haru: /reincarnate", "(a private thread opens: ✨ The White Void · Haru)",
             "Rogue: Sneaky, precise, hits hard when the enemy is not looking.", "✔️ Rogue",
             "Criminal: raises Dexterity, Constitution, Intelligence",
             "Haru in the White Void: Which background suits a Rogue?", "✨ Criminal fits a Rogue nicely", "✔️ Criminal", "Human: Medium, speed 30 ft.",
             "Dexterity 15 + 2 → 17 (+3)", "Swapping Strength with…", "Strength 12 → 12 (+1)",
             "Picked: Acrobatics, Perception, Deception, Investigation.", "Your starting kit as a Rogue:",
             "What is your name in this world?",
             "Kept. When portraits arrive", "↩️ You went back.", "So far: ", "✔️ Keep it", "Who were you in your old life?", "How did you die?",
             "What do you miss, or still want?", "[Keep it] · [Redraft (once)] · [I'll write my own]",
             "Goal: Keep the promises you make here, every one.", "[Keep it] · [I'll write my own]",
             "One last thing: my gift to you.", "🌀 A Gift is this world's house rule",
             "STATUS · Haru Sato · Lv 1 Rogue", "📖 How to read your Status",
             "the two you're trained in: **Dexterity** and **Intelligence**.", "Haru Sato opens their eyes in Aetheris."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1


def test_fight_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "fight"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "fight"])
    assert capsys.readouterr().out == out
    steps = ["⚔️ A fight! Two goblins burst from behind the broken altar of the shrine.", "Initiative:",
             "[What can I do?] · [Need more time (+2 min)]", "Kaito in #Lanterns thread: I run into the incense smoke at A8 and hide there.",
             "📝 Kaito: move to A8, then hide.", "⚠️ Moving out of Goblin Warrior 1's reach provokes an opportunity",
             "[Move anyway] · [Disengage first]", "Kaito: /board", "🖼️ [Kaito's own board, as an image]",
             "(only the player sees this)", "Kaito presses [Move anyway]", "👍 Kaito moves anyway.",
             "Mira: /attack Goblin Warrior 1", "📝 Mira: attack Goblin Warrior 1 with the Katana.",
             "⚔️ Goblin Warrior 1 attacks Kaito with Scimitar.", "🫥 Kaito hides (Stealth ",
             "Steel scrapes on stone", "[only Kaito sees this, by direct message] 🖼️ [Kaito's own board, as an image]",
             "Round 2. Post what you do", "🖼️ [the board, as an image]", "⌛ Mira hesitates and takes the Dodge action.", "Kaito falls unconscious!", "Goblin Warrior 1 is defeated.",
             "🏁 The fight is over: the party wins.", "📚 Kaito learned: Attack rolls and AC, Initiative, Damage",
             "The last goblin falls.", "✅ Initiative", "⬜ Short and long rests · comes with rests"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1



def test_fight_dry_run_saves_its_boards(tmp_path, capsys):
    pytest.importorskip("PIL")
    first, second = tmp_path / "a", tmp_path / "b"
    assert main(["bot", "--dry-run", "fight", "--boards", str(first)]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "fight", "--boards", str(second)])
    names = sorted(f.name for f in first.iterdir())
    assert names[:2] == ["01-board.png", "02-kaito.png"] and len(names) >= 4
    assert all((first / n).read_bytes() == (second / n).read_bytes() for n in names)   # reproducible
    assert f"saved to {first / '02-kaito.png'}" in out


def test_tournament_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "tournament"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "tournament"])
    assert capsys.readouterr().out == out
    steps = ["=== Session 1 ===", "⬆️ Kaito reaches level 2.",
             "🖼️ [the level-up cards, as an image]", "[only Kaito sees this, by direct message] ⬆️ Level 2 Rogue",
             "=== Session 2 ===", "⬆️ Mira reaches level 3.", "🌟 Your subclass: Champion.",
             "🏟️ the Ember Cup opens at the old arena at Saltmere.", "[As a team] · [Each of us alone]",
             "🗳️ Kaito votes As a team.", "✅ Decided: As a team.", "— The bracket —",
             "⚔️ A fight! Round 1 of the Ember Cup: the party against ", "🎓 Kaito has finished the tutorial.",
             "=== After the tournament ===", "Champion: "]
    at = 0
    for step in steps:
        at = out.index(step, at)


def test_death_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "death"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "death"])
    assert capsys.readouterr().out == out
    steps = ["=== Kaito and Mira graduated at level 3; Rin is still in the tutorial ===",
             "⚔️ A fight! A hobgoblin holds the ruined bridge-tower",
             "=== Rin falls, and is safe ===", "Rin takes",
             "=== Mira falls, and Kaito saves her ===", "Kaito: /do help Mira",
             "🩹 Kaito tends Mira: Medicine", "a success. Mira is stable.",
             "=== Kaito falls, with no one left to tend him ===", "💀 Kaito's death saving throw:",
             "✝ Kaito has died.", "[only Kaito sees this, by direct message] 💀 Kaito is dying.",
             "🏁 The fight is over: the party falls.",
             "[only Kaito sees this, by direct message] ✝ Kaito has died. Their story stays in /journal Kaito (fallen).",
             "The hobgoblin slips away into the rain", "✝ Fell in battle:", "✝ Kaito has fallen.",
             "STATUS · Kaito (fallen) ✝", "- The Fall of Kaito: Kaito died in battle",
             "✨ The White Void opens for you.",
             "You've done this before: teaching tips start off. /tips on brings them back."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "Rin has died" not in out and "Mira has died" not in out


def test_abilities_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "abilities"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "abilities"])
    assert capsys.readouterr().out == out
    steps = ["=== Three classes, three lists ===", "ABILITIES ─ Goro", "Rage · bonus action · 3 left",
             "ABILITIES ─ Aria", "Ember Veins · after a hit", "ABILITIES ─ Lin", "Deflect Attacks · on",
             "💡 You could also try Rage", "📝 Goro: Rage, then move to C4, then Reckless Attack, then attack",
             "then Flurry of Blows (topple) on", "🔥 Goro enters a Rage!", "Goro attacks recklessly",
             "🏁 The fight is over: the party wins.", "📚 Goro learned:", "Rage, Reckless Attack"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    for step in ("Aria smites", "Aria's Divine Smite needed a hit, so nothing was spent.", "Lin deflects",
                 "🌀 Ember Veins: +", "Drawback"):
        assert step in out, step
    assert "⛔" not in out


def test_levels_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "levels"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "levels"])
    assert capsys.readouterr().out == out
    steps = ["=== Three graduates, level 3 ===", "⬆️ Mira reaches level 4.", "🌀 Mira's Gift awakens.",
             "🖼️ [the level-up cards, as an image]", "[only Mira sees this, by direct message] 🖼️ [the level-up card, ",
             "⬆️ Level 4 Fighter", "🌀 Your Gift awakens:", "Its price is unchanged.", "/character pick",
             "picks for level 4", "✅ New cantrip: Ray of Frost → Shocking Grasp",
             "🌙 Long Rest", "⬆️ Mira reaches level 5.", "✨ Extra Attack", "🌀 Your Gift awakens:",
             "Rin casts Fireball (level 3 slot)", "Stunning Strike", "🏁 The fight is over: the party wins.",
             "Short Rest"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out and "is Stunned" in out and "has died" not in out


def test_classes_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "classes"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "classes"])
    assert capsys.readouterr().out == out
    steps = ["=== Two new classes in the White Void ===", "Pugilist: A brawler", "Rocco's player presses [Pugilist]",
             "Weapons: Club, Handaxe", "Rocco wakes", "Iris's player presses [Iaijutsu Practitioner]",
             "Weapons: Iai Blade", "Iris wakes", "=== Level 1: the ferry landing ===", "/ability Bonus Punch",
             "Iris draws: +", "/ability Sheathe", "Iai Blade: drawn", "🏁 The fight is over: the party wins.",
             "=== Level 3: a subclass each ===", "⬆️ Rocco reaches level 3.", "✅ Subclass: School of Resilience → School of Patience",
             "=== Level 5: the old mill ===", "⬆️ Rocco reaches level 5.", "/do grapple", "is Grappled", "Concentrated Blow",
             "One-Two Punch", "Haymaker", "double damage", "🏁 The fight is over: the party wins.", "Moxie"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out and "has died" not in out


def test_hound_dry_run_is_reproducible(capsys):
    assert main(["bot", "--dry-run", "hound"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "hound"])
    assert capsys.readouterr().out == out
    steps = ["=== A brawler and a hound ===", "Rocco: /hound", "Biscuit", "HP 30/30", "Rocco: /hound name:Rex",
             "=== The toll bridge ===", "Hound's Bite", "One-Two Punch", "Rex has fallen",
             "🏁 The fight is over: the party wins.", "=== A minute at its side ===", "Rocco: /hound action:revive",
             "gets up", "=== The arm in the dark ===", "Nell: /cast Hex", "the Dread Hand, for 3 rounds", "strikes back",
             "🏁 The fight is over: the party wins."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out and "has died" not in out


def test_casters_dry_run(capsys):
    assert main(["bot", "--dry-run", "casters"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "casters"])
    assert capsys.readouterr().out == out
    steps = ["=== Two against the cellar ===", "Cultist Fanatic 1 casts Hold Person.", "Failure: Paralyzed.",
             "Mira can still post a plan", "to keep concentrating on Hold Person",
             "concentration breaks: Hold Person ends", "Mira attacks Cultist Fanatic 1", "🏁 The fight is over: the party wins.",
             "=== The Priest's last word ===", "Sora and Mira are blessed", "Priest 1 casts Spirit Guardians.",
             "👻 Spirit Guardians: Sora", "concentration breaks: Spirit Guardians ends", "=== The top of the stairs ===",
             "Cultist Fanatic 1 casts Hold Person.", "↩️ Rin answers with Counterspell", "The spell comes to nothing.",
             "=== The grove ===", "Dryad 1 casts Entangle.", "Restrained", "Sora: /do escape", "The vines wither.",
             "Sora is already free.",
             "🏁 The fight is over: the party wins."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out and "has died" not in out


def test_treasure_dry_run(capsys):
    assert main(["bot", "--dry-run", "treasure"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "treasure"])
    assert capsys.readouterr().out == out
    steps = ["=== What the bandits had ===", "💰 **Treasure** (house rule)", "🪙", "🎲", "takes it.",
             "/inventory", "Attuned (0 of 3)", "/item attune", "At the next rest", "✨", "is attuned to the",
             "=== The potion and the scroll ===", "/item use Spell Scroll of Fireball", "Fireball",
             "is dying", "/item use Potion of Healing target:Rin", "🧪",
             "=== The shop ===", "🛒 **The Gilded Newt** is open", "/shop", "**Magic**", "/buy Diamond",
             "Sora buys a Diamond for 300 gp", "/buy Plate Armor", "short.",
             "=== One diamond ===", "Rin has died", "casts Revivify", "Rin is alive",
             "=== A champion's prize ===", "A messenger from the Ember Cup", "prize:", "never sold"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out


def test_duels_dry_run(capsys):
    assert main(["bot", "--dry-run", "duels"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "duels"])
    assert capsys.readouterr().out == out
    steps = ["=== Four friends and a sandpit ===", "/duel challenge", "[Accept]", "Mira presses [Accept]",
             "Sora presses [Accept]", "/attack", "(only the player sees this)", "has a plan", "wins the duel",
             "exactly as before the duel",
             "=== A fight to the death, and mercy ===", "/duel lethal", "[#admins]", "/duel answer", "It was my sword first",
             "presses [Approve]", "Kaito presses [Ready]", "Mira presses [Ready]", "is down and dying", "presses [Spare",
             "wakes with 1 HP", "own character: 1 HP",
             "=== The second time ===", "presses [Finish", "finishes", "has died", "killed by",
             "=== Against each other ===", "one champion", "The final of the Ember Cup: Rin against Sora",
             " beat ", "Hall of Champions", "prize:", "has finished the tutorial"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    assert "⛔" not in out and "CHANGED" not in out


def test_senpai_dry_run(capsys):
    assert main(["bot", "--dry-run", "senpai"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "senpai"])
    assert capsys.readouterr().out == out
    steps = ["=== Two parties, two Senpai ===", "will look after Lanterns", "will look after Foxes",
             "/senpai", "(only the player sees this)", "/senpai swap:True", "looks after Lanterns from now on",
             "=== Holding back ===", "makes an opening", "stops holding back", "⚔️ ",
             "The fight is over",
             "=== The late joiner ===", "watch from the stands", "the Frost Cup", "Goro against",
             "Goro has finished the tutorial", "says goodbye"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + len(step)
    import re
    met = re.findall(r"🌸 (\w+)-senpai will look after", out)
    assert len(met) >= 2 and met[0] != met[1]
    assert "⛔" not in out


def test_art_dry_run(capsys, tmp_path):
    assert main(["bot", "--dry-run", "art"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "art"])
    assert capsys.readouterr().out == out
    steps = ["=== A first portrait ===", "[Paint me]", "[Reroll (2 left)]",
             "=== Two rerolls ===", "The old one is on the left", "[Keep the new one]", "[Reroll (1 left)]",
             "The old one is on the left", "[Keep the old one]", "Your next reroll comes",
             "=== A new character ===", "[Paint me]", "Your next reroll comes",
             "=== Faces on the board ===", "⚔️ ", "🖼️ [the board, with the faces of Mira and Rin]",
             "=== Ninety days ===", "Day 83", "[Keep forever]", "Mira's portrait is kept forever", "Day 90",
             "Rin: /portrait", "[Paint me]", "Mira: /portrait", "Your portrait."]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, f"{step!r} after {out[max(0, at - 300):at + 600]}"
        at = found + len(step)
    assert "⛔" not in out and "<t:" not in out
    assert "5 paintings" in out
    main(["bot", "--dry-run", "art", "--boards", str(tmp_path / "pictures")])
    names = [p.name for p in sorted((tmp_path / "pictures").glob("*.png"))]
    assert len(names) >= 6 and any("board" in n for n in names) and any("portrait" in n for n in names)


def test_places_dry_run(capsys, tmp_path):
    assert main(["bot", "--dry-run", "places", "--boards", str(tmp_path)]) == 0
    first = capsys.readouterr().out
    main(["bot", "--dry-run", "places", "--boards", str(tmp_path)])
    assert capsys.readouterr().out == first
    order = ["=== An arrival ===", "[a painting of Saltmere]", "Old Mill lies north, near", "=== Coming back ===",
             "=== Three a session ===", "3 places this session", "=== The map ===", "=== Saltmere burns ===",
             "Saltmere has changed", "[a painting of Saltmere]", "=== The other party returns ===", "so this cost nothing"]
    at = -1
    for text in order:
        at = first.find(text, at + 1)
        assert at >= 0, text
    names = [p.name for p in tmp_path.iterdir()]
    assert any("map" in n for n in names) and any("Saltmere" in n for n in names)


def test_quests_dry_run(capsys):
    assert main(["bot", "--dry-run", "quests"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "quests"])
    assert capsys.readouterr().out == out
    steps = ["=== The board ===", "being written", "new post", "Quests are for graduates",
             "=== A solo quest ===", "You can't die here", "Reward for The Lamp on Pier Nine", "another light answers", "✅ Done",
             "Session summary", "Contact, from The Lamp on Pier Nine", "=== Deadly ===", "for good", "Left on the board",
             "=== An adventure for two ===", "[Start]", "You can die here", "on a quest. The session can start",
             "The fight is over", "Reward for Salt for the Wolves", "=== Left in silence ===", "Left unfinished",
             "=== The campaign hears ===", "It left a contact", "Session started", "of which quests:", "never give a level"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1
    assert "Wen's daughter signals" not in out and "own lost dog" not in out        # the secrets stay secret


def test_raids_dry_run(capsys):
    assert main(["bot", "--dry-run", "raids"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "raids"])
    assert capsys.readouterr().out == out
    steps = ["=== A raid goes up ===", "0 of 8 here", "whole raid falls, Kaito can die", "[I'm sure]", "6 of 8",
             "[Call everyone]", "=== The call ===", "@Mira @Sora @Rin @Goro @Mei", "(5 of 6)", "without Mei",
             "=== Guards ===", "⏰ @Goro", "the party wins", "=== The boss ===", "Short Rest", "acts out of turn", "Kaito falls", "Kaito regains",
             "the party wins", "=== What it wins ===", "Reward for The Quarry King", "✅ Done",
             "=== What the world remembers ===", "brought down Old Grist at Saltmere", "=== A raid that is lost ===",
             "whole raid has fallen", "death saving throw", "the party falls", "It ended badly",
             "threw back a raid on Saltmere", "never give a level"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1
    assert "let him in" not in out and "Tess's mother" not in out                  # the secrets stay secret


def test_welcome_dry_run(capsys):
    pytest.importorskip("discord")
    assert main(["bot", "--dry-run", "welcome"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "welcome"])
    assert capsys.readouterr().out == out
    steps = ["=== #welcome-to-aetheris ===", "# Welcome to Aetheris", "[Wake in the White Void]", "=== #faq ===",
             "Do I need to know D&D?", "Who do I tell?", "=== #commands ===", "`/reincarnate`", "`/ticket open`", "=== #tickets ===",
             "[Something's broken]", "=== A ticket ===", "My sword vanished", "only you and the admins", "[Close]",
             "(#isekai-admin) 🎫 Ticket 1 from <@u1>: Something's broken.", "=== One too many ===", "You have 3 tickets open",
             "=== Closing it ===", "Only the player who opened a ticket", "🔒 <@u9> closed this ticket.",
             "(locked)", "(#isekai-admin, edited) ✅ Ticket 1", "=== What's still open ===", "Ticket 2"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1
    assert out.count("My sword vanished") == 1                    # in the thread, and nowhere else


def test_solo_dry_run(capsys):
    assert main(["bot", "--dry-run", "solo"]) == 0
    out = capsys.readouterr().out
    main(["bot", "--dry-run", "solo"])
    assert capsys.readouterr().out == out
    steps = ["Kaito: /tutorial", "(only the player sees this)", "A thread named Kaito's Tale opens", "@Kaito This is your story.",
             "Session started for Kaito's Tale", "🌸", "Rain drums", "one enemy, not 2", "A fight", "/session end",
             "Another day", "Session started", "➡️ #Kaito's Tale", "Mira joins Kaito's Tale", "1 of 2 here"]
    at = 0
    for step in steps:
        found = out.find(step, at)
        assert found >= 0, step
        at = found + 1
