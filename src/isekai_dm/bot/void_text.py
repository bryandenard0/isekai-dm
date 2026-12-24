"""The goddess's words in the White Void: one screen (text and buttons) per step. Class pitches are written out;
species and background summaries and the kit are built from the SRD and the kit tables, so they can't drift from the
rules."""
from __future__ import annotations

import textwrap
from dataclasses import dataclass

from isekai_dm.bot.kits import KITS
from isekai_dm.bot.profiles import GENDERS
from isekai_dm.bot.void import QUESTIONS, TYPED, skill_choice, typed_so_far
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import drawback_text, heat_text, power_text, where_text
from isekai_dm.gifts.parts import RANK_WORDS
from isekai_dm.rules.abilities import ABILITIES, ABILITY_NAMES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, speed
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd

ASK = "Ask me anything about this before you choose."
PITCHES = {
    "Barbarian": "Rage, shrug off blows, and hit hardest up close.",
    "Bard": "Magic through music and words; help your friends shine.",
    "Cleric": "A god's power to heal, protect and smite.",
    "Druid": "Nature's magic; heal, entangle, and later take beast shapes.",
    "Fighter": "The best with weapons and armor; steady in any fight.",
    "Iaijutsu Practitioner": "One perfect cut from the scabbard. (Homebrew)",
    "Monk": "Fast, unarmored, with martial arts and focus.",
    "Paladin": "A holy knight: heavy armor, healing touch, smiting strikes.",
    "Pugilist": "A brawler: tough, stubborn, and armed with fists. (Homebrew)",
    "Ranger": "A hunter and tracker with bow, blade and nature magic.",
    "Rogue": "Sneaky, precise, hits hard when the enemy is not looking.",
    "Sorcerer": "Born with magic; bends spells to your will.",
    "Warlock": "Magic from a pact with a mysterious patron.",
    "Wizard": "Learned magic from a spellbook; the widest choice of spells.",
}
GIFT_LABEL = "🌀 A Gift is this world's house rule, not standard D&D."


@dataclass(frozen=True)
class VoidButton:
    label: str
    value: str
    style: str = "secondary"
    disabled: bool = False


@dataclass(frozen=True)
class Screen:
    text: str
    buttons: tuple[VoidButton, ...] = ()


