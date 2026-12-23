"""One registry of what a character can add to a fight beyond moving, attacking and casting: class actions,
Metamagic, invocations and activated Gifts. Each entry names an engine method; the rules stay in the engine. A step is
{"kind": "ability", "name": key, "target"?, "option"?, "amount"?}."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack
from isekai_dm.combat.class_features import mastery_of_index
from isekai_dm.combat.dread import DREAD_FEATURE
from isekai_dm.combat.hound import BITES, has_hound
from isekai_dm.combat.monk import OPEN_HAND_TECHNIQUES
from isekai_dm.combat.pugilist import BLESSINGS
from isekai_dm.combat.rogue import CUNNING_STRIKES, NO_POISON
from isekai_dm.combat.tactics import attack_text
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import UniqueGift, power_text
from isekai_dm.gifts.parts import TRIGGERS
from isekai_dm.gifts.tricks import trick
from isekai_dm.gifts.use import not_in_a_fight
from isekai_dm.rules.character import Character
from isekai_dm.rules.feats import has_feat
from isekai_dm.rules.features import feature_indexes, uses_left
from isekai_dm.rules.gift_uses import gift_uses_left
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.sorcery import METAMAGIC, TRANSMUTE_TYPES
from isekai_dm.rules.spellcasting import always_prepared, slots_left
from isekai_dm.srd import Srd

NOW, ON_HIT, NEXT_ATTACK, NEXT_SPELL = "now", "on_hit", "next_attack", "next_spell"
WHO = "Who? Add a target."


@dataclass(frozen=True)
class Ability:
    key: str
    name: str
    cost: str                                # what it takes, in the player's words
    line: str                                # one plain line, under 100 characters
    run: Callable | None = None              # (enc, srd, me, step) -> engine result; None: it changes the next step
    feature: str | None = None               # the class feature it belongs to (and the lesson it teaches)
    timing: str = NOW
    target: str | None = None                # None, "needed", or "strike" (falls back to the plan's attack)
    options: tuple[str, ...] = ()
    option_needed: bool = False
    amount: bool = False                     # takes a number
    square: bool = False                     # its option is a board square; a target means the square past them
    square_needed: bool = True               # False: it works without one too
    uses: str | None = None                  # the resource it draws on
    free_with: tuple[str | None, ...] = ()   # the options (None: no option) that work with nothing left to spend


def fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def same_name(text: str, name: str) -> bool:
    """Whether the text is this name, in any alphabet, whatever its capitals and punctuation."""
    text = str(text)
    return text.strip().casefold() == name.casefold() or (fold(text) != "" and fold(text) == fold(name))


# --- what the entries run -----------------------------------------------------------------------------
def _near(enc, me, c, feet: int) -> bool:
    return enc.board is None or (c.id in enc.board.positions and enc.board.distance_between(me.id, c.id) <= feet)


def _rage(enc, srd, me, s):
    return enc.extend_rage(srd) if me.id in enc.rage_added else enc.rage(srd)


def _divine_spark(enc, srd, me, s):
    mode = s.get("option") or ("heal" if enc.combatants[s["target"]].side == me.side else "harm")
    return enc.divine_spark(srd, s["target"], "radiant" if mode == "harm" else mode)


def _turn_undead(enc, srd, me, s):
    if s.get("target"):
        return enc.turn_undead(srd, [s["target"]])
    undead = [c.id for c in enc.combatants.values()
              if c.side != me.side and not c.dead and c.hp > 0 and c.id not in enc.turned
              and c.monster_index and srd.monster(c.monster_index).get("type") == "undead"
              and _near(enc, me, c, 30) and not enc._hidden_from(me, c)]
    if not undead:
        raise ActionError("There are no Undead within 30 feet.")
    return enc.turn_undead(srd, undead)


def _preserve_life(enc, srd, me, s):
    pool = s.get("amount") or 5 * me.character.level
    if s.get("target"):
        hurt = [enc.combatants[s["target"]]]
    else:
        hurt = sorted((c for c in enc.combatants.values() if c.side == me.side and not c.dead
                       and _near(enc, me, c, 30)), key=lambda c: (c.hp, c.name))
    shares = {}
    for c in hurt:
        give = min(pool, c.max_hp // 2 - c.hp)
        if give > 0:
            shares[c.id] = give
            pool -= give
    if not shares:
        raise ActionError("Preserve Life heals the Bloodied, up to half their HP, and no one here needs it.")
    return enc.preserve_life(srd, shares)


def _lands_aid(enc, srd, me, s):
    foe = s["target"]
    if enc.board is None:
        return enc.lands_aid(srd, [foe], None)
    at = str(enc.board.positions[foe])
    first = enc.combatants[foe]
    enc._lands_aid_area(me, [first], at)

    def caught(c) -> bool:
        try:
            enc._lands_aid_area(me, [c], at)
        except ActionError:
            return False
        return True
    here = [c for c in enc.combatants.values() if not c.dead and c.id in enc.board.positions and caught(c)]
    foes = [foe, *(c.id for c in here if c.side != me.side and c.id != foe and not enc._hidden_from(me, c))]
    hurt = [c for c in here if c.side == me.side and c.hp < c.max_hp]
    healed = min(hurt, key=lambda c: (c.hp - c.max_hp, c.name)).id if hurt else None
    return enc.lands_aid(srd, foes, healed, at=at)


def _flurry(enc, srd, me, s):
    return enc.flurry_of_blows(srd, [s["target"]], s.get("option"))


def _lay_on_hands(enc, srd, me, s):
    t = enc.combatants[s["target"]]
    pool = uses_left(srd, me.character).get(s["name"], 0)
    missing = t.max_hp - t.hp
    cure = s.get("option") == "cure" or (not missing and not s.get("amount") and "poisoned" in t.conditions)
    amount = s.get("amount") or (0 if cure else max(1, min(pool, missing)))
    return enc.lay_on_hands(srd, t.id, amount, cure_poison=cure)


def _smite(enc, srd, me, s):
    if s.get("amount"):
        return enc.smite(srd, slot_level=s["amount"])
    if uses_left(srd, me.character).get("paladins-smite", 0):
        return enc.smite(srd, free=True)
    return enc.smite(srd, slot_level=next((n for n, left in slots_left(srd, me.character).items() if left), 1))


def hide_lines(enc, me, result) -> list[str]:
    verdict = (f"🫥 {me.name} hides (Stealth {result.total})." if result.success
               else f"{me.name} tries to hide (Stealth {result.total}) but makes too much noise.")
    return [*result.notes, verdict]


def _cunning(enc, srd, me, s):
    if s["option"] == "hide":
        return hide_lines(enc, me, enc.hide(srd, bonus=True))
    if s["option"] == "dash":
        enc.dash(bonus=True)
        return f"💨 {me.name} dashes as a Bonus Action."
    enc.disengage(bonus=True)
    return f"🦶 {me.name} disengages as a Bonus Action."


def _passing_cut(enc, srd, me, s):
    return enc.passing_cut(srd, s.get("option") or enc.past(s["target"]))


def _convert(enc, srd, me, s):
    level = s.get("amount") or next((n for n, left in slots_left(srd, me.character).items() if left), 1)
    return enc.convert_slot(srd, level)


def _index(srd, weapon: str) -> str:
    return resolve_weapon(srd, weapon).rules_index


def _light(srd, ch) -> list[str]:
    return [w for w in ch.weapons if any(p["index"] == "light" for p in srd.equipment(_index(srd, w)).get("properties", []))]


def _offhand(enc, srd, me, s):
    used = {w for _, w, _ in enc._turn_attacks.get(me.id, [])}
    light = _light(srd, me.character)
    weapon = s.get("option") or next((w for w in light if _index(srd, w) not in used), light[0])
    return enc.offhand_attack(srd, s["target"], weapon, ranged=not _near(enc, me, enc.combatants[s["target"]], 5))


def _last_weapon(enc, srd, me, *, hit: bool = False) -> str | None:
    """The carried name of the weapon used in this turn's latest attack (or latest hit)."""
    found = [w for _, w, landed in enc._turn_attacks.get(me.id, []) if landed or not hit]
    return next((w for w in me.character.weapons if found and _index(srd, w) == found[-1]), None)


