"""Teaching tips: each board rule explains itself the first time it comes up in a fight."""
from __future__ import annotations

TIPS: dict[str, str] = {
    "cover": "Walls and creatures between you and a target give it cover: half is +2 AC, three-quarters +5, "
             "total means you can't target it.",
    "unseen": "Attacking something you can't see gives Disadvantage; attacking someone who can't see you "
              "gives Advantage.",
    "hide": "To hide you need to be out of every enemy's sight (darkness, fog, or behind solid cover), then beat "
            "DC 15 with Stealth.",
    "spotted": "The 2024 rules are unclear about when hiding ends. A common reading, used here: an enemy who sees "
               "you clearly, with no cover and not in dim light, finds you.",
    "heard": "Hidden creatures can still be heard. Passive Perception (10 + your Perception bonus) tells you "
             "roughly where they moved.",
    "guess": "You can attack a square you think a hidden creature is in, with Disadvantage. Guess wrong and the "
             "attack is wasted.",
    "dim": "Dim light is lightly obscured: Perception checks to see into it have Disadvantage, and it's enough to "
           "stay hidden in, but not to hide in.",
    "darkvision": "Darkvision sees darkness as dim light, and dim light as bright, out to its range. It can't see "
                  "through fog.",
    "torch": "A torch lights 20 feet brightly and 20 more dimly. Anyone carrying one is easy to see; drop it to "
             "slip away.",
    "area": "Area spells hit everyone in their shape, friend or foe. A wall between the spell's point of origin and "
            "a creature shields it, and partial cover adds to Dexterity saves.",
    "magical-darkness": "Magical Darkness blocks darkvision too, and ordinary light like torches can't brighten it.",
    "fog": "Fog is heavily obscured: no one can see into it, darkvision or not, so creatures inside can hide.",
    "gift": "Gifts are this world's house rules, not standard D&D. Each has a drawback the engine applies for you.",
    "save": "A saving throw: some attacks and spells don't roll to hit. You roll a d20 plus your bonus with the "
            "ability it names, and resist if you reach the DC.",
    "range": "Class features reach only so far. Check the distance on the board before you spend your turn.",
}


class TeachingFeatures:
    """Mixed into the Encounter: `taught` holds the tips already given in this fight."""

    def teach(self, key: str) -> str:
        """'💡 <tip>' the first time this rule comes up in the encounter, '' after that."""
        taught = self.__dict__.setdefault("taught", set())
        if key in taught:
            return ""
        taught.add(key)
        return "💡 " + TIPS[key]
