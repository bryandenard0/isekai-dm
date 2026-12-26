"""What the "What can I do?" button shows: one fighter's choices this round, for their eyes only."""
from __future__ import annotations

from isekai_dm.bot.fights import Fight, attack_names, castable, plan_text
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import Ability, abilities_for, ability_uses
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.holding import why_idle
from isekai_dm.combat.item_use import POTIONS, usable_items
from isekai_dm.rules.items import Item, item_name
from isekai_dm.rules.spellcasting import max_slots, slots_left
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

MAIN, BONUS, EXTRA = "action", "bonus action", "extra"          # the branches of a turn, in the words abilities use
ONE_ATTACK, WHOLE_TURN = "one attack", "the whole turn"         # two more costs that come out of the main action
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
    facts = [where, *(["Concentration"] if p.concentration else [])]
    return f"{p.name} ({', '.join(facts)})"


def ability_branch(a: Ability) -> str:
    """Where an ability belongs: the main action, the bonus action, or what costs neither."""
    return MAIN if a.cost in (MAIN, ONE_ATTACK, WHOLE_TURN) else BONUS if a.cost == BONUS else EXTRA


def item_cost(srd: Srd, item: Item) -> str:
    """A potion is a bonus action, a scroll takes what its spell takes, and the rest take the main action."""
    quick = item.key in POTIONS or item.spell and spell_profile(srd, item.spell).casting == "bonus_action"
    return BONUS if quick else MAIN


def _spell_lines(srd: Srd, ch) -> tuple[list[str], list[str]]:
    """What can be cast on a turn, by level: as a main action, and as a bonus action. Reactions fire by themselves, and
    long castings don't fit in a fight."""
    by_level: dict[str, dict[int, list[str]]] = {"action": {}, "bonus_action": {}}
    for name in castable(srd, ch):
        p = spell_profile(srd, name)
        if p.casting in by_level:
            by_level[p.casting].setdefault(p.level, []).append(_spell(p))
    main, bonus = by_level["action"], by_level["bonus_action"]
    top, left = max_slots(srd, ch), slots_left(srd, ch)
    lines = []
    for level in sorted({*main, *top}):
        if level == 0:
            head = "Cantrips (free)"
        elif level in top:
            head = f"Level {level} ({left.get(level, 0)} of {top[level]} slots left)"
        else:
            head = f"Level {level}"
        spare = "see your bonus action" if level in bonus else "use it to cast a lower spell"
        lines.append(f"• {head}: {', '.join(main.get(level, [])) or spare}")
    return lines, [f"• {f'Level {level} spells' if level else 'Cantrips'}: {', '.join(names)}"
                   for level, names in sorted(bonus.items())]


def _ability_lines(srd: Srd, ch, branch: str) -> list[str]:
    lines = []
    for a in abilities_for(srd, ch):
        if ability_branch(a) != branch:
            continue
        left = ability_uses(srd, ch, a)
        facts = [*([] if a.cost in (MAIN, BONUS) else [a.cost]), *([] if left is None else [f"{left} left"])]
        lines.append(f"• {a.name}{f' ({", ".join(facts)})' if facts else ''}: {a.line}")
    return lines


def _item_lines(srd: Srd, ch, cost: str) -> list[str]:
    names = dict.fromkeys(item_name(srd, i) for i in usable_items(srd, ch) if item_cost(srd, i) == cost)
    return [f"• Use an item: {', '.join(names)}"] if names else []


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
    if me.conditions:
        head.append(f"Conditions: {', '.join(sorted(c.title() for c in me.conditions))}")
    if why := why_idle(me):
        head.append(why)
    if plan := fight.plans.get(me.id):
        head.append(f"📝 Your plan so far: {plan_text(fight, plan)}")
    main, bonus = _spell_lines(srd, ch)
    if me.id in enc.wild_forms:
        main, bonus = ["• You can't cast spells in Wild Shape."], []
    elif "rage" in me.effects and (main or bonus):
        main, bonus = ["• You can't cast spells while raging."], []
    bonus = [*_ability_lines(srd, ch, BONUS), *bonus, *_item_lines(srd, ch, BONUS)]
    extras = _ability_lines(srd, ch, EXTRA)
    out = [*head, "", "**Enemies**",
           *([f"• {c.name} at {enc.position(c.id)}, {d} ft away" for d, c in foes] or ["None that you can see."]),
           "", "**Main action** (one a turn)", *_attack_lines(fight, srd, me, foes), *main,
           *_ability_lines(srd, ch, MAIN), *_item_lines(srd, ch, MAIN), f"• {ANYONE}"]
    if bonus:
        out += ["", "**Bonus action** (one a turn)", *bonus]
    if extras:
        out += ["", "**Extras** (use neither)", *extras]
    say = "Use /plan" if fight.secret else "Post it in the thread"
    near = foes[0][1].name if foes else "the enemy"
    return "\n".join([*out, "",
                      f"Press a button to build your turn, one step at a time. Or {say[0].lower()}{say[1:]} in your own words, like: *I move closer and attack {near}.*"])
