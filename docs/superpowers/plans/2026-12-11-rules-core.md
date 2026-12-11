# Rules Core (Phase 1, Plan 1 of 9) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested, pure-Python rules core that loads the 2024 free rules (SRD 5.2.1), builds level-1 characters for all 12 classes, resolves dice, checks, saves and attacks with teaching explanations, and prints the Status screen. No Discord, no AI and no database yet.

**Architecture:** A `src/` Python package. `srd/` loads vendored JSON rules data; `rules/` holds pure functions (dice, abilities, character building, derived stats, resolution) that take an injected random source so every result is reproducible; `present/` turns results into the text players see. A small CLI demo proves the pieces work together. Every later plan (battle board, Gifts, Discord, AI DM) calls into this package; the AI never computes a number.

**Tech Stack:** Python 3.12, pytest, ruff, hatchling. No runtime dependencies beyond the standard library in this plan.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE (sections: Constraints, Reincarnation, Play, Calls made by Claude).

## Portfolio screenshot checklist (capture during the build)

- [ ] `pytest -q` output with every test passing (end of Task 8)
- [ ] `isekai-dm demo` output showing the Status screen, a saving throw and an attack (Task 8)
- [ ] The repo tree in your editor, showing `srd/`, `rules/`, `present/` and `tests/`
- [ ] The README's attribution section (Task 1)
- [ ] `ruff check .` passing clean

## Phase 1 plan sequence

This plan is first of nine. Each produces working, testable software on its own:

1. **Rules core** (this plan)
2. Class features, subclasses, spells and combat actions, levels 1–3, all 12 classes
3. Battle board: grid, movement, opportunity attacks, line of sight, cover, stealth, image and text renderers
4. Gifts: parts catalog, power budgets, the 1,000-Gift generator, naming, the server-wide pool
5. Discord shell: bot, threads, parties, quorum, sessions, Postgres persistence, admin role and queue
6. AI DM: prompts, message batching, rules-engine requests, lessons and tips, story threads, spotlight, world bible, spending caps
7. Reincarnation flow: backstory, guided creation, appearance prompts and portraits, Gift offer
8. Tournament arc
9. AWS: Terraform, EC2, Docker, ECR, GitHub Actions, SSM, CloudWatch, backups, runbook

## Global Constraints

- Python 3.12; package name `isekai_dm`; `src/` layout; tests under `tests/`; `ruff check .` must pass.
- Rules data is SRD 5.2.1 (2024 rules) only, vendored from `5e-bits/5e-database` at commit `a6212beb4b278917c2cff41c2b04c4ef4f3e0d6f`, path `src/2024/en/`, MIT-licensed. Never hand-type rules values that the data already holds.
- The rules engine owns every number. Every function that rolls takes an `rng` argument (anything with `randint(a, b) -> int`); nothing reads a global random state.
- Ability scores use the standard array `(15, 14, 13, 12, 10, 8)`. No rolled stats.
- Background increase: either +2 and +1 to two *different* abilities from the background's three, or +1 to all three. No score may exceed 20.
- Level-1 HP = the class hit die's maximum + Constitution modifier.
- Proficiency bonus: +2 at levels 1–4, +3 at levels 5–8 (general formula `2 + (level - 1) // 4`).
- Weapon re-skins (exact): Katana → longsword, Wakizashi → shortsword, Nodachi → greatsword, Naginata → glaive, Kunai → dagger, Yumi → longbow. Displayed as `"Katana (Longsword rules)"`.
- README carries this attribution statement verbatim: `This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.` plus a credit to 5e-bits/5e-database (MIT).
- Out of scope here (later plans): species traits, class features, spells, conditions, armor-training penalties, the Strength minimum on heavy armor.

## Review Focus

