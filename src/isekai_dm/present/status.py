"""The Status screen: the character sheet as an isekai status window."""
from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

from isekai_dm.gifts.model import UniqueGift, drawback_text, heat_text, power_text, unique_uses
from isekai_dm.rules.abilities import ABILITIES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, blade_sheathed, carries_iai_blade, save_bonus, speed
from isekai_dm.rules.feats import feat_names
from isekai_dm.rules.features import RESOURCES, max_uses, uses_left
from isekai_dm.rules.gear import items_of
from isekai_dm.rules.gift_uses import character_gift, gift_max_uses, gift_recharge, gift_uses_left
from isekai_dm.rules.hound import hound_max_hp
from isekai_dm.rules.items import coins, item_name
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant

STAR = "★"
WIDTH = 36  # columns: fits a Discord code block on a phone, so no line wraps


def _cell(ch: Character, ability: str) -> str:
    score = ch.ability_scores[ability]
    mark = f" {STAR}" if ability in ch.save_proficiencies else "  "
    return f"{ability.upper()} {score:>2} ({modifier(score):+d}){mark}"


def _blade(srd: Srd, ch: Character, fighter: Combatant | None) -> str:
    """How an Iaijutsu Practitioner's blade is: the draw needs it in its scabbard and a hand free."""
    if not carries_iai_blade(srd, ch):
        return "none carried"
    if ch.shield:
        return "no free hand"
    return "sheathed" if (fighter.sheathed if fighter else blade_sheathed(srd, ch)) else "drawn"


def status_lines(srd: Srd, ch: Character, *, fighter: Combatant | None = None) -> list[str]:
    """The card's lines before wrapping: abilities paired body/mind (★ = a saving throw you're proficient in),
    then the numbers you look up most, then weapons, resources and the Gift."""
    body, mind = ABILITIES[:3], ABILITIES[3:]
    lines = [(_cell(ch, b) + "   " + _cell(ch, m)).rstrip() for b, m in zip(body, mind, strict=True)]
    saves = ", ".join(f"{a.upper()} {save_bonus(ch, a):+d}" for a in ABILITIES if a in ch.save_proficiencies)
    extra = f" +{ch.temp_hp} temp" if ch.temp_hp else ""
    ac, feet = (fighter.ac, fighter.speed) if fighter else (armor_class(srd, ch), speed(srd, ch))
    lines += [
        "",
        f"HP {ch.current_hp}/{ch.max_hp}{extra}   AC {ac}   Speed {feet} ft",
        f"Prof {proficiency_bonus(ch.level):+d}    Saves: {saves}",
    ]
    if ch.weapons:
        lines.append("Weapons: " + ", ".join(resolve_weapon(srd, w).display_name for w in ch.weapons))
    lines.append(f"Gold: {coins(ch.copper)}")
    bound = [item_name(srd, i) for i in items_of(srd, ch) if i.attuned]
    if bound:
        lines.append(f"Attuned: {', '.join(bound)}")
    if ch.class_index == "iaijutsu-practitioner":
        lines.append(f"Iai Blade: {_blade(srd, ch, fighter)}")
    feats = feat_names(srd, ch)
    if feats:
        lines.append(f"Feats: {', '.join(feats)}")
    top = max_uses(srd, ch)
    if top:
        left = uses_left(srd, ch)
        lines.append("Resources: " + " · ".join(f"{RESOURCES[k].name} {left[k]}/{n}" for k, n in top.items()))
    if ch.hound:
        dog = ch.hound
        lines.append(f"Hound: {dog['name']}, " + ("fallen" if dog["fallen"] else f"HP {dog['hp']}/{hound_max_hp(ch)}"))
    gift = gift_lines(ch)
    return lines + ([""] + gift if gift else [])


def gift_lines(ch: Character) -> list[str]:
    """🌀 The character's Gift: a house rule, always labeled as one."""
    g = character_gift(ch)
    if g is None:
        return []
    top = gift_max_uses(ch)
    uses = f"{gift_uses_left(ch)}/{top} per {gift_recharge(ch)}" if top is not None else "always on"
    if isinstance(g, UniqueGift) and g.per == "fight":
        uses = f"{unique_uses(g, ch.level)} a fight"
    lessened = ch.gift_quest_done and g.rank in ("A", "S")
    lines = [f"🌀 Gift: {g.name} ({g.rank})",
             f"   house rule · {uses}",
             f"   {power_text(g, ch.level)}",
             f"   Drawback: {drawback_text(g, lessened)}" + (" (lessened by your quest)" if lessened else "")]
    heat = heat_text(g)
    if heat:
        lines.append(f"   Story heat: {heat}")
    return lines


def status_words(srd: Srd, ch: Character, *, duels: dict | None = None) -> str:
    """What the status card leaves out: the Gift's own words, what each trained save adds, and duels."""
    lines = [line.strip() for line in gift_lines(ch)]
    if lines:
        lines[0] = f"**{lines[0]}**"
    saves = ", ".join(f"{a.upper()} {save_bonus(ch, a):+d}" for a in ABILITIES if a in ch.save_proficiencies)
    if saves:
        lines.append(f"Saves: {saves}")
    if duels and (duels["won"] or duels["lost"]):
        lines.append(f"Duels: {duels['won']} won, {duels['lost']} lost")
    return "\n".join(lines)


def _width(line: str) -> int:
    """Columns a line takes in a terminal: emoji such as 🌀 are two wide."""
    return len(line) + sum(1 for ch in line if ord(ch) >= 0x1F300)


def wrap_line(line: str) -> list[str]:
    """One logical line as card lines of at most WIDTH columns; a continuation is indented under its first line."""
    if not line:
        return [""]
    lead = line[: len(line) - len(line.lstrip())]
    wrapper = textwrap.TextWrapper(width=WIDTH - (_width(line) - len(line)), initial_indent=lead,
                                   subsequent_indent=lead or "   ", break_long_words=False, break_on_hyphens=False)
    return wrapper.wrap(line.strip()) or [""]


def render_status(srd: Srd, ch: Character, *, fallen: bool = False, fighter: Combatant | None = None,
                  duels: dict | None = None) -> str:
    """The status window, sized for a phone: a title (on two lines when it is long), a rule, and lines that never run past WIDTH. `fighter`: the
    character in the fight they are in, whose Armor Class, Speed and blade are the ones that count."""
    class_name = srd.cls(ch.class_index)["name"]
    mark = " ✝" if fallen else ""
    name, level = f"STATUS · {ch.name}{mark}", f"Lv {ch.level} {class_name}"
    title = f"{name} · {level}"
    out = ([title] if _width(title) <= WIDTH else [*wrap_line(name), *wrap_line(level)]) + ["═" * WIDTH]
    for line in status_lines(srd, ch, fighter=fighter):
        out += wrap_line(line)
    if duels and (duels["won"] or duels["lost"]):
        out += wrap_line(f"Duels: {duels['won']} won, {duels['lost']} lost")
    return "\n".join(out)