def _cleave(enc, srd, me, s):
    return enc.cleave(srd, s["target"], _last_weapon(enc, srd, me, hit=True))


def _horde_breaker(enc, srd, me, s):
    weapon = _last_weapon(enc, srd, me)
    if weapon is None:
        raise ActionError("Horde Breaker needs an attack with a weapon this turn first.")
    return enc.horde_breaker(srd, s["target"], weapon)


def _hound(enc, srd, me, s):
    what = s.get("option") or "bite"
    if what in ("grapple", "push"):
        return enc.order_hound(srd, "bite", s.get("target"), what)
    return enc.order_hound(srd, what, s.get("target"))


# --- the registry ---------------------------------------------------------------------------------------
B, A, F = "bonus action", "action", "no action"
GRABS = ("grapple", "push", "prone")
_CLASS = (
    Ability("rage", "Rage", B, "Hit harder with Strength and take half damage from weapons. Again: keep it going.", _rage,
            "barbarian-rage", uses="rage"),
    Ability("reckless-attack", "Reckless Attack", "with an attack",
            "Advantage on Strength attacks this turn, but attacks against you have it too.", None,
            "barbarian-reckless-attack", NEXT_ATTACK),
    Ability("bardic-inspiration", "Bardic Inspiration", B, "Give an ally a die to add to a roll that failed.",
            lambda enc, srd, me, s: enc.inspire(srd, s["target"]), "bard-bardic-inspiration", target="needed",
            uses="bardic-inspiration"),
    Ability("regain-inspiration", "Regain Inspiration", F, "Turn a spell slot into one use of Bardic Inspiration.",
            lambda enc, srd, me, s: enc.regain_inspiration(srd, s.get("amount")), "bard-font-of-inspiration", amount=True),
    Ability("divine-spark", "Divine Spark", A, "Heal someone, or harm them with holy light, within 30 feet.",
            _divine_spark, "cleric-channel-divinity", target="needed", options=("heal", "harm", "radiant", "necrotic"),
            uses="channel-divinity"),
    Ability("turn-undead", "Turn Undead", A, "Drive back every Undead within 30 feet.", _turn_undead,
            "cleric-channel-divinity", uses="channel-divinity"),
    Ability("preserve-life", "Preserve Life", A, "Share out healing among badly hurt allies within 30 feet.",
            _preserve_life, "life-preserve-life", amount=True, uses="channel-divinity"),
    Ability("wild-shape", "Wild Shape", B, "Become a beast you know, with its body and its attacks.",
            lambda enc, srd, me, s: enc.wild_shape(srd, s["option"]), "druid-wild-shape", option_needed=True,
            uses="wild-shape"),
    Ability("leave-wild-shape", "Leave Wild Shape", B, "Return to your own shape.",
            lambda enc, srd, me, s: enc.leave_wild_shape(), "druid-wild-shape"),
    Ability("wild-resurgence", "Wild Resurgence", F, "Trade a spell slot for Wild Shape, or Wild Shape for a level 1 slot.",
            lambda enc, srd, me, s: enc.wild_resurgence(srd, s["option"], s.get("amount")), "druid-wild-resurgence",
            options=("wild-shape", "spell-slot"), option_needed=True, amount=True),
    Ability("lands-aid", "Land's Aid", A, "Thorns hurt a foe and those near it, and flowers heal one ally there.",
            _lands_aid, "land-lands-aid", target="needed", uses="wild-shape"),
    Ability("second-wind", "Second Wind", B, "Catch your breath and regain some HP.",
            lambda enc, srd, me, s: enc.second_wind(srd), "fighter-second-wind", uses="second-wind"),
    Ability("action-surge", "Action Surge", F, "Take one more action this turn, after your first.",
            lambda enc, srd, me, s: enc.action_surge(srd), "fighter-action-surge", uses="action-surge"),
    Ability("unarmed-strike", "Unarmed Strike", B, "One extra punch or kick.",
            lambda enc, srd, me, s: enc.bonus_unarmed_strike(srd, s["target"]), "monk-martial-arts", target="strike"),
    Ability("flurry-of-blows", "Flurry of Blows", B, "Two extra Unarmed Strikes for 1 Focus Point.", _flurry,
            "monk-monks-focus", target="strike", uses="focus"),
    Ability("patient-defense", "Patient Defense", B, "Disengage. With the option focus (1 point), Dodge as well.",
            lambda enc, srd, me, s: enc.patient_defense(srd, focus=s.get("option") == "focus"), "monk-monks-focus",
            options=("focus",), uses="focus", free_with=(None,)),
    Ability("step-of-the-wind", "Step of the Wind", B, "Dash. With the option focus (1 point), Disengage as well.",
            lambda enc, srd, me, s: enc.step_of_the_wind(srd, focus=s.get("option") == "focus"), "monk-monks-focus",
            options=("focus",), uses="focus", free_with=(None,)),
    Ability("stunning-strike", "Stunning Strike", "after a hit", "Once a turn, for 1 Focus Point: your foe may be Stunned.",
            lambda enc, srd, me, s: enc.stunning_strike(srd), "monk-stunning-strike", ON_HIT, uses="focus"),
    Ability("lay-on-hands", "Lay on Hands", B, "Heal someone you can touch from your pool, or cure poison.",
            _lay_on_hands, "paladin-lay-on-hands", target="needed", options=("cure",), amount=True, uses="lay-on-hands"),
    Ability("divine-smite", "Divine Smite", B, "After a melee hit, add a burst of Radiant damage.", _smite,
            "paladin-paladins-smite", ON_HIT, amount=True),
    Ability("divine-sense", "Divine Sense", B, "Sense any Celestials, Fiends and Undead nearby.",
            lambda enc, srd, me, s: enc.divine_sense(srd), "paladin-channel-divinity", uses="channel-divinity"),
    Ability("sacred-weapon", "Sacred Weapon", "with an attack", "Your weapon shines: add your Charisma to its attacks.",
            None, "devotion-sacred-weapon", NEXT_ATTACK, uses="channel-divinity"),
    Ability("move-hunters-mark", "Move Hunter's Mark", B, "When your marked foe falls, mark another.",
            lambda enc, srd, me, s: enc.move_mark(srd, s["target"]), "ranger-favored-enemy", target="needed"),
    Ability("horde-breaker", "Horde Breaker", F, "After an attack, make one against a different foe.", _horde_breaker,
            "hunter-hunters-prey", target="needed"),
    Ability("cunning-action", "Cunning Action", B, "Dash, Disengage or Hide without using your action.", _cunning,
            "rogue-cunning-action", options=("dash", "disengage", "hide"), option_needed=True),
    Ability("cunning-strike", "Cunning Strike", "with an attack",
            "Give up a Sneak Attack die to trip your foe, or to slip away after.", None, "rogue-cunning-strike",
            NEXT_ATTACK, options=CUNNING_STRIKES, option_needed=True),
    Ability("steady-aim", "Steady Aim", B, "Don't move this turn, and your next attack has Advantage.",
            lambda enc, srd, me, s: enc.steady_aim(), "rogue-steady-aim"),
    Ability("bonus-punch", "Bonus Punch", B, "One extra punch, after fists, a simple melee weapon or anything you grabbed.",
            lambda enc, srd, me, s: enc.bonus_punch(srd, s["target"], s.get("option")), "pugilist-fisticuffs",
            target="strike"),
    Ability("brace-up", "Brace Up", B, "1 Moxie Point: toughen up and gain temporary HP.",
            lambda enc, srd, me, s: enc.brace_up(srd), "pugilist-moxie", uses="moxie"),
    Ability("one-two-punch", "One-Two Punch", B, "1 Moxie Point: two extra punches.",
            lambda enc, srd, me, s: enc.one_two_punch(srd, [s["target"]], s.get("option")), "pugilist-moxie",
            target="strike", uses="moxie"),
    Ability("stick-and-move", "Stick and Move", B, "1 Moxie Point: one extra punch, and Dash or Disengage.",
            lambda enc, srd, me, s: enc.stick_and_move(srd, s["target"], s["option"]), "pugilist-moxie", target="strike",
            options=("dash", "disengage"), option_needed=True, uses="moxie"),
    Ability("heavy-hitter", "Heavy Hitter", "with an attack", "If your punch lands, also grab your foe, push it or knock "
            "it prone.", None, "pugilist-heavy-hitter", NEXT_ATTACK, options=GRABS, option_needed=True),
    Ability("dig-deep", "Dig Deep", B, "Take half damage from weapons. Option exhaustion: again, for a level of it.",
            lambda enc, srd, me, s: enc.dig_deep(srd, tired=s.get("option") == "exhaustion"), "pugilist-dig-deep",
            options=("exhaustion",), uses="dig-deep", free_with=("exhaustion",)),
    Ability("haymaker", "Haymaker", "with an attack", "Bet 1 Moxie Point: a hit does full damage and gives it back.",
            None, "pugilist-haymaker", NEXT_ATTACK, uses="moxie"),
    Ability("dread-hand", "Dread Hand", "with an attack",
            "Your arm turns monstrous for 3 rounds: better punches, and one back when they hit you.",
            None, DREAD_FEATURE, NEXT_ATTACK, uses="dread-hand"),
    Ability("hound", "Hound", B, "Your hound bites, or its bite grapples or pushes; or it dashes, disengages or helps.",
            _hound, "dog-and-hound-brawlers-best-friend", target="strike",
            options=("bite", "grapple", "push", "dash", "disengage", "help")),
    Ability("hounds-bite", "Hound's Bite", "one attack", "Your hound bites in place of one of your attacks.",
            lambda enc, srd, me, s: enc.hounds_bite(srd, s["target"], s.get("option") or "prone"),
            "dog-and-hound-brawlers-best-friend", target="strike", options=("prone", "grapple", "push")),
    Ability("street-blessing", "Street Blessing", B, "For a minute: burning fists, or grace (better saves).",
            lambda enc, srd, me, s: enc.street_blessing(srd, s["option"]), "street-saint-street-blessing",
            options=BLESSINGS, option_needed=True, uses="street-blessing"),
    Ability("healing-hands", "Healing Hands", B, "Heal someone you can touch from your pool, or cure poison.",
            _lay_on_hands, "street-saint-healing-hands", target="needed", options=("cure",), amount=True,
            uses="healing-hands"),
    Ability("fighting-words", "Fighting Words", B, "Insult a foe within 60 feet: it may be hurt, and fixated on you.",
            lambda enc, srd, me, s: enc.fighting_words(srd, s["target"]), "piss-and-vinegar-fighting-words",
            target="needed"),
    Ability("sheathe", "Sheathe", B, "Put the blade back in its scabbard, so your next attack is a draw again.",
            lambda enc, srd, me, s: enc.sheathe(srd), "iaijutsu-draw"),
    Ability("concentrated-blow", "Concentrated Blow", "the whole turn",
            "Sheathe and focus. Your next draw has Advantage and double damage.",
            lambda enc, srd, me, s: enc.concentrated_blow(srd), "school-of-patience-concentrated-blow"),
    Ability("passing-cut", "Passing Cut", F, "After a draw, dash 10 feet in a line and cut each other foe you pass.",
            _passing_cut, "school-of-persistence-passing-cut", square=True),
    Ability("quiet-steps", "Quiet Steps", B, "Hide without using your action.",
            lambda enc, srd, me, s: hide_lines(enc, me, enc.hide(srd, bonus=True)), "school-of-silence-quiet-steps"),
    Ability("innate-sorcery", "Innate Sorcery", B, "For 1 minute your spells are harder to resist and hit better.",
            lambda enc, srd, me, s: enc.innate_sorcery(srd), "sorcerer-innate-sorcery", uses="innate-sorcery"),
    Ability("create-spell-slot", "Create Spell Slot", B, "Turn Sorcery Points into a spell slot (level 1: 2 points).",
            lambda enc, srd, me, s: enc.create_slot(srd, s.get("amount") or 1), "sorcerer-font-of-magic", amount=True,
            uses="sorcery-points"),
    Ability("convert-spell-slot", "Convert Spell Slot", F, "Turn a spell slot into Sorcery Points.", _convert,
            "sorcerer-font-of-magic", amount=True),
)
_META_LINES = {
    "careful": "Protect one ally from your area spell (name them as the target).",
    "distant": "The spell reaches twice as far.",
    "empowered": "Reroll the spell's lowest damage dice.",
    "extended": "The spell lasts longer and is easier to concentrate on.",
    "heightened": "One target has Disadvantage on its save against the spell.",
    "quickened": "Cast the spell as a Bonus Action.",
    "seeking": "Reroll the spell's attack if it misses.",
    "subtle": "Cast without words or gestures.",
    "transmuted": "Change the spell's damage to another element (the option).",
    "twinned": "The spell can reach one more creature.",
}
_INVOKED = {"armor-of-shadows": ("Armor of Shadows", "Wrap yourself in shadow: AC 13 + Dexterity without armor."),
            "fiendish-vigor": ("Fiendish Vigor", "Gain 12 Temporary HP.")}