def _signed(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def chosen_text(srd: Srd, step: str, c: dict) -> str:
    """What the goddess says right after a choice."""
    if step == "class":
        return (f"{c['class']} it is. Your class sets your hit points, your saving throws and what you're trained "
                "in. On your Status screen: the top line, HP, and the two abilities in gold: the saving throws your class is "
                "trained in.")
    if step == "background":
        return (f"{c['background']} it is. Your background raises your ability scores and gives you two skills and "
                "a feat.")
    if step == "draft":
        return ("Then it's yours. If it ever stops fitting, rewrite any of it with /character story."
                if c.get("chose_own") else "Then it's yours.")
    if step == "species":
        return f"{c['species']} it is. Your species sets your size and speed and gives you its traits."
    return ""


def background_summary(srd: Srd, name: str) -> str:
    b = srd.background(name)
    abilities = ", ".join(ABILITY_NAMES[a["index"]] for a in b["ability_scores"])
    skills = [p["name"].removeprefix("Skill: ") for p in b["proficiencies"] if p["index"].startswith("skill-")]
    tools = [p["name"].removeprefix("Tool: ") for p in b["proficiencies"] if p["index"].startswith("tool-")]
    tools += [c["desc"].split(" (")[0].removeprefix("Choose ") for c in b.get("proficiency_choices", [])]
    tool = tools[0] if tools else "none"
    return (f"{b['name']}: raises {abilities}; skills {' and '.join(skills)}; tool {tool}; "
            f"Origin feat {b['feat']['name']}.")


def species_summary(srd: Srd, name: str) -> str:
    s = srd.species(name)
    traits = ", ".join(t["name"] for t in s["traits"])
    size = s.get("size") or " or ".join(o["size"] for o in s["size_options"]["from"]["options"])
    return f"{s['name']}: {size}, speed {s['speed']} ft.; {traits}."


def _scores_text(c: dict) -> str:
    rows = []
    for a in ABILITIES:
        base, inc = c["scores"][a], c["increase"].get(a, 0)
        extra = f" + {inc}" if inc else ""
        rows.append(f"{ABILITY_NAMES[a]} {base}{extra} → {base + inc} ({_signed(modifier(base + inc))})")
    return "\n".join(rows)


def kit_lines(srd: Srd, cls: str) -> list[str]:
    kit = KITS[cls]
    lines = []
    if kit.armor:
        lines.append(f"Armor: {srd.equipment(kit.armor)['name']}" + (" and a shield" if kit.shield else ""))
    elif kit.shield:
        lines.append("A shield")
    if kit.weapons:
        lines.append(f"Weapons: {', '.join(kit.weapons)}")
    for key, value in kit.options.items():
        label = {"weapon_masteries": "Weapon masteries", "fighting_style": "Fighting Style", "order": "Order",
                 "invocations": "Eldritch Invocation", "pact_weapon": "Pact weapon"}.get(key, key)
        lines.append(f"{label}: {', '.join(value) if isinstance(value, list) else value}")
    if kit.expertise:
        lines.append("Expertise: your two best-fitting trained skills (proficiency counts double)")
    if kit.cantrips:
        lines.append(f"Cantrips: {', '.join(kit.cantrips)}")
    if kit.prepared:
        lines.append(f"Prepared spells: {', '.join(kit.prepared)}")
    if kit.spellbook:
        lines.append(f"Spellbook: {', '.join(kit.spellbook)}")
    return lines or ["Your fists, your wits and the clothes you died in. Monks fight best that way."]


def gift_offer_text(gift_id: str) -> str:
    g = gift(gift_id)
    where = where_text(g)
    lines = [f"{g.name} · Rank {g.rank} ({RANK_WORDS[g.rank]})", f"   {where + ': ' if where else ''}{power_text(g)}",
             f"   Drawback: {drawback_text(g)}"]
    heat = heat_text(g)
    if heat:
        lines.append(f"   Story heat: {heat}")
    return "\n".join(lines)


VETERAN = "You've done this before: teaching tips start off. /tips on brings them back."


BACK = "← Back"


def screen(srd: Srd, c: dict) -> Screen:
    """The goddess's message and buttons for the creation's current step, with a way back after the first."""
    step, shown = c["step"], _screen(srd, c)
    if step in TYPED:
        kept = typed_so_far(c)
        if kept is not None:
            note = f"\n\nSo far: {textwrap.shorten(kept, 300, placeholder='…')}\nType a new answer to change it."
            if step in QUESTIONS and c["draft"] is not None:
                note += ("\nNew answers go in your story in your own words: your redraft is used." if c["redrafted"]
                         else "\nA new answer uses your one redraft.")
            shown = Screen(shown.text + note, (VoidButton("Keep it", "keep", "success"),))
    writing = step == "draft" and c["draft"] is None
    if step in ("class", "status") or writing:
        return shown
    return Screen(shown.text, (*shown.buttons, VoidButton(BACK, "back")))


def _picks(c: dict, key: str, names) -> tuple[VoidButton, ...]:
    """A button for each name; the one chosen before going back is green."""
    return tuple(VoidButton(n, n, "success" if n == c.get(key) else "secondary") for n in names)


def _screen(srd: Srd, c: dict) -> Screen:
    step = c["step"]
    if step == "class":
        lines = ["✨ Welcome, traveler. You died, and you are not done. Let's choose who you'll be in Aetheris.",
                 *([VETERAN] if c.get("veteran") else []), "First, your class: what you're best at.", ""]
        lines += [f"{name}: {pitch}" for name, pitch in PITCHES.items()]
        lines += ["", "(In a hurry? /reincarnate cancel, then /character pregen gives you a ready-made character.)",
                  "", ASK]
        return Screen("\n".join(lines), _picks(c, "class", PITCHES))
    if step == "background":
        names = [b["name"] for b in srd._backgrounds.records]
        text = "\n".join(["Your background: who you were in this world's story before you arrived.", "",
                          *(background_summary(srd, n) for n in names), "", ASK])
        return Screen(text, _picks(c, "background", names))
    if step == "species":
        names = [s["name"] for s in srd._species.records]
        text = "\n".join(["Your species: the body you wake in.", "", *(species_summary(srd, n) for n in names),
                          "", ASK])
        return Screen(text, _picks(c, "species", names))
    if step == "gender":
        text = ("Are you male, female or non-binary here? It needn't be what you were before. It changes no rules: the "
                "artist paints you by it, and the DM speaks of you by it. You can change it later with /portrait.")
        return Screen(f"{text}\n\n{ASK}", _picks(c, "gender", GENDERS))
    if step == "scores":
        lines = [(f"Your ability scores: the standard array, 15, 14, 13, 12, 10 and 8, arranged for {a_or_an(c['class'])}, "
                 f"with your {c['background']} background's increase."), "", _scores_text(c), "",
                 ("Each score gives a modifier: (score − 10) ÷ 2, rounded down. That modifier is added to every d20 "
                 "roll that uses the ability. On your Status screen: the six scores at the top.")]
        if c["swap"]:
            lines += ["", f"Swapping {ABILITY_NAMES[c['swap'][0]]} with…"]
        lines += ["", ASK]
        spread = sorted(c["increase"].values()) == [1, 1, 1]
        buttons = [VoidButton("Use this", "use", "success")]
        buttons += [VoidButton(f"Swap {ABILITY_NAMES[a][:3]}", f"swap:{a}") for a in ABILITIES]
        buttons.append(VoidButton("+2/+1 instead", "focus") if spread else VoidButton("Spread it +1/+1/+1", "spread"))
        return Screen("\n".join(lines), tuple(buttons))
    if step == "skills":
        count, options, known = skill_choice(srd, c)
        names = {s: srd.skill(s)["name"] for s in [*options, *known]}
        picked = ", ".join(names[s] for s in c["skills"]) or "none yet"
        text = "\n".join([
            (f"Pick {count} skills your {c['class']} is trained in. Your {c['background']} background already gives "
            f"you {' and '.join(names[s] for s in sorted(known))}."),
            f"Picked: {picked}.", "",
            ("Skills you're trained in add your proficiency bonus (+2 at level 1) whenever the DM asks for that "
             "check. /lessons shows what you've tried so far."), "", ASK])
        buttons = [VoidButton(("✅ " if s in c["skills"] else "") + names[s], f"toggle:{s}") for s in options]
        buttons.append(VoidButton("Done", "done", "success", disabled=len(c["skills"]) != count))
        return Screen(text, tuple(buttons))
    if step == "kit":
        text = "\n".join([f"Your starting kit as {a_or_an(c['class'])}:", "", *(f"• {x}" for x in kit_lines(srd, c['class'])),
                          "", "Choosing your own options and spells comes later; this kit is a sound start.", "",
                          ASK])
        return Screen(text, (VoidButton("Take it", "take", "success"),))
    if step == "gift":
        text = "\n\n".join(["One last thing: my gift to you. Choose one of three, and you wake in Aetheris.", GIFT_LABEL,
                            *(gift_offer_text(g) for g in c["offers"]), ASK])
        return Screen(text, tuple(VoidButton(gift(g).name, g, "success" if g == c["gift"] else "secondary")
                                  for g in c["offers"]))
    if step == "name":
        return Screen("What is your name in this world? Type it here.")
    if step == "appearance":
        return Screen(f"{c['name']}. How do you look? Describe yourself in your own words (under 80 words).")
    if step in QUESTIONS:
        return Screen(QUESTIONS[step])
    if step == "draft":
        if c["draft"] is None:
            return Screen("The goddess writes your story…")
        d = c["draft"]
        text = "\n\n".join(["Here is your story, in your own words." if c.get("as_written") else "Here is your story as I see it.", f"Old life: {d['backstory'] or '—'}",
                            f"Goal: {d['goal'] or '—'}", f"Unfinished: {d['unfinished'] or '—'}",
                            "Keep it, ask me once more, or write your own."])
        buttons = [VoidButton("Keep it", "keep", "success")]
        if not c["redrafted"]:
            buttons.append(VoidButton("Redraft (once)", "redraft"))
        buttons.append(VoidButton("I'll write my own", "own"))
        return Screen(text, tuple(buttons))
    return Screen("")


def status_tour(srd: Srd, ch: Character) -> str:
    """How to read the card, one idea to a line, with the character's own numbers."""
    saves = sorted(ch.save_proficiencies, key=ABILITIES.index)
    trained = " and ".join(f"**{ABILITY_NAMES[a]}**" for a in saves)
    best = max(ABILITIES, key=ch.ability_scores.get)
    return "\n".join([
        "### 📖 How to read your Status",
        "**⚔️ IN A FIGHT**",
        f"> ❤️ **HP {ch.max_hp}**: how much harm you can take. At 0, you fall.",
        f"> 🛡️ **AC {armor_class(srd, ch)}**: what an attack must reach to hit you.",
        f"> 👟 **Speed {speed(srd, ch)} ft**: how far you can move on your turn.",
        "**🎲 WHEN YOU ROLL**",
        ("> 💪 **STR to CHA**: your six abilities. The number with a + or - is what you add to the roll. Your best is "
         f"**{best.upper()} {modifier(ch.ability_scores[best]):+d}**."),
        f"> 🎓 **Prof {proficiency_bonus(ch.level):+d}**: a bonus on top, for anything you're trained in.",
        f"> 🟡 **Saves**: rolls to resist danger. The two names in gold are the two you're trained in: {trained}.",
        "**✨ ONLY IN THIS WORLD**",
        "> 🌀 **Gift**: your own power, and its drawback. It's a house rule, not standard D&D.",
    ])


def arrival_text(ch: Character) -> str:
    return f"{ch.name} opens their eyes in Aetheris."
