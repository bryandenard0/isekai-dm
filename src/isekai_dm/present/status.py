"""The Status screen: the character sheet as an isekai status window."""
from __future__ import annotations

from isekai_dm.gifts.model import drawback_text, heat_text, power_text
from isekai_dm.rules.abilities import ABILITIES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, save_bonus
from isekai_dm.rules.features import RESOURCES, max_uses, uses_left
from isekai_dm.rules.gift_uses import character_gift, gift_max_uses, gift_recharge, gift_uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

STAR = "★"


def _cell(ch: Character, ability: str) -> str:
    score = ch.ability_scores[ability]
    mark = f" {STAR}" if ability in ch.save_proficiencies else "  "
    return f"{ability.upper()} {score:>2} ({modifier(score):+d}){mark}"


def status_lines(srd: Srd, ch: Character) -> list[str]:
    lines = [
        "  ".join(_cell(ch, a) for a in ABILITIES[:3]).rstrip(),
        "  ".join(_cell(ch, a) for a in ABILITIES[3:]).rstrip(),
        (f"HP {ch.current_hp}/{ch.max_hp}   AC {armor_class(srd, ch)}   "
        f"Prof {proficiency_bonus(ch.level):+d}   Speed {ch.speed} ft"),
        "Saves: " + "  ".join(f"{a.upper()} {save_bonus(ch, a):+d} {STAR}"
                              for a in ABILITIES if a in ch.save_proficiencies),
    ]
    if ch.weapons:
        lines.append("Weapons: " + ", ".join(resolve_weapon(srd, w).display_name for w in ch.weapons))
    top = max_uses(srd, ch)
    if top:
        left = uses_left(srd, ch)
        lines.append("Resources: " + " · ".join(f"{RESOURCES[k].name} {left[k]}/{n}" for k, n in top.items()))
    return lines + gift_lines(ch)


def gift_lines(ch: Character) -> list[str]:
    """🌀 The character's Gift: a house rule, always labeled as one."""
    g = character_gift(ch)
    if g is None:
        return []
    top = gift_max_uses(ch)
    uses = f" · {gift_uses_left(ch)}/{top} uses per {gift_recharge(ch)}" if top is not None else " · always on"
    lessened = ch.gift_quest_done and g.rank in ("A", "S")
    lines = [f"🌀 Gift: {g.name} ({g.rank}) · house rule{uses}",
             f"   {power_text(g, ch.level)}",
             f"   Drawback: {drawback_text(g, lessened)}" + (" (lessened by your quest)" if lessened else "")]
    heat = heat_text(g)
    if heat:
        lines.append(f"   Story heat: {heat}")
    return lines


def _width(line: str) -> int:
    """Columns a line takes in a terminal: emoji such as 🌀 are two wide."""
    return len(line) + sum(1 for ch in line if ord(ch) >= 0x1F300)


def render_status(srd: Srd, ch: Character) -> str:
    lines = status_lines(srd, ch)
    class_name = srd.cls(ch.class_index)["name"]
    header = f"─ STATUS ─ {ch.name} · Lv {ch.level} {class_name} "
    longest = max(_width(line) for line in lines)
    inner = max(longest + 2, len(header) + 1)
    longest = inner - 2
    out = ["┌" + header.ljust(inner, "─") + "┐"]
    out += ["│ " + line + " " * (longest - _width(line)) + " │" for line in lines]
    out.append("└" + "─" * inner + "┘")
    return "\n".join(out)