ABILITY_NAMES = {a.key: a.name for a in _CLASS} | {k: m.name for k, m in METAMAGIC.items()} | {
    k: name for k, (name, _) in _INVOKED.items()} | {"gift": "Gift", "off-hand-attack": "Off-hand Attack", "cleave": "Cleave",
    "punch-and-grab": "Punch and Grab", "move-hex": "Move Hex"}

ABILITY_OPTIONS = {*GRABS, "grapple-prone", *BITES} | {o for a in _CLASS for o in a.options}


def _trick_ability(g: UniqueGift, level: int) -> Ability | None:
    """A unique Gift that is used, not one that answers by itself or works only in the story."""
    t = trick(g.trick) if g.where == "fight" else None
    if t is None or t.run is None:
        return None
    cost, timing = {"hit": ("after a hit", ON_HIT), "bonus": (B, NOW)}.get(g.when, (F, NOW))
    if t.next_attack:
        cost, timing = "with an attack", NEXT_ATTACK
    return Ability("gift", g.name, cost, power_text(g, level).removeprefix("Bonus Action: ").removeprefix("Bonus Action, "),
                   lambda enc, srd, me, s: enc.use_gift(srd, s.get("target"), option=s.get("option"),
                                                        amount=s.get("amount")),
                   None, timing, target="needed" if t.target else None, options=t.options, option_needed=t.option_needed,
                   amount=t.amount, square=t.square is not None, square_needed=t.square == "needed", uses="gift")


