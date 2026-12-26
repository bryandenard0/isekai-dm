"""What the "What can I do?" button shows: one fighter's choices this round, for their eyes only."""
from __future__ import annotations

from isekai_dm.bot.fights import Fight, attack_names, castable, plan_text
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import abilities_for, ability_uses
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.holding import why_idle
from isekai_dm.combat.item_use import usable_items
from isekai_dm.rules.items import item_name
from isekai_dm.rules.spellcasting import max_slots, slots_left
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

ANYONE = ("Dash (move twice as far) · Disengage (leave safely) · Dodge (harder to hit) · Hide · Help a friend · "
          "Grapple · Shove · Search")


def visible_foes(fight: Fight, me: Combatant) -> list[tuple[int, Combatant]]:
    """The enemies this fighter knows the place of, nearest first, with their distance."""
    enc = fight.enc
    foes = [(enc.board.distance_between(me.id, c.id), c) for c in enc.combatants.values()
            if c.side != me.side and not c.down and not c.left and c.id in enc.board.positions
            and not enc._hidden_from(me, c)]
    return sorted(foes, key=lambda f: (f[0], f[1].name))


def attack_reach(fight: Fight, srd: Srd, me: Combatant, weapon: str) -> tuple[str, int, int]:
    """(in words, how far it hits, how far it hits with Disadvantage) for a weapon swung, shot or thrown."""
    ranged, reach, (normal, long) = fight.enc._attack_shape(srd, me, weapon, None)
    if ranged:
        return f"shoots {normal} ft", normal, max(normal, long)
    try:
        thrown, _reach, (normal, long) = fight.enc._attack_shape(srd, me, weapon, True)
        if thrown and fight.enc._thrown(srd, me, weapon):
            return f"reaches {reach} ft, or throw it {normal} ft", max(reach, normal), long
    except ActionError:                              # it can't be thrown
        pass
    return f"reaches {reach} ft", reach, reach


def _attack_lines(fight: Fight, srd: Srd, me: Combatant, foes: list[tuple[int, Combatant]]) -> list[str]:
    lines = []
    for weapon in dict.fromkeys(attack_names(fight, me, [])):
        how, far, long = attack_reach(fight, srd, me, weapon)
        if long > far:
            how += (f", or {long} ft with Disadvantage" if how.startswith("shoots") else f" ({long} ft with Disadvantage)")
        near = [c.name for d, c in foes if d <= far]
        lines.append(f"• {weapon}: {how}. " + (f"In range: {', '.join(near)}" if near else "Nobody in range: move closer"))
    return lines


def _spell(p: SpellProfile) -> str:
    where = {None: "any distance", 0: "yourself", 5: "touch"}.get(p.range_ft, f"{p.range_ft} ft")
    if p.range_ft == 0 and p.area:
        where = f"{p.area[1]}-ft {p.area[0]} from you"
    facts = [where, *(["Bonus Action"] if p.casting == "bonus_action" else []), *(["Concentration"] if p.concentration else [])]
    return f"{p.name} ({', '.join(facts)})"


def _spell_lines(srd: Srd, ch) -> list[str]:
    """What can be cast on a turn, by level. Reactions fire by themselves, and long castings don't fit in a fight."""
    by_level: dict[int, list[str]] = {}
    for name in castable(srd, ch):
        p = spell_profile(srd, name)
        if p.casting in ("action", "bonus_action"):
            by_level.setdefault(p.level, []).append(_spell(p))
    top, left = max_slots(srd, ch), slots_left(srd, ch)
    lines = []
    for level in sorted({*by_level, *top}):
        if level == 0:
            head = "Cantrips (free)"
        elif level in top:
            head = f"Level {level} ({left.get(level, 0)} of {top[level]} slots left)"
        else:
            head = f"Level {level}"
        lines.append(f"• {head}: {', '.join(by_level.get(level, [])) or 'use it to cast a lower spell'}")
    return lines


def _ability_lines(srd: Srd, ch) -> list[str]:
    lines = []
    for a in abilities_for(srd, ch):
        left = ability_uses(srd, ch, a)
        lines.append(f"• {a.name} ({a.cost}{'' if left is None else f', {left} left'}): {a.line}")
    return lines


def fight_options(srd: Srd, fight: Fight, player: str) -> str:
    """Where they stand, who is near, and everything they could do, with what is left of it."""
    enc = fight.enc
    me = enc.combatants[fight.fighters[player]]
    ch = me.character
    extra = f" (+{me.temp_hp} temporary)" if me.temp_hp else ""
    head = [f"**{me.name}** · HP {me.hp}/{me.max_hp}{extra} · AC {me.ac}"]
    if not me.in_fight:
        return "\n".join([*head, "You're down, so there's nothing to plan. A friend can heal you."])
    foes = visible_foes(fight, me)
    head[0] += f" · at {enc.position(me.id)} · move up to {enc._speed_now(me)} ft"
    head.append(f"⏳ The round ends <t:{int(fight.deadline)}:R>.")
    if me.conditions:
        head.append(f"Conditions: {', '.join(sorted(c.title() for c in me.conditions))}")
    if why := why_idle(me):
        head.append(why)
    if plan := fight.plans.get(me.id):
        head.append(f"📝 Your plan so far: {plan_text(fight, plan)}")
    out = [*head, "", "**Enemies**",
           *([f"• {c.name} at {enc.position(c.id)}, {d} ft away" for d, c in foes] or ["None that you can see."]),
           "", "**Attack**", *_attack_lines(fight, srd, me, foes)]
    if me.id in enc.wild_forms:
        out += ["", "You can't cast spells in Wild Shape."]
    elif spells := _spell_lines(srd, ch):
        out += ["", "You can't cast spells while raging."] if "rage" in me.effects else ["", "**Spells**", *spells]
    if abilities := _ability_lines(srd, ch):
        out += ["", "**Abilities**", *abilities]
    if items := list(dict.fromkeys(item_name(srd, i) for i in usable_items(srd, ch))):
        out += ["", "**Items you can use**", f"• {', '.join(items)}"]
    say = "Use /plan" if fight.secret else "Post it in the thread"
    near = foes[0][1].name if foes else "the enemy"
    return "\n".join([*out, "", "**Anyone can**", f"• {ANYONE}", "",
                      f"Press a button to build your turn, one step at a time. Or {say[0].lower()}{say[1:]} in your own words, like: *I move closer and attack {near}.*"])
