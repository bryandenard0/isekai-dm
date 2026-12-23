"""Reactions that fire by themselves in a Discord fight, where nobody can be asked mid-round. Each has a fixed rule for
when it helps, and at most one answers an attack: the target's Gift, then Deflect Attacks, then Cross Counter, then
Uncanny Dodge, then Cutting Words, then Revenging Strike. Counterspell answers a foe's spell instead. A few features that take no Reaction, but fire by themselves too, are listed here so
that they can be switched off the same way."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.casting import casting_numbers, spell_save_edges
from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.dread import DREAD_FEATURE, REVENGE
from isekai_dm.combat.sight import can_see
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import UniqueGift, power_text
from isekai_dm.gifts.tricks import trick
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import feature_indexes, uses_left
from isekai_dm.rules.spellcasting import always_prepared, expend_slot, slots_left
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import spell_profile

COUNTER_FEET = 60


@dataclass(frozen=True)
class Reaction:
    key: str
    name: str
    line: str
    feature: str | None = None


REACTIONS = (
    Reaction("deflect-attacks", "Deflect Attacks", "When a weapon hits you, turn some of the blow aside.",
             "monk-deflect-attacks"),
    Reaction("uncanny-dodge", "Uncanny Dodge", "When a foe you can see hits you, take half the damage.",
             "rogue-uncanny-dodge"),
    Reaction("cutting-words", "Cutting Words", "When an enemy would hit, mock it into missing (keeps 1 Inspiration).",
             "lore-cutting-words"),
    Reaction("uncanny-metabolism", "Uncanny Metabolism", "If a fight starts with no Focus left, get it all back.",
             "monk-uncanny-metabolism"),
    Reaction("cross-counter", "Cross Counter", "When a melee hit hurts you, 1 Moxie Point softens it. No damage: hit back.",
             "sweet-science-cross-counter"),
    Reaction("bloodied-but-unbowed", "Bloodied But Unbowed",
             "Hurt while Bloodied or out of Moxie, get it all back. Once per rest.", "pugilist-bloodied-but-unbowed"),
    Reaction("swagger-streak", "Swagger Streak", "When you just fail a check, 1 Moxie Point adds your fist die.",
             "pugilist-swagger-streak"),
    Reaction("revenging-strike", "Revenging Strike", "While your Dread Hand is raised, a melee hit on you earns a punch "
             "back.", DREAD_FEATURE),
    Reaction("bone-bender", "Bone Bender", "When a foe tries to escape your grip, 1 Moxie Point makes it harder.",
             "squared-circle-bone-bender"),
)


COUNTERSPELL = Reaction("counterspell", "Counterspell", "When a foe you can see within 60 feet casts a level 2 or "
                        "higher spell, try to stop it. Costs your lowest slot of level 3 or higher.")
ALLIES_GIFTS = Reaction("allies-gifts", "Allies' Gifts", "Allies' Gifts may move you, or make you attack.")


def reactions_of(srd: Srd, ch: Character) -> list[Reaction]:
    has = feature_indexes(srd, ch)
    out = [r for r in REACTIONS if r.feature in has]
    if "counterspell" in (*ch.prepared_spells, *always_prepared(srd, ch)):
        out.append(COUNTERSPELL)
    if ch.gift_id:
        g = gift(ch.gift_id)
        when = g.when
        if isinstance(g, UniqueGift):
            if g.where == "fight" and g.uses is not None and trick(g.trick).run is None and not trick(g.trick).next_attack:
                out.insert(0, Reaction("gift", g.name, f"Your Gift. {power_text(g, ch.level)}"))
        elif when in ("hurt", "attacked"):
            what = "an attack hits you" if when == "hurt" else "an attack would hit you"
            out.insert(0, Reaction("gift", g.name, f"Your Gift answers when {what}. It has a price."))
    return out


def find_reaction(srd: Srd, ch: Character, text: str) -> Reaction | None:
    from isekai_dm.combat.abilities import fold
    want = fold(text)
    return next((r for r in (*reactions_of(srd, ch), ALLIES_GIFTS) if want in (fold(r.key), fold(r.name))), None)


def _answers(enc, srd: Srd, attacker, target, opportunity: bool, ranged: bool):
    """(key, who reacts, keyword arguments for Encounter.attack) for each reaction that could answer, in order."""
    off = enc.auto_reactions
    if target.character is not None and target.id in off:
        mine = {r.key for r in reactions_of(srd, target.character)} - set(off[target.id])
        if "gift" in mine and not isinstance(gift(target.character.gift_id), UniqueGift):
            near = opportunity or enc.board is None or enc.board.distance_between(attacker.id, target.id) <= 5
            yield "gift", target, {"target_gift": True}, lambda: enc._gift_reaction_ready(target, attacker, near)
        if "deflect-attacks" in mine:
            kw = {"deflect": True}
            if uses_left(srd, target.character).get("focus", 0):
                kw["redirect_to"] = attacker.id
            yield "deflect-attacks", target, kw, lambda: enc._deflect_ready(srd, target, kw.get("redirect_to"), melee=True)
        if "cross-counter" in mine and not ranged:
            yield "cross-counter", target, {"cross_counter": True}, lambda: enc._cross_counter_ready(srd, target, melee=True)
        if "uncanny-dodge" in mine:
            yield "uncanny-dodge", target, {"uncanny_dodge": True}, lambda: enc._uncanny_ready(srd, target, attacker)
    for bard in enc.combatants.values():
        if (bard.side != target.side or bard.id not in off or "lore-cutting-words" not in bard.features
                or "cutting-words" in off[bard.id] or uses_left(srd, bard.character).get("bardic-inspiration", 0) < 2):
            continue
        if enc.board is not None and (enc.board.distance_between(bard.id, attacker.id) > 60
                                      or not can_see(enc, srd, bard.id, attacker.id)):
            continue
        yield ("cutting-words", bard, {"cutting_words": (bard.id, "attack")},
               lambda bard=bard: enc._cutting_words_ready(srd, bard.id, "attack"))
    if not ranged and target.id in enc.dread_hands and enc._by_itself(target, REVENGE):
        yield REVENGE, target, {"revenge": True}, lambda: enc._revenge_ready(target, attacker)


def reactions_for(enc, srd: Srd, attacker, target, *, opportunity: bool = False,
                  ranged: bool = False) -> tuple[dict, tuple | None]:
    """What answers this attack: the keyword arguments for Encounter.attack and (who, reaction key). Nothing is spent
    here; the engine spends it only when it fires. ({}, None) in fights where reactions are chosen by hand."""
    if getattr(enc, "auto_reactions", None) is None or attacker.side == target.side:
        return {}, None
    for key, who, kwargs, ready in _answers(enc, srd, attacker, target, opportunity, ranged):
        if not enc.may_react(who.id):
            continue
        try:
            ready()
        except ActionError:
            continue
        return kwargs, (who.id, key)
    return {}, None


def attack_with_reactions(enc, srd: Srd, target_id: str, weapon: str, *, attacker_id: str | None = None, **kwargs):
    """Encounter.attack, answered by whichever reaction helps. What fired is noted in enc.reacted."""
    attacker = enc.combatants[attacker_id or enc.current]
    ranged = kwargs.get("ranged")
    if ranged is None and enc.board is not None:
        ranged = enc._attack_shape(srd, attacker, weapon, None)[0]
    extra, who = reactions_for(enc, srd, attacker, enc.combatants[target_id],
                               opportunity=kwargs.get("_opportunity", False), ranged=bool(ranged))
    before = len(enc.reacted)
    result = enc.attack(srd, target_id, weapon, attacker_id=attacker_id, **kwargs, **extra)
    another = any(name == who[0] for name, _ in enc.reacted[before:]) if who else False       # it answered instead
    if who is not None and not another and not enc.turns[who[0]].reaction:
        enc.reacted.append(who)
    return result


def _counterspeller(enc, srd: Srd, foe) -> tuple | None:
    """(who, slot level) of the nearest character who can answer this foe's spell, or None."""
    ready = []
    for c in enc.combatants.values():
        if (c.character is None or c.side == foe.side or c.id not in enc.auto_reactions
                or "counterspell" in enc.auto_reactions[c.id] or COUNTERSPELL not in reactions_of(srd, c.character)
                or not enc.turns[c.id].reaction or not enc.may_react(c.id) or not c.conscious
                or c.id in enc.rage_added or c.id in enc.wild_forms):
            continue
        slot = min((n for n, left in slots_left(srd, c.character).items() if n >= 3 and left), default=None)
        feet = enc.board.distance_between(c.id, foe.id) if enc.board is not None else 0
        if slot is None or feet > COUNTER_FEET or not can_see(enc, srd, c.id, foe.id):
            continue
        ready.append((feet, c.name, c, slot))
    return min(ready, key=lambda x: x[:2])[2:] if ready else None