def _gift_ability(ch: Character) -> Ability | None:
    if not ch.gift_id:
        return None
    g = gift(ch.gift_id)
    when = g.when
    if isinstance(g, UniqueGift):
        return _trick_ability(g, ch.level)
    if when not in ("hit", "bonus"):
        return None
    return Ability("gift", g.name, "after a hit" if when == "hit" else B,
                   "Your Gift. It has a price: /status shows its effect and drawback.",
                   lambda enc, srd, me, s: enc.use_gift(srd), None, ON_HIT if when == "hit" else NOW, uses="gift")


def abilities_for(srd: Srd, ch: Character) -> list[Ability]:
    """What this character can add to a plan, in the order /ability lists it."""
    has = feature_indexes(srd, ch)
    out = []
    for a in _CLASS:
        if a.feature not in has or (a.key == "horde-breaker" and ch.hunters_prey != "horde-breaker"):
            continue
        if a.key == "flurry-of-blows" and "open-hand-technique" in has:
            a = replace(a, options=OPEN_HAND_TECHNIQUES)
        if a.key in ("bonus-punch", "one-two-punch") and "pugilist-heavy-hitter" in has:
            a = replace(a, options=GRABS)
        if a.key == "one-two-punch" and has_hound(ch):
            a = replace(a, options=(*a.options, *BITES))
        if a.key == "heavy-hitter" and "squared-circle-bone-bender" in has:
            a = replace(a, options=(*GRABS, "grapple-prone"))
        if a.key == "wild-shape":
            a = replace(a, options=tuple(srd.monster(f)["name"] for f in ch.wild_forms))
        out.append(a)
    out += [Ability(k, METAMAGIC[k].name, "with a spell", _META_LINES[k], None, "sorcerer-metamagic", NEXT_SPELL,
                    target="needed" if k == "careful" else None, uses="sorcery-points",
                    options=TRANSMUTE_TYPES if k == "transmuted" else (), option_needed=k == "transmuted")
            for k in ch.metamagic]
    out += [Ability(k, name, A, line, lambda enc, srd, me, s: enc.invoke(srd, s["name"]), "warlock-eldritch-invocations")
            for k, (name, line) in _INVOKED.items() if has_invocation(ch, k)]
    if "hex" in (*ch.prepared_spells, *always_prepared(srd, ch)):
        out.append(Ability("move-hex", "Move Hex", B, "When your hexed foe falls, curse another on a later turn.",
                           lambda enc, srd, me, s: enc.move_hex(srd, s["target"]), None, target="needed"))
    mine = _gift_ability(ch)
    out += [mine] if mine else []
    if has_feat(srd, ch, "grappler") and "pugilist-heavy-hitter" not in has:
        out.append(Ability("punch-and-grab", "Punch and Grab", "with an attack",
                           "Once a turn, an Unarmed Strike that hits can also Grapple.", None, None, NEXT_ATTACK))
    light = _light(srd, ch)
    if len({_index(srd, w) for w in light}) > 1:
        out.append(Ability("off-hand-attack", "Off-hand Attack", B, "After attacking with a Light weapon, strike with "
                           "another one.", _offhand, target="strike", options=tuple(light)))
    if any(_index(srd, w) in ch.weapon_masteries and mastery_of_index(srd, _index(srd, w)) == "cleave" for w in ch.weapons):
        out.append(Ability("cleave", "Cleave", F, "After a hit, swing on into another foe beside the first.", _cleave,
                           None, ON_HIT, target="needed"))
    return out


