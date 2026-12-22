"""What /ability shows and switches, and the list the AI reads plans with. The registry is combat/abilities.py."""
from __future__ import annotations

from isekai_dm.bot import BotError
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.combat.abilities import abilities_for, ability_uses
from isekai_dm.combat.reactions import Reaction, reactions_of
from isekai_dm.rules.character import Character
from isekai_dm.srd import Srd


def abilities_text(srd: Srd, ch: Character, off: list[str]) -> str:
    """The private list: each ability with its cost, uses left and one line; then the reactions, on or off."""
    out = [f"ABILITIES ─ {ch.name}", ""]
    mine, reactions = abilities_for(srd, ch), reactions_of(srd, ch)
    for a in mine:
        left = ability_uses(srd, ch, a)
        out.append(f"{a.name} · {a.cost}" + ("" if left is None else f" · {left} left"))
        out.append(f"  {a.line}")
    if not mine:
        out.append("None to use in a fight yet.")
    if reactions:
        out += ["", "REACTIONS (they fire by themselves)"]
        for r in reactions:
            out += [f"{r.name} · {'off' if r.key in off else 'on'}", f"  {r.line}"]
    out += ["", "In a fight, say it in your plan or use /ability <name>."]
    if reactions:
        out.append("/ability <reaction> off or on switches a reaction.")
    return "\n".join(out)


def ability_lines(srd: Srd, ch: Character) -> list[str]:
    """One line per ability for the AI that reads plans."""
    return [f"{a.name} ({a.cost}): {a.line}" + (f" Options: {', '.join(a.options)}." if a.options else "")
            for a in abilities_for(srd, ch)]


def switch_reaction(store, server: str, ch: Character, r: Reaction, option: str | None, fight) -> str:
    """Turn a reaction on or off for good, and in the fight that is on. Without an option, say how it stands."""
    choice = (option or "").strip().lower()
    if choice not in ("", "on", "off"):
        raise BotError(f"{r.name} takes on or off.")

    def change(p: dict) -> None:
        p["reactions_off"] = [k for k in p["reactions_off"] if k != r.key] + ([r.key] if choice == "off" else [])
    off = (change_profile(store, server, ch.name, change) if choice
           else load_profile(store, server, ch.name))["reactions_off"]
    if choice and fight is not None and fight.enc.auto_reactions is not None:
        from isekai_dm.bot.fights import save_fight
        fight.enc.auto_reactions[ch.name] = list(off)
        save_fight(store, server, fight)
    if r.key in off:
        return f"{r.name} is off. /ability {r.name} on brings it back."
    return f"{r.name} is on: it fires by itself. /ability {r.name} off stops it."
