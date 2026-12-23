"""Corrections applied on load where the vendored data still carries 2014 values.

Each entry is checked against the SRD 5.2.1 Core Traits tables (see SOURCE.md) and pinned by
tests/test_errata.py. Rules that are stated as a property ("Martial weapons that have the Finesse or
Light property") are computed from the weapon data instead of listed by hand.
"""
from __future__ import annotations

import copy

SKILL_OPTIONS_ADD = {"fighter": ["persuasion"], "wizard": ["nature"]}
SKILL_OPTIONS_REMOVE = {"rogue": ["performance"]}
MARTIAL_BY_PROPERTY = {"rogue": {"finesse", "light"}, "monk": {"light"}}
CATEGORY_REPLACE = {"hide-armor": ("light-armor", "medium-armor")}

COST_REPLACE = {        # the SRD's Weapons, Adventuring Gear and Tools tables
    "longbow": (50, "gp"), "hand-crossbow": (75, "gp"), "javelin": (5, "sp"), "spear": (1, "gp"), "dart": (5, "cp"),
    "alchemists-fire": (50, "gp"), "basket": (4, "sp"), "bedroll": (1, "gp"), "blanket": (5, "sp"),
    "caltrops": (1, "gp"), "chest": (5, "gp"), "clothes-travelers": (2, "gp"), "component-pouch": (25, "gp"),
    "parchment": (1, "sp"), "poisoners-kit": (50, "gp")}

MAGIC_ITEM_TEXT = {     # records whose text was scrambled when the document was converted
    "potions-of-healing": (
        "Potion\n\nYou regain Hit Points when you drink this potion. The number of Hit Points depends on the potion's "
        "rarity.\n\nPotion of Healing: 2d4 + 2, Common\nPotion of Healing (greater): 4d4 + 4, Uncommon\n"
        "Potion of Healing (superior): 8d4 + 8, Rare\nPotion of Healing (supreme): 10d4 + 20, Very Rare"),
    "potion-of-heroism": (
        "Potion\n\nWhen you drink this potion, you gain 10 Temporary Hit Points that last for 1 hour. For the same "
        "duration, you are under the effect of the Bless spell (no Concentration required)."),
}


def _skill_ref(skill: str) -> dict:
    return {"option_type": "reference",
            "item": {"index": f"skill-{skill}", "name": f"Skill: {skill.replace('-', ' ').title()}",
                     "url": f"/api/2024/proficiencies/skill-{skill}"}}


def _skill_choice(cls: dict) -> dict | None:
    for choice in cls.get("proficiency_choices", []):
        opts = choice["from"]["options"]
        if opts and all(o.get("option_type") == "reference" and o["item"]["index"].startswith("skill-")
                        for o in opts):
            return choice
    return None


def apply_class_errata(classes: list[dict], equipment: list[dict]) -> list[dict]:
    classes = copy.deepcopy(classes)
    martial = [e for e in equipment
               if any(c["index"] == "martial-weapons" for c in e.get("equipment_categories", []))]
    for cls in classes:
        idx = cls["index"]
        choice = _skill_choice(cls)
        if choice is not None:
            opts = choice["from"]["options"]
            drop = {f"skill-{s}" for s in SKILL_OPTIONS_REMOVE.get(idx, [])}
            opts[:] = [o for o in opts if o["item"]["index"] not in drop]
            have = {o["item"]["index"] for o in opts}
            opts.extend(_skill_ref(s) for s in SKILL_OPTIONS_ADD.get(idx, []) if f"skill-{s}" not in have)
        if idx in MARTIAL_BY_PROPERTY:
            wanted = MARTIAL_BY_PROPERTY[idx]
            allowed = {f"{e['index']}s" for e in martial
                       if wanted & {p["index"] for p in e.get("properties", [])}}
            all_martial = {f"{e['index']}s" for e in martial}
            kept = [p for p in cls["proficiencies"] if p["index"] not in all_martial]
            kept += [{"index": a, "name": a.replace("-", " ").title(), "url": ""} for a in sorted(allowed)]
            cls["proficiencies"] = kept
    return classes


def apply_equipment_errata(equipment: list[dict]) -> list[dict]:
    equipment = copy.deepcopy(equipment)
    for item in equipment:
        if item["index"] in COST_REPLACE:
            quantity, unit = COST_REPLACE[item["index"]]
            item["cost"] = {"quantity": quantity, "unit": unit}
        if item["index"] in CATEGORY_REPLACE:
            old, new = CATEGORY_REPLACE[item["index"]]
            for cat in item.get("equipment_categories", []):
                if cat["index"] == old:
                    cat.update(index=new, name=new.replace("-", " ").title())
    return equipment


def apply_magic_item_errata(items: list[dict]) -> list[dict]:
    return [{**i, "desc": MAGIC_ITEM_TEXT.get(i["index"], i["desc"])} for i in items]