def ability_uses(srd: Srd, ch: Character, a: Ability) -> int | None:
    """How many uses (or points) are left, or None when it isn't counted."""
    if a.uses is None:
        return None
    return gift_uses_left(ch) if a.uses == "gift" else uses_left(srd, ch).get(a.uses, 0)


def find_ability(srd: Srd, ch: Character, text: str) -> Ability:
    """The ability a player means. Raises ActionError with the nearest matches."""
    from isekai_dm.combat.reactions import find_reaction
    mine, want = abilities_for(srd, ch), fold(text)
    if want == fold("my gift"):
        want = text = "gift"
    for a in mine:
        if want in (fold(a.key), fold(a.name)):
            return a
    r = find_reaction(srd, ch, text)
    if r is not None:
        raise ActionError(f"{r.name} is a reaction: it fires by itself. /ability name:{r.name} option:off "
                          "stops it, and option:on brings it back.")
    if ch.gift_id and want in ("gift", fold(gift(ch.gift_id).name)):
        g = gift(ch.gift_id)
        if isinstance(g, UniqueGift):
            if g.where != "fight":
                raise ActionError(not_in_a_fight(g))
            raise ActionError(f"{g.name} is always on: {power_text(g, ch.level)}")
        raise ActionError(f"{g.name} fires by itself ({TRIGGERS[g.trigger].text[0].lower()}{TRIGGERS[g.trigger].text[1:]}).")
    if ch.hound and same_name(text, ch.hound["name"]):                 # last: a real ability's name comes first
        return next(a for a in mine if a.key == "hound")
    part = [a for a in mine if len(want) > 2 and want in fold(a.name)]
    if len(part) == 1:
        return part[0]
    if not mine:
        raise ActionError(f"{ch.name} has no abilities to use in a fight yet.")
    near = part or sorted(mine, key=lambda a: -SequenceMatcher(None, want, fold(a.name)).ratio())[:2]
    raise ActionError(f"{ch.name} has no {text}. Did you mean {' or '.join(a.name for a in near)}?")