1. **Names typed by players or the AI** ("  Rogue ", "KATANA", "rouge"): lookups ignore case and surrounding spaces; an unknown name raises an error that suggests the closest valid names. Pinned in Task 1 and Task 5.
2. **Dice expressions the AI sends in odd shapes** ("1D20 + 5", "d20-1", "d20+", ""): valid ones parse, invalid ones raise `DiceError`, never crash or roll something else. Pinned in Task 2.
3. **Advantage and disadvantage at the same time:** they cancel to a normal roll (one d20). Pinned in Task 2.
4. **Natural 20 / natural 1:** on attack rolls a natural 20 always hits and is a critical hit (damage dice doubled), a natural 1 always misses; on checks and saves a natural 20 is *not* an automatic success. Pinned in Task 6.
5. **Invalid character choices** (a background bonus outside the background's abilities, +2 and +1 on the same ability, a score over 20, a class skill the background already gives, the wrong number of class skills): rejected with a clear `CreationError` message the creation flow can show to the player. Pinned in Tasks 3 and 4.

---

### Task 1: Project scaffold, vendored rules data, and the SRD loader

**Files:**
- Create: `pyproject.toml`, `README.md`, `.gitignore`, `src/isekai_dm/__init__.py`, `src/isekai_dm/srd/__init__.py`, `src/isekai_dm/srd/loader.py`
- Create: `src/isekai_dm/srd/data/` (all JSON files from `src/2024/en/` of the pinned commit), `src/isekai_dm/srd/data/SOURCE.md`
- Test: `tests/test_srd_loader.py`

**Interfaces:**
- Produces: `class SrdLookupError(KeyError)`; `class Srd` with methods `cls(name: str) -> dict`, `classes() -> list[dict]`, `species(name: str) -> dict`, `background(name: str) -> dict`, `equipment(name: str) -> dict`, `skill(name: str) -> dict`, `level(class_index: str, level: int) -> dict`; `def load_srd(data_dir: Path | None = None) -> Srd` (default: the packaged `data/` folder, cached after first load).
- Lookups accept a name or index, case- and space-insensitive ("Sleight of Hand", "sleight-of-hand").

- [ ] **Step 1: Scaffold.** `pyproject.toml` with hatchling build, `requires-python = ">=3.12"`, dev extras `pytest` and `ruff`, console script `isekai-dm = "isekai_dm.cli:main"` (the module arrives in Task 8), and package data including `srd/data/*.json`. Copy the JSON files with `git clone` of 5e-bits/5e-database, `git checkout a6212beb4b278917c2cff41c2b04c4ef4f3e0d6f`, copy `src/2024/en/*.json`. `SOURCE.md` records the repo URL, commit, date copied and the MIT license text. `README.md` states the project in two sentences and carries the attribution statement and the 5e-database credit from Global Constraints.

- [ ] **Step 2: Write the failing tests**

```python
from isekai_dm.srd import load_srd, SrdLookupError
import pytest

HIT_DICE = {"barbarian": 12, "bard": 8, "cleric": 8, "druid": 8, "fighter": 10, "monk": 8,
            "paladin": 10, "ranger": 10, "rogue": 8, "sorcerer": 6, "warlock": 8, "wizard": 6}

def test_all_twelve_classes_with_hit_dice():
    srd = load_srd()
    assert {c["index"]: c["hit_die"] for c in srd.classes()} == HIT_DICE

def test_rogue_saves_and_skill_choice():
    rogue = load_srd().cls("rogue")
    assert [s["index"] for s in rogue["saving_throws"]] == ["dex", "int"]
    assert rogue["proficiency_choices"][0]["choose"] == 4

def test_four_backgrounds_with_abilities():
    srd = load_srd()
    assert [a["index"] for a in srd.background("criminal")["ability_scores"]] == ["dex", "con", "int"]
    assert {srd.background(b)["index"] for b in ["Acolyte", "Criminal", "Sage", "Soldier"]} == {"acolyte", "criminal", "sage", "soldier"}

def test_species_speed():
    assert load_srd().species("Goliath")["speed"] == 35

def test_lookup_ignores_case_and_spaces():
    srd = load_srd()
    assert srd.cls("  Rogue ")["index"] == "rogue"
    assert srd.skill("Sleight of Hand")["index"] == "sleight-of-hand"

def test_unknown_name_suggests_closest():
    with pytest.raises(SrdLookupError) as e:
        load_srd().cls("rouge")
    assert "rogue" in str(e.value)

def test_level_table():
    assert load_srd().level("rogue", 1)["class_specific"]["sneak_attack"] == {"dice_count": 1, "dice_value": 6}
```

- [ ] **Step 3: Run to verify they fail.** `pytest tests/test_srd_loader.py -v` → FAIL (module not found).

- [ ] **Step 4: Implement `load_srd` and `Srd` in `src/isekai_dm/srd/loader.py`.** Index each file by `index` and by normalized `name` (lowercase, spaces and underscores to hyphens). Suggestions come from `difflib.get_close_matches` over the indexes, included in the error message.

- [ ] **Step 5: Run to verify they pass.** `pytest tests/test_srd_loader.py -v` → 7 passed. `ruff check .` → clean.

- [ ] **Step 6: Commit.** `git add -A && git commit -m "feat: scaffold project and load SRD 5.2.1 data"`

---

### Task 2: Dice

**Files:**
- Create: `src/isekai_dm/rules/__init__.py`, `src/isekai_dm/rules/dice.py`
- Test: `tests/test_dice.py`

**Interfaces:**
- Produces: `class DiceError(ValueError)`; `class Rng(Protocol): def randint(self, a: int, b: int) -> int`; `class FixedRng` (constructed with a list of ints; returns them in order; raises `AssertionError` if a value is outside `a..b` or the list runs out); `class RollMode(Enum): NORMAL, ADVANTAGE, DISADVANTAGE`; `def combine_modes(advantage: bool, disadvantage: bool) -> RollMode`; `@dataclass(frozen=True) class DiceExpr: count: int; sides: int; modifier: int = 0` with `__str__` giving `"1d20+5"`; `def parse(expr: str) -> DiceExpr`; `@dataclass(frozen=True) class RollResult: expr: DiceExpr; rolls: tuple[int, ...]; kept: tuple[int, ...]; modifier: int; total: int; natural: int | None` (`natural` set only for a single d20); `def roll(expr: str | DiceExpr, rng: Rng, mode: RollMode = RollMode.NORMAL, extra_dice: int = 0) -> RollResult` (`extra_dice` adds that many more dice of the same size, used for critical hits).

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.rules.dice import parse, roll, DiceExpr, DiceError, FixedRng, RollMode, combine_modes
import pytest

@pytest.mark.parametrize("text,expected", [
    ("1d20+5", DiceExpr(1, 20, 5)), ("1D20 + 5", DiceExpr(1, 20, 5)),
    ("d20-1", DiceExpr(1, 20, -1)), ("2d6", DiceExpr(2, 6, 0)),
])
def test_parse_valid(text, expected):
    assert parse(text) == expected

@pytest.mark.parametrize("text", ["d20+", "3x6", "", "0d6", "1d1", "101d6"])
def test_parse_invalid(text):
    with pytest.raises(DiceError):
        parse(text)

def test_roll_sums_dice_and_modifier():
    r = roll("2d6+3", FixedRng([4, 5]))
    assert (r.rolls, r.total, r.natural) == ((4, 5), 12, None)

def test_advantage_keeps_higher():
    r = roll("1d20+2", FixedRng([4, 17]), RollMode.ADVANTAGE)
    assert (r.rolls, r.kept, r.total, r.natural) == ((4, 17), (17,), 19, 17)

def test_disadvantage_keeps_lower():
    assert roll("1d20", FixedRng([4, 17]), RollMode.DISADVANTAGE).total == 4

def test_advantage_and_disadvantage_cancel():
    assert combine_modes(True, True) is RollMode.NORMAL
    assert combine_modes(True, False) is RollMode.ADVANTAGE

def test_mode_rejected_for_non_d20():
    with pytest.raises(DiceError):
        roll("2d6", FixedRng([1, 1, 1, 1]), RollMode.ADVANTAGE)

def test_extra_dice_for_crits():
    assert roll("1d8+3", FixedRng([2, 7]), extra_dice=1).total == 12
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_dice.py -v` → FAIL.

- [ ] **Step 3: Implement in `src/isekai_dm/rules/dice.py`.** Parse with one case-insensitive regex allowing spaces: optional count (default 1, range 1–100), `d`, sides (2–100), optional signed modifier. `roll` rejects a non-NORMAL mode unless the expression is exactly one d20.

- [ ] **Step 4: Run to verify they pass.** `pytest tests/test_dice.py -v` → all pass.

- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: dice parsing and rolling with advantage"`

---

### Task 3: Ability scores, modifiers, proficiency bonus and the background increase

**Files:**
- Create: `src/isekai_dm/rules/abilities.py`, `src/isekai_dm/rules/errors.py`
- Test: `tests/test_abilities.py`

**Interfaces:**
- Produces: `class CreationError(ValueError)` in `errors.py`; in `abilities.py`: `ABILITIES = ("str", "dex", "con", "int", "wis", "cha")`; `ABILITY_NAMES = {"str": "Strength", ...}`; `STANDARD_ARRAY = (15, 14, 13, 12, 10, 8)`; `def modifier(score: int) -> int`; `def proficiency_bonus(level: int) -> int`; `def assign_standard_array(assignment: dict[str, int]) -> dict[str, int]`; `def apply_background_increase(scores: dict[str, int], background: dict, increase: dict[str, int]) -> dict[str, int]` (`background` is the SRD record).

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.rules.abilities import modifier, proficiency_bonus, assign_standard_array, apply_background_increase
from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import load_srd
import pytest

KAITO = {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}

@pytest.mark.parametrize("score,mod", [(1, -5), (8, -1), (10, 0), (15, 2), (16, 3), (20, 5)])
def test_modifier(score, mod):
    assert modifier(score) == mod

@pytest.mark.parametrize("level,pb", [(1, 2), (4, 2), (5, 3), (9, 4)])
def test_proficiency_bonus(level, pb):
    assert proficiency_bonus(level) == pb

def test_standard_array_must_be_used_exactly_once():
    assert assign_standard_array(KAITO) == KAITO
    with pytest.raises(CreationError):
        assign_standard_array({**KAITO, "cha": 15})

def test_criminal_plus_one_each():
    crim = load_srd().background("criminal")
    out = apply_background_increase(KAITO, crim, {"dex": 1, "con": 1, "int": 1})
    assert (out["dex"], out["con"], out["int"]) == (16, 15, 13)

@pytest.mark.parametrize("bad", [
    {"str": 2, "dex": 1},            # str is not a Criminal ability
    {"dex": 3},                      # +3 is never allowed
    {"dex": 2, "con": 2},            # must be +2/+1 or +1/+1/+1
    {"dex": 1, "con": 1},            # +1/+1 needs all three
])
def test_invalid_increases(bad):
    with pytest.raises(CreationError):
        apply_background_increase(KAITO, load_srd().background("criminal"), bad)

def test_no_score_above_20():
    with pytest.raises(CreationError):
        apply_background_increase({**KAITO, "dex": 19}, load_srd().background("criminal"), {"dex": 2, "con": 1})
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_abilities.py -v` → FAIL.

- [ ] **Step 3: Implement in `abilities.py`.** `modifier` is `(score - 10) // 2`. Error messages name the offending ability and the allowed ones, in plain words a player can read.

- [ ] **Step 4: Run to verify they pass.** → all pass.

- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: ability scores, standard array and background increase"`

---

### Task 4: The character and its derived numbers

**Files:**
- Create: `src/isekai_dm/rules/character.py`, `src/isekai_dm/rules/derived.py`
- Test: `tests/test_character.py`, `tests/conftest.py` (fixtures `srd` and `kaito`)

**Interfaces:**
- Consumes: Task 1 `Srd`, Task 3 functions and `CreationError`.
- Produces in `character.py`: `@dataclass class Character: name: str; class_index: str; species_index: str; background_index: str; level: int; ability_scores: dict[str, int]; save_proficiencies: frozenset[str]; skill_proficiencies: frozenset[str]; weapon_proficiencies: frozenset[str]; max_hp: int; current_hp: int; speed: int; armor: str | None; shield: bool; weapons: tuple[str, ...]; gift_id: str | None = None` with `to_dict() -> dict` and `classmethod from_dict(d: dict) -> Character` (JSON-safe; frozensets become sorted lists);
  `def build_character(srd: Srd, *, name: str, class_name: str, species_name: str, background_name: str, scores: dict[str, int], background_increase: dict[str, int], class_skills: list[str], armor: str | None = None, shield: bool = False, weapons: tuple[str, ...] = ()) -> Character`.
- Produces in `derived.py`: `armor_class(srd: Srd, ch: Character) -> int`; `save_bonus(ch: Character, ability: str) -> int`; `skill_bonus(srd: Srd, ch: Character, skill: str) -> int`; `passive_perception(srd: Srd, ch: Character) -> int`; `initiative_bonus(ch: Character) -> int`.
- Rules pinned here: save proficiencies come from the class's `saving_throws`; skills are the background's skill proficiencies plus `class_skills`, which must be exactly the class's `choose` count, drawn from its options, and not already given by the background; weapon proficiencies are the class's `proficiencies` indexes; speed comes from the species; `weapons` are stored as typed (re-skin names allowed, resolved in Task 5). AC: no armor → 10 + Dex mod; armor with `dex_bonus` → base + Dex mod, capped by `max_bonus` when present (2 for medium); no `dex_bonus` → base; shield +2. Initiative = Dex modifier (2024 rules).

- [ ] **Step 1: Write the failing tests.** `conftest.py` builds `kaito`: Rogue, Human, Criminal, scores `{"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}`, increase `{"dex": 1, "con": 1, "int": 1}`, class skills `["Acrobatics", "Deception", "Insight", "Perception"]`, armor `"leather-armor"`, weapons `("Katana", "Kunai")`.

```python
from isekai_dm.rules.character import build_character, Character
from isekai_dm.rules.derived import armor_class, save_bonus, skill_bonus, passive_perception, initiative_bonus
from isekai_dm.rules.errors import CreationError
import pytest

def test_kaito_numbers(srd, kaito):
    assert kaito.ability_scores == {"str": 10, "dex": 16, "con": 15, "int": 13, "wis": 13, "cha": 8}
    assert (kaito.max_hp, kaito.current_hp, kaito.speed) == (10, 10, 30)
    assert armor_class(srd, kaito) == 14
    assert (save_bonus(kaito, "dex"), save_bonus(kaito, "int"), save_bonus(kaito, "str")) == (5, 3, 0)
    assert skill_bonus(srd, kaito, "stealth") == 5          # from Criminal
    assert skill_bonus(srd, kaito, "Perception") == 3
    assert passive_perception(srd, kaito) == 13
    assert initiative_bonus(kaito) == 3

def test_fighter_heavy_armor_and_shield(srd):
    f = build_character(srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
                        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
                        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
                        armor="chain-mail", shield=True)
    assert armor_class(srd, f) == 18
    assert f.max_hp == 12                                    # d10 max + Con +2

def test_class_skill_rules(srd):
    base = dict(name="X", class_name="Rogue", species_name="Human", background_name="Criminal",
                scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
                background_increase={"dex": 1, "con": 1, "int": 1})
    with pytest.raises(CreationError):   # Stealth already comes from Criminal
        build_character(srd, **base, class_skills=["Stealth", "Acrobatics", "Insight", "Perception"])
    with pytest.raises(CreationError):   # Rogue chooses 4
        build_character(srd, **base, class_skills=["Acrobatics"])
    with pytest.raises(CreationError):   # Arcana is not a Rogue option
        build_character(srd, **base, class_skills=["Arcana", "Acrobatics", "Insight", "Perception"])

def test_round_trip(kaito):
    assert Character.from_dict(kaito.to_dict()) == kaito
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_character.py -v` → FAIL.
- [ ] **Step 3: Implement `build_character` in `character.py` and the five functions in `derived.py`** as pinned in Interfaces.
- [ ] **Step 4: Run to verify they pass.** → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: level-1 character building and derived stats"`

---

### Task 5: Weapon re-skins

**Files:**
- Create: `src/isekai_dm/rules/reskins.py`
- Test: `tests/test_reskins.py`

**Interfaces:**
- Consumes: Task 1 `Srd`.
- Produces: `RESKINS: dict[str, str]` (the six pairs in Global Constraints, keys lowercase); `@dataclass(frozen=True) class WeaponRef: rules_index: str; display_name: str`; `def resolve_weapon(srd: Srd, name: str) -> WeaponRef`.

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import SrdLookupError
import pytest

@pytest.mark.parametrize("name,index,display", [
    ("Katana", "longsword", "Katana (Longsword rules)"),
    ("KATANA ", "longsword", "Katana (Longsword rules)"),
    ("kunai", "dagger", "Kunai (Dagger rules)"),
    ("Yumi", "longbow", "Yumi (Longbow rules)"),
    ("Longsword", "longsword", "Longsword"),
])
def test_resolve(srd, name, index, display):
    ref = resolve_weapon(srd, name)
    assert (ref.rules_index, ref.display_name) == (index, display)

def test_unknown_weapon(srd):
    with pytest.raises(SrdLookupError):
        resolve_weapon(srd, "Lightsaber")
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement `resolve_weapon`:** re-skin first, else the SRD equipment lookup; display names are title case.
- [ ] **Step 4: Run to verify they pass.** → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: anime weapon re-skins"`

---

### Task 6: Checks, saves and attacks with explanations

**Files:**
- Create: `src/isekai_dm/rules/resolve.py`
- Test: `tests/test_resolve.py`

**Interfaces:**
- Consumes: Task 2 `roll`, `RollMode`, `FixedRng`; Task 3 `modifier`, `proficiency_bonus`, `ABILITY_NAMES`; Task 4 `Character`, `skill_bonus`; Task 5 `resolve_weapon`.
- Produces: `@dataclass(frozen=True) class CheckResult: kind: str  # "check" | "save"; ability: str; skill: str | None; dc: int; roll: RollResult; bonus: int; total: int; success: bool; parts: tuple[tuple[str, int], ...]`;
  `def ability_check(srd, ch, ability: str, *, dc: int, rng, skill: str | None = None, mode=RollMode.NORMAL) -> CheckResult`;
  `def saving_throw(ch, ability: str, *, dc: int, rng, mode=RollMode.NORMAL) -> CheckResult`;
  `@dataclass(frozen=True) class AttackResult: weapon: WeaponRef; roll: RollResult; attack_bonus: int; target_ac: int; hit: bool; critical: bool; damage: int; damage_roll: RollResult | None; damage_type: str; parts: tuple[tuple[str, int], ...]`;
  `def weapon_attack(srd, ch, weapon: str, *, target_ac: int, rng, mode=RollMode.NORMAL, two_handed: bool = False) -> AttackResult`.
- Rules pinned here: `parts` lists each bonus in order with plain labels, e.g. `(("Dexterity", 3), ("Proficiency", 2))`. Attack ability: Dexterity for weapons in the `ranged-weapons` category; the higher of Strength and Dexterity for `finesse`; otherwise Strength. Proficient if the class proficiencies contain `simple-weapons` or `martial-weapons` matching the weapon's category, or the weapon's index plus `s` (`longswords`). `two_handed=True` uses `two_handed_damage` for versatile weapons. Natural 20 on an attack: hit and critical, one extra set of damage dice; natural 1: miss. Damage never goes below 0. Checks and saves have no automatic success or failure.

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.rules.resolve import ability_check, saving_throw, weapon_attack
from isekai_dm.rules.dice import FixedRng, RollMode

def test_dex_save_success(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([13]))
    assert (r.total, r.success, r.parts) == (18, True, (("Dexterity", 3), ("Proficiency", 2)))

def test_natural_20_save_is_not_automatic(kaito):
    assert saving_throw(kaito, "str", dc=25, rng=FixedRng([20])).success is False

def test_stealth_check_uses_skill(srd, kaito):
    r = ability_check(srd, kaito, "dex", skill="stealth", dc=15, rng=FixedRng([9]))
    assert (r.total, r.success) == (14, False)

def test_kunai_finesse_attack(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([14, 3]))
    assert (a.attack_bonus, a.hit, a.critical, a.damage, a.damage_type) == (5, True, False, 6, "piercing")

def test_katana_uses_strength(srd, kaito):
    assert weapon_attack(srd, kaito, "Katana", target_ac=10, rng=FixedRng([10, 5])).attack_bonus == 2

def test_critical_doubles_dice(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=30, rng=FixedRng([20, 2, 4]))
    assert (a.hit, a.critical, a.damage) == (True, True, 9)

def test_natural_1_always_misses(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=2, rng=FixedRng([1]))
    assert (a.hit, a.damage, a.damage_roll) == (False, 0, None)

def test_disadvantage_on_attack(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([18, 6]), mode=RollMode.DISADVANTAGE)
    assert a.hit is False
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement the three functions in `resolve.py`.**
- [ ] **Step 4: Run to verify they pass.** → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: checks, saves and weapon attacks"`

---

### Task 7: The Status screen and teaching explanations

**Files:**
- Create: `src/isekai_dm/present/__init__.py`, `src/isekai_dm/present/status.py`, `src/isekai_dm/present/explain.py`
- Test: `tests/test_present.py`

**Interfaces:**
- Consumes: Tasks 4–6.
- Produces: `def status_lines(srd, ch) -> list[str]`; `def render_status(srd, ch) -> str` (the lines in a box); `def explain_save(ch, r: CheckResult, class_name: str) -> str`; `def explain_attack(a: AttackResult) -> str`.
- Formats pinned here. Ability cell: `f"{ABBR} {score:>2} ({mod:+d})"` followed by `" ★"` for a proficient save or two spaces otherwise; cells joined with two spaces, three per line, right-stripped. Box: inner width = longest line + 2; top `"┌" + ("─ STATUS ─ {name} · Lv {level} {Class} ").ljust(inner, "─") + "┐"`; each line `"│ " + line.ljust(longest) + " │"`; bottom `"└" + "─" * inner + "┘"`. Whole message under 2,000 characters (Discord's limit).

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.present.status import status_lines, render_status
from isekai_dm.present.explain import explain_save, explain_attack
from isekai_dm.rules.resolve import saving_throw, weapon_attack
from isekai_dm.rules.dice import FixedRng

def test_status_lines(srd, kaito):
    assert status_lines(srd, kaito) == [
        "STR 10 (+0)    DEX 16 (+3) ★  CON 15 (+2)",
        "INT 13 (+1) ★  WIS 13 (+1)    CHA  8 (-1)",
        "HP 10/10   AC 14   Prof +2   Speed 30 ft",
        "Saves: DEX +5 ★  INT +3 ★",
        "Weapons: Katana (Longsword rules), Kunai (Dagger rules)",
    ]

def test_render_status_box(srd, kaito):
    lines = render_status(srd, kaito).splitlines()
    assert lines[0].startswith("┌─ STATUS ─ Kaito · Lv 1 Rogue ") and lines[0].endswith("┐")
    assert lines[-1].startswith("└") and len({len(l) for l in lines}) == 1
    assert len(render_status(srd, kaito)) < 2000

def test_explain_save(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([13]))
    assert explain_save(kaito, r, "Rogue") == (
        "📘 Your Dex save is +5: Dexterity +3, plus +2 proficiency (Rogue).\n"
        "→ 13 + 5 = 18 vs DC 12. Success!")

def test_explain_attack_critical(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=30, rng=FixedRng([20, 2, 4]))
    assert explain_attack(a) == "→ Kunai (Dagger rules): natural 20! Critical hit for 9 piercing damage."
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement `status.py` and `explain.py`.** Other explanation branches follow the same pattern: miss `"→ {weapon}: {d20} + {bonus} = {total} vs AC {ac}. Miss."`, hit `"→ {weapon}: {d20} + {bonus} = {total} vs AC {ac}. Hit for {damage} {type} damage."`, natural 1 `"→ {weapon}: natural 1. Miss."`, failed save ends `"Failure."`; a save without proficiency omits the `plus … proficiency` clause.
- [ ] **Step 4: Run to verify they pass.** → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: Status screen and teaching explanations"`

---

### Task 8: CLI demo

**Files:**
- Create: `src/isekai_dm/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `def main(argv: list[str] | None = None) -> int`; subcommand `demo --seed INT` (default seed 7) builds the Task 4 Kaito, prints the Status screen, a Dex save against DC 12 with its explanation, and a Kunai attack against AC 13 with its explanation, using `random.Random(seed)`.

- [ ] **Step 1: Write the failing test**

```python
from isekai_dm.cli import main

def test_demo_is_reproducible(capsys):
    assert main(["demo", "--seed", "7"]) == 0
    first = capsys.readouterr().out
    main(["demo", "--seed", "7"])
    assert capsys.readouterr().out == first
    assert "STATUS ─ Kaito · Lv 1 Rogue" in first and "📘 Your Dex save is +5" in first and "Kunai (Dagger rules)" in first
```

- [ ] **Step 2: Run to verify it fails.** → FAIL.
- [ ] **Step 3: Implement `main` with `argparse`.**
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; `pip install -e . && isekai-dm demo` prints the three blocks. Take the screenshots from the checklist.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: CLI demo of the rules core"`
