"""Using an item in a fight: potions, Spell Scrolls, the Wand of Magic Missiles and the Pearl of Power. Mixed into Encounter."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import fold
from isekai_dm.combat.blessings import BLESSED
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import grant_temp_hp, heal
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import parse, roll
from isekai_dm.rules.items import SCROLL, Item, ItemError, item_name, on_spell_list
from isekai_dm.rules.spellcasting import SpellError, casting_ability, max_slots, spell_ability
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import spell_profile

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter
    from isekai_dm.combat.spells import SpellResult

HEALING = {"potion-of-healing": "2d4+2", "potion-of-healing-greater": "4d4+4", "potion-of-healing-superior": "8d4+8"}
POTIONS = (*HEALING, "potion-of-resistance", "potion-of-heroism", "potion-of-invisibility")
TOUCH_FT = 5
HEROISM_HP = 10
WAND_MOST = 3                    # charges in one use
PEARL_MOST = 3                   # the highest slot level a pearl brings back
INVISIBLE = "invisible"
FILLER = frozenset({"a", "an", "the", "my", "our", "of", "one", "some", "last"})
SCROLL_CHECK_DC = 10              # plus the spell's level, for a scroll above what the reader can cast
OTHER_WORDS = {"health": "healing", "heal": "healing", "potions": "potion", "missile": "missiles"}


class ScrollFails(Exception):
    """The reader couldn't master a scroll above their level: the scroll is gone, and nothing is cast."""


@dataclass(frozen=True)
class UseResult:
    line: str
    healed: int = 0
    notes: tuple[str, ...] = ()
    spell: SpellResult | None = None


def _usable(srd: Srd, ch: Character, item: Item) -> bool:
    if item.key == SCROLL:
        return on_spell_list(srd, ch, item.spell)
    return item.key in (*POTIONS, gear.MISSILES) or (item.key == gear.PEARL and item.attuned)


def usable_items(srd: Srd, ch: Character) -> list[Item]:
    """What this character could use on a turn."""
    return [i for i in gear.items_of(srd, ch) if _usable(srd, ch, i)]


def _why_not(srd: Srd, c: Combatant, item: Item) -> str:
    name = item_name(srd, item)
    if item.key == SCROLL:
        kind = srd.cls(c.character.class_index)["name"]
        return f"{c.name} can't read the {name}: it isn't on the {kind} spell list."
    if item.key == gear.PEARL:
        return f"{c.name} isn't attuned to the {name}."
    return f"The {name} isn't something to use in a fight."


def _words(text: str) -> set[str]:
    return {OTHER_WORDS.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower())} - FILLER


def find_usable(srd: Srd, c: Combatant, text: str, gone: set[str] = frozenset()) -> Item:
    """The item the player means. `gone`: ids the plan has used up already. Of several healing potions, the strongest
    when Bloodied and the weakest otherwise."""
    ch = c.character
    have = usable_items(srd, ch)
    left = [i for i in have if i.id not in gone]
    by_id = next((i for i in left if i.id == text), None)
    if by_id is not None:
        return by_id

    def meant(items: list[Item]) -> list[Item]:
        exact = [i for i in items if fold(item_name(srd, i)) == fold(text)]
        return exact or [i for i in items if _words(text) and _words(text) <= _words(item_name(srd, i))]
    found = meant(left)
    if not found:
        spent = next((i for i in have if i.id == text), None) or next(iter(meant(have)), None)
        if spent is not None:
            raise ActionError(f"{c.name} has no other {item_name(srd, spent)}.")
        other = next(iter(meant(gear.items_of(srd, ch))), None)
        if other is not None:
            raise ActionError(_why_not(srd, c, other))
        names = ", ".join(dict.fromkeys(item_name(srd, i) for i in left)) or "none"
        raise ActionError(f"{c.name} has no {text} to use. Items: {names}.")
    potions = sorted((i for i in found if i.key in HEALING), key=lambda i: list(HEALING).index(i.key))
    if potions:
        return potions[-1 if c.hp * 2 <= c.max_hp else 0]
    return found[0]


