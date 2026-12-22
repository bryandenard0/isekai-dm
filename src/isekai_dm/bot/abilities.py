"""What /ability shows and switches, and the list the AI reads plans with. The registry is combat/abilities.py."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.gifts import story_gift
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for, ability_uses, find_ability
from isekai_dm.combat.hound import has_hound
from isekai_dm.combat.reactions import Reaction, reactions_of
from isekai_dm.gifts.library import gift
from isekai_dm.present.status import WIDTH, wrap_line
from isekai_dm.rules.character import Character
from isekai_dm.rules.gift_uses import gift_uses_left
from isekai_dm.srd import Srd


def _entry(name: str, facts: str, line: str) -> list[str]:
    """One ability on the card. Facts that don't fit beside the name go under it, never split."""
    head = f"{name} · {facts}"
    return [*([head] if len(head) <= WIDTH else [name, f"  {facts}"]), f"  {line}", ""]


def abilities_text(srd: Srd, ch: Character, off: list[str]) -> str:
    """The private list, sized for a phone like the status card: each ability with its cost, uses left and one line;
    then the reactions, on or off."""
    out = [f"ABILITIES ─ {ch.name}", ""]
    mine, reactions = abilities_for(srd, ch), reactions_of(srd, ch)
    for a in mine:
        left = ability_uses(srd, ch, a)
        out += _entry(a.name, a.cost + ("" if left is None else f" · {left} left"), a.line)
    if not mine:
        out += ["None to use in a fight yet.", ""]
    g = story_gift(ch)
    if g is not None:
        left = gift_uses_left(ch)
        out += ["YOUR GIFT (outside fights)", "", *_entry(
            g.name, "always on" if left is None else f"{left} left", "Say how you use it, in your own words.")]
    if reactions:
        out += ["REACTIONS (they fire by themselves)", ""]
        for r in reactions:
            out += _entry(r.name, "off" if r.key in off else "on", r.line)
    out += ["In a fight, say it in your plan, or:", "/ability name:<name>"]
    if reactions:
        out += ["", "To switch a reaction off (or on):", "/ability name:<name> option:off"]
    return "\n".join(part for line in out for part in wrap_line(line))


def ability_lines(srd: Srd, ch: Character) -> list[str]:
    """One line per ability for the AI that reads plans."""
    mine = abilities_for(srd, ch)
    lines = [f"{a.name} ({a.cost}): {a.line}" + (f" Options: {', '.join(a.options)}." if a.options else "")
             for a in mine]
    if has_hound(ch):
        lines.append(f"(Their hound is called {ch.hound['name']}. When they attack with it or send it, use Hound's Bite or "
                     "Hound.)")
    if ch.gift_id and not any(a.key == "gift" for a in mine):
        lines.append(f"(Their Gift, {gift(ch.gift_id).name}, can't be planned: leave it out of the steps.)")
    return lines


def gift_answer(srd: Srd, ch: Character, text: str) -> str | None:
    """What to say when a message that became no steps was about a Gift that can't be planned."""
    if not ch.gift_id:
        return None
    name = gift(ch.gift_id).name
    if "gift" not in text.lower().split() and name.lower() not in text.lower():
        return None
    try:
        find_ability(srd, ch, name)
    except ActionError as e:
        return str(e)
    return None


def switch_reaction(store, server: str, ch: Character, r: Reaction, option: str | None) -> str:
    """Turn a reaction on or off for good; a fight reads the switches at the start of each round. Without an option,
    say how it stands."""
    choice = (option or "").strip().lower()
    if choice not in ("", "on", "off"):
        raise BotError(f"{r.name} takes on or off.")

    def change(p: dict) -> None:
        p["reactions_off"] = [k for k in p["reactions_off"] if k != r.key] + ([r.key] if choice == "off" else [])
    off = (change_profile(store, server, ch.name, change) if choice
           else load_profile(store, server, ch.name))["reactions_off"]
    if r.key in off:
        return f"{r.name} is off. /ability name:{r.name} option:on brings it back."
    return f"{r.name} is on: it fires by itself. /ability name:{r.name} option:off stops it."