def _match_option(ch: Character, a: Ability, text: str) -> str:
    found = next((o for o in a.options if fold(o) == fold(text)), None)
    if found is None:
        if a.key == "cunning-strike" and fold(text) == "poison":
            raise ActionError(NO_POISON)
        raise ActionError(f"{a.name}'s options: {', '.join(a.options)}." if a.options
                          else f"{a.name} has no options.")
    return found


# (ability, option) -> the resource it brings back, for a plan that uses it right after
REFILLS = {("convert-spell-slot", None): "sorcery-points", ("regain-inspiration", None): "bardic-inspiration",
           ("wild-resurgence", "wild-shape"): "wild-shape"}


def check_ability(enc, srd: Srd, me, raw: dict, target_of: Callable[[str], str], before: list[dict]) -> dict:
    """The step as the engine will take it. `target_of` turns a name into an id; `before`: the plan's earlier steps.
    Raises ActionError when the plan can't work as written."""
    ch = me.character
    a = find_ability(srd, ch, raw.get("name") or raw.get("ability") or "")
    s: dict = {"kind": "ability", "name": a.key}
    if a.key in HOUND_ORDERS:
        enc.hound_listens(me.id)
        if fold(raw.get("option") or "") in ("dash", "disengage"):       # it needs no target
            a = replace(a, target=None)
    if a.key == "gift":
        s["label"] = a.name
    if raw.get("target"):
        s["target"] = target_of(raw["target"])
    elif a.target == "strike":
        last = next((x["target"] for x in reversed(before) if x["kind"] == "attack"), None)
        if last is None:
            raise ActionError(WHO)
        s["target"] = last
    elif a.target == "needed":
        raise ActionError(WHO)
    if a.square:
        where = raw.get("option") or raw.get("square")
        if not where and a.square_needed and ("target" not in s or a.key == "gift"):
            if a.key == "gift":
                raise ActionError(f"Where? {a.name} needs a square, like E5.")
            raise ActionError(f"Where to? {a.name} needs a square, or the foe to dash past.")
        if where:
            s["option"] = str(where).upper()
    elif raw.get("option"):
        s["option"] = _match_option(ch, a, raw["option"])
    elif a.option_needed:
        raise ActionError(f"Which one? {a.name}'s options: {', '.join(a.options)}.")
    if s.get("option") in BITES:
        enc.hound_listens(me.id)
    if raw.get("amount") is not None and a.amount:
        n = raw["amount"]
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise ActionError("The amount is a whole number, 1 or more.")
        s["amount"] = n
    if a.timing == ON_HIT and not any(x["kind"] == "attack" for x in before):
        raise ActionError(f"{a.name} needs a hit: add an attack first.")
    if a.key == "passing-cut" and not any(x["kind"] == "attack" for x in before):
        raise ActionError(f"{a.name} follows a draw: add the attack first.")
    left = ability_uses(srd, ch, a)
    going = a.key == "rage" and me.id in enc.rage_added
    refilled = any(REFILLS.get((x.get("name"), x.get("option"))) == a.uses for x in before if x["kind"] == "ability")
    if left == 0 and s.get("option") not in a.free_with and not going and not refilled:
        more = " Or add the option exhaustion." if a.key == "dig-deep" else ""
        if a.uses == "moxie":
            raise ActionError(f"{ch.name} has no Moxie left for {a.name}; a rest brings it back.")
        raise ActionError(f"{ch.name} has no uses of {a.name} left; a rest brings them back.{more}")
    return s


