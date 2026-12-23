"""Load the vendored SRD 5.2.1 (2024 rules) data and look records up by name or index."""
from __future__ import annotations

import difflib
import json
import re
from functools import cache
from pathlib import Path

from isekai_dm.srd.errata import apply_class_errata, apply_equipment_errata, apply_magic_item_errata

DATA_DIR = Path(__file__).parent / "data"
HOMEBREW_DIR = Path(__file__).parent.parent / "homebrew"   # classes that aren't in the SRD (see its SOURCE.md)


class SrdLookupError(KeyError):
    """A rules record was not found. The message suggests the closest valid names."""

    def __str__(self) -> str:  # KeyError wraps its message in quotes; show it plainly
        return str(self.args[0]) if self.args else ""


def normalize(name: str) -> str:
    """'  Sleight of Hand ' -> 'sleight-of-hand'."""
    return re.sub(r"[\s_]+", "-", name.strip().lower())


# Everyone can make an Unarmed Strike (SRD 5.2.1 Rules Glossary): 1 + Strength modifier bludgeoning damage.
# It isn't equipment, but as a record it flows through the same attack code as weapons.
UNARMED_STRIKE = {
    "index": "unarmed-strike",
    "name": "Unarmed Strike",
    "equipment_categories": [{"index": "weapons", "name": "Weapons"},
                             {"index": "melee-weapons", "name": "Melee Weapons"}],
    "damage": {"damage_dice": "1", "damage_type": {"index": "bludgeoning", "name": "Bludgeoning"}},
    "properties": [],
    "range": {"normal": 5},
}


class _Table:
    def __init__(self, kind: str, records: list[dict]):
        self.kind = kind
        self.records = records
        self._by_key: dict[str, dict] = {}
        self._hints: dict[str, str] = {}             # for names that aren't here: working out a hint is slow
        for r in records:
            self._by_key[r["index"]] = r
            self._by_key.setdefault(normalize(r["name"]), r)

    def get(self, name: str) -> dict:
        key = normalize(name)
        if key in self._by_key:
            return self._by_key[key]
        if key not in self._hints:
            close = difflib.get_close_matches(key, [r["index"] for r in self.records], n=3, cutoff=0.5)
            if len(self._hints) > 1000:              # names come from players too
                self._hints.clear()
            self._hints[key] = f" Did you mean: {', '.join(close)}?" if close else ""
        raise SrdLookupError(f"No {self.kind} named '{name.strip()}'.{self._hints[key]}")


class Srd:
    def __init__(self, data_dir: Path):
        def read(filename: str) -> list[dict]:
            return json.loads((data_dir / f"5e-SRD-{filename}.json").read_text(encoding="utf-8"))

        def table(kind: str, filename: str) -> _Table:
            return _Table(kind, read(filename))

        def homebrew(filename: str) -> list[dict]:
            return json.loads((HOMEBREW_DIR / f"{filename}.json").read_text(encoding="utf-8"))

        equipment = apply_equipment_errata(read("Equipment")) + [UNARMED_STRIKE]
        self._classes = _Table("class", apply_class_errata(read("Classes"), equipment) + homebrew("classes"))
        self._species = table("species", "Species")
        self._backgrounds = table("background", "Backgrounds")
        self._equipment = _Table("equipment", equipment + homebrew("equipment"))
        self._skills = table("skill", "Skills")
        self._levels = _Table("class level", read("Levels") + homebrew("levels"))
        self._monsters = table("monster", "Monsters")
        self._companions = _Table("companion", homebrew("companions"))   # found by name, never listed
        self._spells = table("spell", "Spells")
        self._subclasses = _Table("subclass", read("Subclasses") + homebrew("subclasses"))
        self._features = _Table("feature", read("Features") + homebrew("features"))
        self._feats = table("feat", "Feats")
        self._magic_items = _Table("magic item", apply_magic_item_errata(read("Magic-Items")))

    def cls(self, name: str) -> dict:
        return self._classes.get(name)

    def classes(self) -> list[dict]:
        return list(self._classes.records)

    def species(self, name: str) -> dict:
        return self._species.get(name)

    def background(self, name: str) -> dict:
        return self._backgrounds.get(name)

    def equipment(self, name: str) -> dict:
        return self._equipment.get(name)

    def equipment_records(self) -> list[dict]:
        return list(self._equipment.records)

    def skill(self, name: str) -> dict:
        return self._skills.get(name)

    def monster(self, name: str) -> dict:
        try:
            return self._companions.get(name)
        except SrdLookupError:
            return self._monsters.get(name)

    def spell(self, name: str) -> dict:
        return self._spells.get(name)

    def spells(self) -> list[dict]:
        return list(self._spells.records)

    def monsters(self) -> list[dict]:
        return list(self._monsters.records)

    def levels(self) -> list[dict]:
        return list(self._levels.records)

    def subclass(self, name: str) -> dict:
        return self._subclasses.get(name)

    def subclasses(self) -> list[dict]:
        return list(self._subclasses.records)

    def feature(self, name: str) -> dict:
        return self._features.get(name)

    def feat(self, name: str) -> dict:
        return self._feats.get(name)

    def magic_item(self, name: str) -> dict:
        return self._magic_items.get(name)

    def level(self, class_index: str, level: int) -> dict:
        return self._levels.get(f"{self.cls(class_index)['index']}-{level}")


@cache
def _load(data_dir: Path) -> Srd:
    return Srd(data_dir)


def load_srd(data_dir: Path | None = None) -> Srd:
    return _load(Path(data_dir) if data_dir else DATA_DIR)