def counterspell(enc, srd: Srd, foe, spell_level: int) -> tuple[list[str], bool]:
    """Someone answers a foe's spell with Counterspell, if they can: (lines, whether the spell is stopped). The Reaction
    and the slot are spent either way."""
    if enc.auto_reactions is None or spell_level < 2:
        return [], False
    found = _counterspeller(enc, srd, foe)
    if found is None:
        return [], False
    c, slot = found
    try:
        enc.use("reaction", c.id)
    except ActionError:                       # Incapacitated, or hushed
        return [], False
    c.character = expend_slot(srd, c.character, slot)
    enc.reacted.append((c.id, COUNTERSPELL.key))
    dc = casting_numbers(srd, c, "counterspell").dc + (c.id in enc.innate)
    helps, _ = spell_save_edges(srd, foe, spell_profile(srd, "counterspell"))
    save = combatant_save(foe, "con", dc, enc.rng, rescue_die=enc._held_die(foe.id), advantage_from=helps)
    lines = [enc._rescue_note(foe, save.rescue)] if save.rescue else []
    shown = f"↩️ {c.name} answers with Counterspell (level {slot} slot): {foe.name}'s Constitution save {save.shown} vs DC {dc}."
    return [*lines, f"{shown} {'The spell holds.' if save.success else 'The spell comes to nothing.'}"], not save.success


def start_reactions(enc, srd: Srd, off: dict[str, list[str]]) -> list[str]:
    """Turn automatic reactions on for a fight (`off`: what each character switched off), and use the ones that answer
    rolling Initiative."""
    enc.auto_reactions = {cid: list(keys) for cid, keys in off.items()}
    notes = []
    for cid, keys in enc.auto_reactions.items():
        c = enc.combatants[cid]
        if "monk-uncanny-metabolism" not in c.features or "uncanny-metabolism" in keys:
            continue
        left = uses_left(srd, c.character)
        if left.get("focus", 0) == 0 and left.get("uncanny-metabolism", 0):
            notes.append(enc.uncanny_metabolism(srd, cid))
            enc.reacted.append((cid, "uncanny-metabolism"))
    return notes