def check_timing(srd: Srd, ch: Character, steps: list[dict]) -> None:
    """Abilities that change the next attack or spell need one after them. Raises ActionError."""
    for i, s in enumerate(steps):
        if s["kind"] != "ability":
            continue
        a = find_ability(srd, ch, s["name"])
        want = {NEXT_ATTACK: "attack", NEXT_SPELL: "cast"}.get(a.timing)
        if want and not any(x["kind"] == want for x in steps[i + 1:]):
            what = "an attack" if want == "attack" else "a spell"
            how = "/attack" if want == "attack" else "/cast"
            raise ActionError(f"{a.name} changes {what}: add {'the attack' if want == 'attack' else 'the spell'} first "
                              f"with {how}, or say both in one message.")
    points = sum(METAMAGIC[s["name"]].cost for s in steps if s.get("name") in METAMAGIC)
    left = uses_left(srd, ch).get("sorcery-points", 0)
    if points > left and not any(s.get("name") == "convert-spell-slot" for s in steps):
        raise ActionError(f"That Metamagic costs {points} Sorcery Points; {ch.name} has {left}.")


def change_attack(enc, srd: Srd, me, weapon: str, changes: list[dict], target: str) -> tuple[dict, list[dict], list[tuple[dict, str]]]:
    """What the plan's changes do to this attack: (flags for Encounter.attack, the changes used, [(change, why not)])."""
    flags, used, refused = {}, [], []
    for s in changes:
        try:
            if s["name"] == "reckless-attack":
                enc._check_reckless(me)
                flags["reckless"] = True
            elif s["name"] == "sacred-weapon":
                ranged = enc._attack_shape(srd, me, weapon, None)[0]
                enc._sacred_weapon_ready(srd, me, weapon, ranged=ranged, reaction=False)
                flags["sacred_weapon"] = True
            elif s["name"] == "cunning-strike":
                enc._cunning_ready(srd, me, s["option"], enc.combatants[target])
                flags["cunning_strike"] = s["option"]
            elif s["name"] == "punch-and-grab":
                enc._then_ready(srd, me, enc.combatants[target], weapon, ("grapple",), reaction=False)
                flags["then"] = ("grapple",)
            elif s["name"] == "heavy-hitter":
                then = tuple(s["option"].split("-"))
                enc._then_ready(srd, me, enc.combatants[target], weapon, then, reaction=False)
                flags["then"] = then
            elif s["name"] == "haymaker":
                enc._haymaker_ready(srd, me, weapon)
                flags["haymaker"] = True
            elif s["name"] == "dread-hand":
                enc._dread_ready(srd, me)
                flags["dread_hand"] = True
            elif s["name"] == "gift":
                enc._arm_ready(srd, me, weapon, enc.combatants[target])
                flags["gift"] = True
            else:
                continue
        except ActionError as e:
            refused.append((s, str(e)))
        else:
            used.append(s)
    return flags, used, refused