class ItemFeatures:
    def use_item(self: Encounter, srd: Srd, item_id: str, *, target: str | None = None, at: str | None = None,
                 aim: str | None = None, amount: int | None = None, targets: list[str] | None = None) -> UseResult:
        """The acting character uses something from their pack. Every check runs before anything is spent. `targets`: for a
        scroll whose spell takes several."""
        c = self.actor
        if c.character is None:
            raise ActionError(f"{c.name} carries nothing to use.")
        if c.id in self.wild_forms:
            raise ActionError(f"{c.name} can't use items in Wild Shape.")
        try:
            item = gear.find(srd, c.character, item_id)
        except ItemError as e:
            raise ActionError(str(e)) from e
        if item.key in POTIONS:
            return self._potion(srd, c, item, self._get(target) if target else c)
        if item.key == gear.MISSILES:
            return self._missiles(srd, c, item, target, 1 if amount is None else amount)
        if item.key == gear.PEARL:
            return self._pearl(srd, c, item)
        if item.key == SCROLL:
            return self._scroll(srd, c, item, targets or ([target] if target else []), at, aim)
        raise ActionError(_why_not(srd, c, item))

    def _scroll(self: Encounter, srd: Srd, c: Combatant, item: Item, targets: list[str], at: str | None,
                aim: str | None) -> UseResult:
        """Read a scroll: its spell with no slot. One above the reader's level takes an ability check first, and it's used
        up either way."""
        if not on_spell_list(srd, c.character, item.spell):
            raise ActionError(_why_not(srd, c, item))
        level = spell_profile(srd, item.spell).level
        said: list[str] = []

        def master() -> None:
            ok, line = self.master_scroll(srd, c, item)
            said.append(line)
            if not ok:
                raise ScrollFails
        head = f"📜 {c.name} reads a {item_name(srd, item)}."
        try:
            result = self.cast(srd, item.spell, targets=targets, at=at, aim=aim, item_level=level, on_action=master)
        except SpellError as e:
            raise ActionError(str(e)) from e
        except ScrollFails:
            return UseResult(head + said[0])
        return UseResult(head + said[0], spell=result)

    def master_scroll(self: Encounter, srd: Srd, c: Combatant, item: Item) -> tuple[bool, str]:
        """The scroll is used up, and a spell above the reader's level takes a check: (whether it works, what to say)."""
        c.character = gear.remove(srd, c.character, item.id)[0]
        level = spell_profile(srd, item.spell).level
        if level <= max(max_slots(srd, c.character), default=0):
            return True, ""
        ability = spell_ability(srd, c.character, item.spell) or casting_ability(srd, c.character)
        check = self._skill_check(srd, c, ability, None, SCROLL_CHECK_DC + level)
        line = f" It's above {c.name}'s level: {ABILITY_NAMES[ability]} check {check.total} vs DC {check.dc}, "
        return check.success, line + ("a success." if check.success else
                                      "a failure. The words fade and the scroll is gone.")

    def _potion(self: Encounter, srd: Srd, c: Combatant, item: Item, who: Combatant) -> UseResult:
        name = item_name(srd, item)
        if who.side != c.side:
            raise ActionError(f"{who.name} is a foe; the {name} is for your own side.")
        if who.dead:
            raise ActionError(f"{who.name} is dead; the {name} can't help.")
        if item.key in HEALING and who.hp >= who.max_hp:
            raise ActionError(f"{who.name} is already at full HP.")
        self._require_within(c, who, TOUCH_FT, name)
        self.use("bonus_action")
        c.character = gear.remove(srd, c.character, item.id)[0]
        healed = 0
        if item.key in HEALING:
            healed = heal(who, roll(parse(HEALING[item.key]), self.rng).total)
            effect = f"regains {healed} HP"
        elif item.key == "potion-of-resistance":
            who.resistances = who.resistances | {item.damage}
            effect = f"takes half damage from {item.damage} for the rest of the fight"
        elif item.key == "potion-of-heroism":
            grant_temp_hp(who, HEROISM_HP)
            who.effects.add(BLESSED)
            self.brews.add((who.id, BLESSED))
            effect = f"has {who.temp_hp} Temporary Hit Points and is blessed: +1d4 to attack rolls and saving throws"
        else:
            add_condition(who, INVISIBLE)
            self.brews.add((who.id, INVISIBLE))
            effect = "is Invisible until they attack, deal damage or cast a spell"
        did = f"drinks {a_or_an(name)} and" if who is c else f"gives {who.name} {a_or_an(name)}: {who.name}"
        return UseResult(f"🧪 {c.name} {did} {effect}.", healed)

    def _missiles(self: Encounter, srd: Srd, c: Combatant, item: Item, target: str | None, charges: int) -> UseResult:
        name, left = item_name(srd, item), gear.CHARGES - item.spent
        if not 1 <= charges <= WAND_MOST:
            raise ActionError(f"The {name} takes 1 to {WAND_MOST} charges at a time.")
        if charges > left:
            raise ActionError(f"The {name} has {left} charge{'' if left == 1 else 's'} left until a Long Rest."
                              if left else f"The {name} is out of charges until a Long Rest.")
        try:
            result = self.cast(srd, "magic-missile", targets=[target] if target else [], item_level=charges)
        except SpellError as e:
            raise ActionError(str(e)) from e
        left -= charges
        line = f"🪄 {c.name} uses the {name} ({left} of {gear.CHARGES} charges left)."
        if left == 0 and self.rng.randint(1, 20) == 1:
            c.character = gear.remove(srd, c.character, item.id)[0]
            line += " With its last charge gone, it crumbles to ash."
        else:
            c.character = gear.swap(srd, c.character, replace(item, spent=item.spent + charges))
        return UseResult(line, spell=result)

    def _pearl(self: Encounter, srd: Srd, c: Combatant, item: Item) -> UseResult:
        name, ch = item_name(srd, item), c.character
        if not item.attuned:
            raise ActionError(_why_not(srd, c, item))
        if item.spent:
            raise ActionError(f"The {name} is spent until a Long Rest.")
        level = max((n for n, spent in ch.slots_expended.items() if spent and n <= PEARL_MOST), default=None)
        if level is None:
            raise ActionError(f"{c.name} has no spent spell slot of level {PEARL_MOST} or lower.")
        self.use("action")
        slots = {**ch.slots_expended, level: ch.slots_expended[level] - 1}
        c.character = gear.swap(srd, replace(ch, slots_expended={k: v for k, v in slots.items() if v}),
                                replace(item, spent=1))
        return UseResult(f"🔮 {c.name}'s {name} brings back a level {level} spell slot.")