def metamagic_of(changes: list[dict], cast: dict) -> dict:
    """The Metamagic options for one casting, from the changes before it."""
    out = {}
    for s in changes:
        k = s["name"]
        if k not in METAMAGIC:
            continue
        if k == "careful":
            out[k] = [s["target"]]
        elif k == "heightened":
            out[k] = s.get("target") or cast.get("target")
            if out[k] is None:
                raise ActionError(f"Heightened Spell needs to know which foe. {WHO}")
        else:
            out[k] = s.get("option") or True
    return out


HOUND_ORDERS = ("hound", "hounds-bite")
HARMS = {"lands-aid", "fighting-words", "divine-smite"}        # hurts without an attack: a stopped clock forbids it


def run_ability(enc, srd: Srd, step: dict) -> list[str]:
    """One ability step for the current combatant, through the engine. Its refusals propagate; an ability waiting for
    a hit that never came says so and spends nothing."""
    me = enc.actor
    a = find_ability(srd, me.character, step["name"])
    if a.run is None:
        raise ActionError(f"{a.name} changes the next {'attack' if a.timing == NEXT_ATTACK else 'spell'}.")
    if a.timing == ON_HIT:
        landed = {"divine-smite": me.id in enc._melee_hits, "gift": me.id in enc._gift_hits,
                  "stunning-strike": me.id in enc._gift_hits,
                  "cleave": _last_weapon(enc, srd, me, hit=True) is not None}[a.key]
        if not landed:
            return [f"{me.name}'s {a.name} needed a hit, so nothing was spent."]
    if a.key in HARMS or (a.key == "turn-undead" and me.character.level >= 5):       # Sear Undead
        enc._no_harm(me)
    result = a.run(enc, srd, me, step)
    if isinstance(result, str):
        return result.split("\n")
    lines = []
    for r in [result] if isinstance(result, CombatAttack) else result:
        lines += attack_text(enc, r) if isinstance(r, CombatAttack) else [r]
    return lines
