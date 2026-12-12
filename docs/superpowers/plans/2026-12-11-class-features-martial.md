# Class Features, Part 1 (Phase 1, Plan 2c-1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Characters of the six martial and half-caster classes (Barbarian, Fighter, Monk, Rogue, Paladin, Ranger) level up from 1 to 3 with their choices and resources, and Barbarians, Fighters and Rogues use their level 1–3 features in a fight, along with Fighting Styles and Weapon Mastery.

**Architecture:** `rules/features.py` holds what a character has (feature list, class choices, limited-use resources) and `rules/levelup.py` moves a character up a level. `rules/derived.py` folds features into AC, skills and speed. In combat, `Combatant` gains `features` and `effects` sets, and `combat/class_features.py` adds the per-class actions to `Encounter` (Rage, Second Wind, Cunning Action and so on). The attack pipeline gets one hook, `attack_modifiers`, which every feature that changes an attack plugs into.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE (tutorial runs levels 1–3; level cap 5 in v1; katanas are re-skins). Rules: SRD 5.2.1 class chapters, vendored as `5e-SRD-Features.json`, `5e-SRD-Subclasses.json`, `5e-SRD-Levels.json` (`class_specific`), `5e-SRD-Feats.json` (fighting-style feats) and `5e-SRD-Weapon-Mastery-Properties.json`; the equipment record's `mastery` field names each weapon's mastery.

**Next plan (2c-2):** Monk, Paladin and Ranger combat features (Martial Arts, Unarmed Strike, Focus, Deflect Attacks, Open Hand, Lay on Hands, Divine Smite, Channel Divinity, Sacred Weapon, Hunter's Mark, Hunter's Prey). This plan already gives those classes their choices, resources and derived numbers.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm classes --seed N`: a level-3 Berserker raging with Reckless Attack and Frenzy, a Champion's Action Surge, a Thief's Sneak Attack (Task 9)
- [ ] A level-up printout: Mira going from level 2 to 3, picking Champion (Task 9)
- [ ] `pytest -q` all green (end of Task 9)

## Global Constraints

- SRD 5.2.1 subclasses only: Path of the Berserker, Champion, Warrior of the Open Hand, Thief, Oath of Devotion, Hunter. A subclass is chosen at level 3.
- Levels 1–3 only in this plan. `level_up` past 3 raises `CreationError("Levels above 3 arrive with a later update.")` (levels 4–5 need Ability Score Improvements and Extra Attack).
- **HP on level-up** is the fixed value: hit die ÷ 2 + 1 + Con modifier, minimum 1 (d12 → 7, d10 → 6, d8 → 5).
- Per-level counts come from `5e-SRD-Levels.json` `class_specific` (rage_count, rage_damage_bonus, second_wind_uses, focus_points, martial_arts_die, unarmored_movement_bonus, sneak_attack, channel_divinity_charges, favored_enemies, weapon_mastery) and `spellcasting.prepared_spells`. Paladin and Ranger have no `weapon_mastery` in the data; they get **2**.
- **Choices by class level** (all others: none):
  - Barbarian 1: 2 weapon masteries. 3: subclass + 1 skill from the Barbarian list (Primal Knowledge).
  - Fighter 1: fighting style + 3 weapon masteries. 3: subclass.
  - Monk 3: subclass.
  - Rogue 1: Expertise in 2 of its proficient skills + 2 weapon masteries. 3: subclass.
  - Paladin 1: 2 weapon masteries. 2: fighting style. 3: subclass. Prepared spells at each level (via 2b's `choose_spells`/`change_prepared`).
  - Ranger 1: 2 weapon masteries. 2: fighting style + Expertise in 1 proficient skill (Deft Explorer). 3: subclass + Hunter's Prey option ("colossus-slayer" or "horde-breaker"). Prepared spells as Paladin.
- Fighting styles: the four SRD fighting-style feats — archery, defense, great-weapon-fighting, two-weapon-fighting.
- A weapon mastery is chosen by weapon (e.g. "longsword"); re-skins count as their SRD weapon (Katana → longsword). The character must be proficient with it.
- **Always-prepared spells** (don't count against the prepared limit): Ranger 1+: Hunter's Mark (Favored Enemy). Paladin 2+: Divine Smite (Paladin's Smite). Oath of Devotion 3+: Protection from Evil and Good, Shield of Faith.
- **Resources** (`resources_spent` on the Character; max from this table; a Long Rest restores everything):

  | key | class, level | max | Short Rest restores |
  |---|---|---|---|
  | rage | Barbarian 1+ | rage_count | 1 |
  | second-wind | Fighter 1+ | second_wind_uses | 1 |
  | action-surge | Fighter 2+ | 1 | all |
  | focus | Monk 2+ | focus_points | all |
  | uncanny-metabolism | Monk 2+ | 1 | none |
  | lay-on-hands | Paladin 1+ | 5 × Paladin level (HP pool) | none |
  | paladins-smite | Paladin 2+ | 1 | none |
  | channel-divinity | Paladin 3+ | channel_divinity_charges | 1 |
  | favored-enemy | Ranger 1+ | favored_enemies | none |
- "Once per turn" limits (Sneak Attack, Frenzy, Cleave, Nick, Action Surge) are per turn, including other creatures' turns, and reset when `start_turn`/`end_turn` change the turn (same pattern as 2b's one-slot-per-turn set).
- Every feature action checks everything (class, level, uses left, action economy) before spending anything; failures raise `ActionError` with a message for the player.
- Out of scope, narrated by the DM: movement, positions and range (Plan 3). That covers Push, Slow, Step of the Wind distance, Second-Story Work, jump distance, and "ally within 5 feet", which callers pass as a flag. Also out of scope: Thieves' Cant and languages, Primal Knowledge's Strength-for-skills swap, Fast Hands' Use an Object, and swapping masteries on a Long Rest.

## Review Focus

1. **Level-up with missing or wrong choices.** Examples: no subclass at 3, Expertise in a skill the Rogue lacks, a fighting style at a level that doesn't grant one, a second fighting style, a mastery for a weapon they aren't proficient with, leveling to 4. Expected: `CreationError` naming the problem, and the character is unchanged. Pinned in Task 2.
2. **Features used by the wrong class or level, or with no uses left.** Examples: Rage by a Fighter, Action Surge twice in one turn, Steady Aim after moving or at level 2, Second Wind with 0 uses. Expected: `ActionError`, nothing spent. Pinned in Tasks 5–7.
3. **Rage interactions.**
   - Casting while raging: refused.
   - Raging while concentrating: concentration ends.
   - Rage ends when the Barbarian is Incapacitated, and the B/P/S resistances it added come off (a natural resistance stays).
   - A Rage not extended ends at the end of the Barbarian's next turn.
   - Pinned in Task 6.
4. **Sneak Attack once per turn, including a reaction attack on another creature's turn.** It never applies with Disadvantage, even with an ally adjacent, or with a non-Finesse melee weapon (Katana → longsword). Pinned in Task 7.
5. **Save/load.** Characters with every new field round-trip through JSON, and saves from before this plan still load. Pinned in Task 1.

---

### Task 1: Class choices on the Character

**Files:**
- Modify: `src/isekai_dm/rules/character.py` (new fields, to_dict/from_dict)
- Create: `src/isekai_dm/rules/features.py`
- Test: `tests/test_features.py`; fixtures in `tests/conftest.py`: `goro` (Barbarian), `aria` (Paladin), `fen` (Ranger), `lin` (Monk)

**Interfaces:**
- Produces on `Character` (defaults; old saves load): `subclass: str | None = None`, `fighting_style: str | None = None`, `expertise: frozenset[str] = frozenset()` (skill indexes), `weapon_masteries: tuple[str, ...] = ()` (SRD weapon indexes), `hunters_prey: str | None = None`, `resources_spent: dict[str, int] = field(default_factory=dict)`.
- Produces in `features.py`: `FIGHTING_STYLES = ("archery", "defense", "great-weapon-fighting", "two-weapon-fighting")`; `def class_specific(srd, ch) -> dict` (the Levels row's `class_specific`, `{}` if none); `def feature_indexes(srd, ch) -> frozenset[str]` (class features at levels ≤ `ch.level` plus the subclass's features at levels ≤ `ch.level`); `def has_feature(srd, ch, index: str) -> bool`; `def mastery_count(srd, ch) -> int`; `def choose_class_options(srd, ch, *, expertise=(), weapon_masteries=(), fighting_style=None) -> Character` for the level-1 choices (raises `CreationError`); `def mastery_of(srd, weapon: str) -> str | None` (mastery index of a weapon or re-skin).
- Fixtures:
  - `goro`: Barbarian, Orc, Soldier. Scores `{"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10}`, increase `{"str": 2, "con": 1}`, class skills `["Perception", "Survival"]`, weapons `("Nodachi", "Handaxe")`, no armor. This gives Str 17, Con 15, HP 14.
  - `aria`: Paladin, Human, Acolyte. Scores `{"str": 15, "dex": 10, "con": 13, "int": 8, "wis": 12, "cha": 14}`, increase `{"wis": 1, "cha": 2}`, class skills `["Athletics", "Persuasion"]`, chain mail, shield, Katana.
  - `fen`: Ranger, Elf, Sage. Scores `{"str": 12, "dex": 15, "con": 13, "int": 10, "wis": 14, "cha": 8}`, increase `{"con": 1, "wis": 2}`, class skills `["Perception", "Stealth", "Survival"]`, leather armor, Yumi.
  - `lin`: Monk, Human, Sage. Scores `{"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12}`, increase `{"con": 1, "wis": 2}`, class skills `["Acrobatics", "Stealth"]`, no armor.

- [ ] **Step 1: Write the failing tests**

```python
def test_level_1_choices(srd, kaito):
    k = choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "shortbow"])
    assert k.expertise == frozenset({"stealth", "perception"}) and k.weapon_masteries == ("dagger", "shortbow")

def test_fighter_needs_style_and_three_masteries(srd, mira):
    with pytest.raises(CreationError, match="fighting style"):
        choose_class_options(srd, mira, weapon_masteries=["Katana", "greatsword", "longbow"])
    with pytest.raises(CreationError, match="3 weapon masteries"):
        choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana"])

def test_wrong_choices(srd, kaito, goro):
    with pytest.raises(CreationError, match="Athletics"):          # not proficient
        choose_class_options(srd, kaito, expertise=["Athletics", "Stealth"], weapon_masteries=["Kunai", "shortbow"])
    with pytest.raises(CreationError, match="fighting style"):     # Barbarians don't get one
        choose_class_options(srd, goro, fighting_style="defense", weapon_masteries=["Nodachi", "Handaxe"])
    with pytest.raises(CreationError, match="proficient"):         # Rogues aren't proficient with greatswords
        choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Nodachi", "Kunai"])

def test_mastery_of_reskin(srd):
    assert (mastery_of(srd, "Katana"), mastery_of(srd, "Nodachi"), mastery_of(srd, "kunai")) == ("sap", "graze", "nick")

def test_feature_indexes_follow_level(srd, kaito):
    assert "rogue-sneak-attack" in feature_indexes(srd, kaito)
    assert "rogue-cunning-action" not in feature_indexes(srd, kaito)
    assert "thief-fast-hands" in feature_indexes(srd, replace(kaito, level=3, subclass="thief"))

def test_round_trip_and_old_saves(srd, kaito):
    k = replace(choose_class_options(srd, kaito, expertise=["Stealth", "Perception"],
                                     weapon_masteries=["Kunai", "shortbow"]),
                level=3, subclass="thief", resources_spent={"rage": 1})
    assert Character.from_dict(json.loads(json.dumps(k.to_dict()))) == k
    old = kaito.to_dict()
    for key in ("subclass", "fighting_style", "expertise", "weapon_masteries", "hunters_prey", "resources_spent"):
        old.pop(key)
    assert Character.from_dict(old) == kaito
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_features.py -v` → FAIL (no module).
- [ ] **Step 3: Implement.** Expertise must be in `skill_proficiencies`. Mastery weapons must have a `mastery`, and `_is_proficient` from `resolve.py` must accept them. Counts and who gets what come from Global Constraints.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: class choices — expertise, weapon masteries, fighting styles"`

---

### Task 2: Leveling up to 3

**Files:**
- Create: `src/isekai_dm/rules/levelup.py`
- Modify: `src/isekai_dm/rules/spellcasting.py` (`always_prepared`), `src/isekai_dm/combat/encounter.py` (`cast` accepts always-prepared spells)
- Test: `tests/test_levelup.py`

**Interfaces:**
- Consumes: Task 1; 2b's `choose_spells`, `change_prepared`.
- Produces:
  - `def level_up(srd, ch, *, subclass=None, fighting_style=None, expertise=(), skill=None, hunters_prey=None, prepared: list[str] | None = None) -> Character`.
    - It raises `CreationError` and leaves `ch` unchanged on any error.
    - `prepared` is required for Paladins and Rangers; it's checked with `change_prepared(..., occasion="level_up")` against the new level's count.
    - A choice the new level doesn't grant is an error.
  - `def always_prepared(srd, ch) -> tuple[str, ...]` (spell indexes, per Global Constraints).
  - `def level_up_summary(srd, before, after) -> list[str]`: lines like `"Level 3 Fighter: +8 HP (28)."`, `"New: Champion — Improved Critical, Remarkable Athlete."`.

- [ ] **Step 1: Write the failing tests**

```python
def test_fighter_hp_by_level(srd, fighter1):        # fighter1 = mira after choose_class_options (Defense, 3 masteries)
    m2 = level_up(srd, fighter1)
    m3 = level_up(srd, m2, subclass="Champion")
    assert (fighter1.max_hp, m2.max_hp, m3.max_hp, m3.current_hp) == (12, 20, 28, 28) and m3.subclass == "champion"

def test_rogue_hp_by_level(srd, rogue1):
    assert level_up(srd, level_up(srd, rogue1), subclass="thief").max_hp == 24

def test_subclass_required_at_3(srd, fighter1):
    with pytest.raises(CreationError, match="subclass"):
        level_up(srd, level_up(srd, fighter1))

def test_wrong_subclass(srd, fighter1):
    with pytest.raises(CreationError, match="Champion"):
        level_up(srd, level_up(srd, fighter1), subclass="Thief")

def test_choice_not_granted(srd, fighter1):
    with pytest.raises(CreationError, match="fighting style"):
        level_up(srd, fighter1, fighting_style="archery")

def test_barbarian_primal_knowledge(srd, barbarian1):
    b3 = level_up(srd, level_up(srd, barbarian1), subclass="Path of the Berserker", skill="Nature")
    assert "nature" in b3.skill_proficiencies

def test_ranger_level_2_and_3(srd, ranger1):          # prepared Cure Wounds, Ensnaring Strike at level 1
    r2 = level_up(srd, ranger1, fighting_style="Archery", expertise=["Stealth"],
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry"])
    r3 = level_up(srd, r2, subclass="Hunter", hunters_prey="colossus-slayer",
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"])
    assert r3.expertise == frozenset({"stealth"}) and r3.hunters_prey == "colossus-slayer"
    assert "hunters-mark" in always_prepared(srd, r3)

def test_paladin_needs_prepared_list(srd, paladin1):
    with pytest.raises(CreationError, match="prepare"):
        level_up(srd, paladin1, fighting_style="Defense")

def test_devotion_spells(srd, paladin1):
    p3 = level_up(srd, level_up(srd, paladin1, fighting_style="Defense", prepared=["Bless", "Cure Wounds", "Heroism"]),
                  subclass="Oath of Devotion", prepared=["Bless", "Cure Wounds", "Heroism", "Command"])
    assert set(always_prepared(srd, p3)) == {"divine-smite", "protection-from-evil-and-good", "shield-of-faith"}

def test_no_level_4_yet(srd, fighter1):
    f3 = level_up(srd, level_up(srd, fighter1), subclass="Champion")
    with pytest.raises(CreationError, match="later update"):
        level_up(srd, f3)

def test_cast_always_prepared(srd, ranger1):
    # Hunter's Mark is not in ranger1.prepared_spells but can be cast in a fight
    ...  # build an Encounter with ranger1 first in initiative and a goblin; enc.cast(srd, "Hunter's Mark", targets=["goblin-1"]) succeeds
```

Fixtures (in this test file):
- `fighter1` = mira + `choose_class_options(fighting_style="Defense", weapon_masteries=["Katana", "greatsword", "longbow"])`.
- `rogue1` = kaito + Expertise (Stealth, Perception) + masteries (Kunai, shortbow).
- `barbarian1` = goro + masteries (Nodachi, Handaxe).
- `ranger1` = fen + masteries (Yumi, shortsword) + `choose_spells(cantrips=[], prepared=["Cure Wounds", "Ensnaring Strike"])`.
- `paladin1` = aria + masteries (Katana, javelin) + `choose_spells(cantrips=[], prepared=["Bless", "Cure Wounds"])`.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** HP per Global Constraints; `current_hp` rises by the same amount. Subclass names go through `normalize`, matched against the class's subclasses in `5e-SRD-Subclasses.json`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: level up 1-3 with subclass, style, expertise and spell choices"`

---

### Task 3: Limited-use resources and rests

**Files:**
- Modify: `src/isekai_dm/rules/features.py`, `src/isekai_dm/rules/rest.py`
- Test: `tests/test_resources.py`

**Interfaces:**
- Produces: `RESOURCES: dict[str, ResourceRule]` (the Global Constraints table), `def max_uses(srd, ch) -> dict[str, int]` (only resources the character has), `def uses_left(srd, ch) -> dict[str, int]`, `def spend(srd, ch, key: str, amount: int = 1) -> Character` (`ActionError` naming the resource when not enough is left, or when the character lacks it). Short and Long Rests restore per the table; the rest notes say what came back (`"Rage: 1 use restored."`).

- [ ] **Step 1: Write the failing tests**

```python
def test_max_uses(srd, goro, fighter3, paladin3, lin):
    assert max_uses(srd, goro) == {"rage": 2}
    assert max_uses(srd, replace(goro, level=3)) == {"rage": 3}
    assert max_uses(srd, fighter3) == {"second-wind": 2, "action-surge": 1}
    assert max_uses(srd, paladin3) == {"lay-on-hands": 15, "paladins-smite": 1, "channel-divinity": 2}
    assert max_uses(srd, lin) == {} and max_uses(srd, replace(lin, level=2)) == {"focus": 2, "uncanny-metabolism": 1}

def test_spend_and_run_out(srd, goro):
    g = spend(srd, spend(srd, goro, "rage"), "rage")
    with pytest.raises(ActionError, match="Rage"):
        spend(srd, g, "rage")
    with pytest.raises(ActionError):
        spend(srd, goro, "second-wind")

def test_lay_on_hands_pool(srd, paladin3):
    p = spend(srd, paladin3, "lay-on-hands", 12)
    assert uses_left(srd, p)["lay-on-hands"] == 3
    with pytest.raises(ActionError, match="3"):
        spend(srd, p, "lay-on-hands", 5)

def test_short_rest_restores_by_table(srd, goro, fighter3):
    g = spend(srd, spend(srd, replace(goro, level=3), "rage"), "rage")
    assert uses_left(srd, short_rest(srd, g, dice=0, rng=FixedRng([])).character)["rage"] == 2
    f = spend(srd, spend(srd, spend(srd, fighter3, "second-wind"), "second-wind"), "action-surge")
    left = uses_left(srd, short_rest(srd, f, dice=0, rng=FixedRng([])).character)
    assert left == {"second-wind": 1, "action-surge": 1}

def test_long_rest_restores_all(srd, paladin3):
    p = spend(srd, spend(srd, paladin3, "lay-on-hands", 15), "paladins-smite")
    assert long_rest(p).character.resources_spent == {}
```

`fighter3` and `paladin3` are leveled with Task 2's `level_up`, in this file's fixtures.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** `long_rest` takes no `srd` today. It clears `resources_spent` without needing one. `short_rest` already has `srd`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: class resources and what each rest restores"`

---

### Task 4: Features in the derived numbers

**Files:**
- Modify: `src/isekai_dm/rules/derived.py`, `src/isekai_dm/combat/combatant.py` (fields `features: frozenset[str]`, `effects: set[str]`), `src/isekai_dm/combat/conditions.py` (`save_context`), `src/isekai_dm/combat/encounter.py` (initiative)
- Test: `tests/test_feature_numbers.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces:
  - `armor_class` with Unarmored Defense, two kinds:
    - Barbarian, no armor: 10 + Dex + Con, Shield allowed.
    - Monk, no armor and no Shield: 10 + Dex + Wis.
    - Take the higher of that and the normal value.
  - Defense style: +1 AC while wearing armor.
  - `skill_bonus` adds Proficiency Bonus again for Expertise.
  - `def speed(srd, ch) -> int`: Monk Unarmored Movement adds `unarmored_movement_bonus` with no armor and no Shield. `from_character` uses it.
  - `from_character` sets `features = feature_indexes(srd, ch)`; monsters get `frozenset()`.
  - `save_context` gives Advantage on Dex saves with "barbarian-danger-sense" unless Incapacitated. Reason text: `"Advantage: {name}'s Danger Sense."`
  - Initiative has Advantage with "champion-remarkable-athlete".
  - `def check_advantage_reasons(srd, ch, ability: str, skill: str | None) -> list[str]` in features.py: Remarkable Athlete on Athletics. Task 6 adds Rage's Strength checks.

- [ ] **Step 1: Write the failing tests**

```python
def test_unarmored_defense(srd, goro, lin):
    assert armor_class(srd, goro) == 13                                # 10 + 1 + 2
    assert armor_class(srd, replace(goro, shield=True)) == 15
    assert armor_class(srd, lin) == 15                                 # 10 + 2 + 3 (Wis 16)
    assert armor_class(srd, replace(lin, shield=True)) == 14           # shield: no Unarmored Defense

def test_defense_style(srd, fighter1):
    assert armor_class(srd, fighter1) == 19                            # chain mail 16 + shield 2 + Defense 1

def test_expertise_doubles_proficiency(srd, rogue1):
    assert skill_bonus(srd, rogue1, "stealth") == 7                    # Dex +3, PB 2 twice

def test_monk_speed(srd, lin):
    assert (speed(srd, lin), speed(srd, replace(lin, level=2))) == (30, 40)

def test_danger_sense(srd, goro):
    c = from_character(srd, replace(goro, level=2))
    assert save_context(c, "dex").mode is RollMode.ADVANTAGE
    add_condition(c, "incapacitated")
    assert save_context(c, "dex").mode is RollMode.NORMAL

def test_remarkable_athlete(srd, fighter3_champion, goro):
    assert check_advantage_reasons(srd, fighter3_champion, "str", "athletics")
    # initiative: with FixedRng [4, 15] the champion keeps 15 (Advantage), the goblin rolls the next value
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: unarmored defense, expertise, monk speed, danger sense, remarkable athlete"`

---

### Task 5: Fighter in a fight — Second Wind, Action Surge, Improved Critical, Tactical Mind, Archery, Great Weapon Fighting

**Files:**
- Create: `src/isekai_dm/combat/class_features.py` (attack hook + per-class actions, mixed into `Encounter`)
- Modify: `src/isekai_dm/rules/resolve.py` (`weapon_attack` params), `src/isekai_dm/combat/attack.py`, `src/isekai_dm/combat/encounter.py`
- Test: `tests/test_fighter_features.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - In `weapon_attack`, new keyword parameters:
    - `crit_on: int = 20`: a natural roll ≥ `crit_on` is a hit and a Critical Hit.
    - `great_weapon: bool = False`: damage dice showing 1 or 2 count as 3.
    - `add_ability_to_damage: bool = True`: when False, only a negative modifier is added.
    - `extra_damage: tuple[tuple[str, str], ...] = ()`: (label, dice) pairs. Each is rolled and doubled on a crit, and `AttackResult.extra` lists `(label, total, damage_type)`.
  - In `class_features.py`, `@dataclass(frozen=True) class AttackMods` with fields:
    - `extra_parts: tuple[tuple[str, int], ...]`
    - `crit_on: int`
    - `great_weapon: bool`
    - `advantage: tuple[str, ...]`
    - `extra_damage: tuple[tuple[str, str], ...]`
    - `flat_damage: tuple[tuple[str, int], ...]`
    - `notes: tuple[str, ...]`
  - `def attack_modifiers(enc, srd, attacker, target, weapon, *, ranged: bool, two_handed: bool) -> AttackMods`. This is the one hook every feature uses. `character_attack` applies it.
  - Fighter's parts: Improved Critical → `crit_on=19`; Archery → `("Archery", 2)` on ranged weapons; Great Weapon Fighting → `great_weapon` on melee attacks that are two-handed (or versatile with `two_handed=True`).
  - `Encounter.second_wind() -> str`: Bonus Action, spends `second-wind`, heals 1d10 + Fighter level. Copy: `"💨 Mira uses Second Wind and regains 10 HP. (1 use left)"`.
  - `Encounter.action_surge() -> str`: spends `action-surge`, sets the Action back to available, once per turn. Copy: `"⚡ Mira surges and takes another action!"`.
  - `Encounter.attack(..., two_handed: bool = False)` passes through to the weapon roll.
  - `def tactical_mind(srd, ch, failed: CheckResult, rng) -> tuple[CheckResult, Character]` in `features.py`. On a failed check with a Second Wind use left, it adds 1d10 as a part `("Tactical Mind", n)`. The use is spent only if the check now succeeds. `ActionError` if the check didn't fail or no uses are left.

- [ ] **Step 1: Write the failing tests**

```python
def test_second_wind(srd, fighter_fight):            # Mira level 3 Champion, 10/28 HP, goes first; rng after init: [7]
    enc, mira, gob = fighter_fight([7], hp=10)
    assert enc.second_wind() == "💨 Mira uses Second Wind and regains 10 HP. (1 use left)"   # 1d10=7 + Fighter level 3
    assert mira.hp == 20 and not enc.turns["Mira"].bonus_action

def test_second_wind_needs_uses_and_bonus_action(srd, fighter_fight):
    enc, mira, _ = fighter_fight([5, 5])
    enc.second_wind()
    with pytest.raises(ActionError, match="bonus action"):
        enc.second_wind()

def test_action_surge_once_per_turn(srd, fighter_fight):
    enc, mira, gob = fighter_fight([2, 2])           # two misses
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    enc.action_surge()
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    with pytest.raises(ActionError):
        enc.action_surge()

def test_improved_critical_on_19(srd, fighter_fight):
    enc, _, _ = fighter_fight([19, 4, 4])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.critical and a.damage.taken == 11       # 2d8 = 8, Str +3

def test_great_weapon_fighting(srd, fighter_fight_gwf):    # Mira with Great Weapon Fighting and a Nodachi
    enc, _, _ = fighter_fight_gwf([15, 1, 2])
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.damage.taken == 9                       # 1 and 2 count as 3: 3 + 3 + 3

def test_archery(srd, fighter_fight_archery):
    enc, _, _ = fighter_fight_archery([10, 3])
    a = enc.attack(srd, "goblin-1", "Longbow", within_5ft=False, ranged=True)
    assert a.attack_bonus == 5                       # Dex +1, PB 2, Archery 2

def test_tactical_mind(srd, fighter3):
    failed = ability_check(srd, fighter3, "str", skill="athletics", dc=15, rng=FixedRng([5]))
    result, after = tactical_mind(srd, fighter3, failed, FixedRng([8]))
    assert result.success and uses_left(srd, after)["second-wind"] == 1
    still_failed, unchanged = tactical_mind(srd, fighter3, ability_check(srd, fighter3, "str", skill="athletics",
                                                                         dc=30, rng=FixedRng([5])), FixedRng([8]))
    assert not still_failed.success and unchanged == fighter3
```

Fighter fixtures:
- They build Mira at level 3 (Champion) with the given style and weapons.
- She goes first: `FixedRng([20, 1, ...])`, using the same `_encounter` helper pattern as `tests/test_casting.py`.
- Each test's numbers follow from her scores: Str 17, PB 2.
- The Archery fixture gives her a Longbow. Write the exact attack bonus in the test.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** Use the once-per-turn set for Action Surge, per Global Constraints.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: fighter features and fighting styles in combat"`

---

### Task 6: Barbarian in a fight — Rage, Reckless Attack, Frenzy

**Files:**
- Modify: `src/isekai_dm/combat/class_features.py`, `src/isekai_dm/combat/encounter.py`, `src/isekai_dm/combat/conditions.py`, `src/isekai_dm/rules/features.py` (`check_advantage_reasons`)
- Test: `tests/test_barbarian_features.py`

**Interfaces:**
- Consumes: Task 5's hook.
- Produces:
  - `Encounter.rage() -> list[str]`:
    - A Bonus Action that spends `rage`. Refused in Heavy armor, while already raging, and for a non-Barbarian.
    - It adds Resistance to bludgeoning, piercing and slashing, but only the types not already resisted; `self.rage_added[cid]` remembers them.
    - It sets `effects` "rage" and ends any concentration (with a note).
    - Copy: `"🔥 Goro enters a Rage! (2 left)"`.
  - `Encounter.extend_rage() -> str`: a Bonus Action.
  - `Encounter.end_rage(cid, reason) -> list[str]`: removes the added resistances and "rage". Copy: `"Goro's Rage ends."`.
  - While raging:
    - Strength weapon attacks add `rage_damage_bonus` as a flat part `("Rage", n)` on a hit.
    - Strength saves and checks have Advantage (`save_context` reason `"Advantage: {name} is raging."`).
    - `cast` raises `SpellError("You can't cast spells while raging.")`.
  - Duration:
    - At the end of the Barbarian's turn the Rage continues only if it was started or extended that turn. An attack roll against an enemy extends it, and so does forcing a save (a Topple in Task 8) or `extend_rage()`. Otherwise it ends.
    - It also ends when the Barbarian is Incapacitated, checked at every `start_turn` and after damage.
  - `Encounter.attack(..., reckless: bool = False)`:
    - Allowed for "barbarian-reckless-attack" on the first attack roll of the turn only.
    - It gives Advantage on that attack and later Strength attacks until the start of the Barbarian's next turn.
    - Attack rolls against them have Advantage meanwhile: effect "reckless", with `attack_context` reason `"Advantage: {name} is attacking recklessly."`.
  - Frenzy ("berserker-frenzy"): while raging and reckless, the first creature hit on the turn with a Strength attack takes extra `rage_damage_bonus`d6 of the weapon's type, once per turn.

- [ ] **Step 1: Write the failing tests** (`barb_fight(after, level=3)`: Goro, Path of the Berserker, Nodachi, goes first against two Goblin Warriors)

```python
def test_rage_spends_and_resists(srd, barb_fight):
    enc, goro, _ = barb_fight([])
    assert enc.rage()[0] == "🔥 Goro enters a Rage! (2 left)"
    assert {"bludgeoning", "piercing", "slashing"} <= goro.resistances and "rage" in goro.effects

def test_rage_damage_on_strength_hits(srd, barb_fight):
    enc, _, _ = barb_fight([15, 3, 4])
    enc.rage()
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.damage.taken == 12                         # 2d6 = 7, Str +3, Rage +2

def test_no_spells_and_concentration_ends(srd, barb_fight):
    ...  # give the combatant a concentration entry in enc.concentration; enc.rage() ends it with a note;
         # enc.cast(...) raises SpellError("You can't cast spells while raging.")

def test_rage_lapses_without_attack(srd, barb_fight):
    enc, goro, gobs = barb_fight([])
    enc.rage()
    next_turn_of(enc, "Goro")                           # Goro's turn passes with no attack
    enc.end_turn()
    assert "rage" not in goro.effects and "slashing" not in goro.resistances

def test_rage_kept_by_attacking(srd, barb_fight):
    ...  # rage, end turn, next Goro turn: attack (rolls given), end turn → still raging

def test_natural_resistance_survives_rage_end(srd, barb_fight):
    enc, goro, _ = barb_fight([])
    goro.resistances = frozenset({"slashing"})
    enc.rage()
    enc.end_rage("Goro", "test")
    assert goro.resistances == frozenset({"slashing"})

def test_incapacitated_ends_rage(srd, barb_fight):
    ...  # rage, add_condition(goro, "stunned"), end_turn/start_turn → rage gone, note "Goro's Rage ends."

def test_rage_refused_in_heavy_armor_and_for_fighter(srd, barb_fight, fighter_fight):
    ...  # Goro with armor="chain-mail" → ActionError("…Heavy armor…"), bonus action unspent;
         # Mira (Fighter) → ActionError, nothing spent

def test_reckless_gives_advantage_both_ways(srd, barb_fight):
    enc, goro, _ = barb_fight([3, 15, 4, 4])            # advantage: 3 and 15 → keeps 15
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert a.roll.mode is RollMode.ADVANTAGE and "reckless" in goro.effects
    assert attack_context(enc.combatants["goblin-1"], goro, within_5ft=True, ranged=False).mode is RollMode.ADVANTAGE

def test_reckless_only_on_first_attack(srd, barb_fight):
    ...  # attack, action_surge not available to a Barbarian → use enc.turns reset helper;
         # a second attack with reckless=True in the same turn raises ActionError

def test_frenzy_once_per_turn(srd, barb_fight):
    enc, _, _ = barb_fight([3, 15, 3, 4, 5, 6])          # hit: 2d6=7, Frenzy 2d6=11, Str 3, Rage 2
    enc.rage()
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert ("Frenzy", 11, "slashing") in a.extra or any("Frenzy" in n for n in a.notes)
```

Write the `...` tests out fully, with FixedRng values worked out from Goro's numbers: Str 17 (+3), PB 2, Nodachi 2d6 slashing, Goblin Warrior AC 15 and 10 HP.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** Combatant `resistances` is a frozenset, so replace it rather than mutating it.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: rage, reckless attack and frenzy"`

---

### Task 7: Rogue in a fight — Sneak Attack, Cunning Action, Steady Aim, Fast Hands

**Files:**
- Modify: `src/isekai_dm/combat/class_features.py`, `src/isekai_dm/combat/encounter.py` (`TurnState.moved: bool = False`; `dash/disengage/hide(..., bonus: bool = False)`)
- Test: `tests/test_rogue_features.py`

**Interfaces:**
- Consumes: Task 5's hook.
- Produces:
  - `Encounter.attack(..., ally_adjacent: bool = False)`.
  - Sneak Attack ("rogue-sneak-attack"):
    - Once per turn, on a hit with a Finesse or ranged weapon.
    - Needs the attack roll's mode to be ADVANTAGE, or `ally_adjacent` with a mode that isn't DISADVANTAGE.
    - Extra damage is `sneak_attack.dice_count`d`dice_value`, doubled on a crit, labelled "Sneak Attack".
  - Cunning Action ("rogue-cunning-action"): `dash(bonus=True)`, `disengage(bonus=True)` and `hide(srd, concealed=..., bonus=True)` use the Bonus Action.
  - `Encounter.steady_aim() -> str`:
    - "rogue-steady-aim", Bonus Action, refused if `turns[cid].moved`.
    - Sets movement to 0 and effect "steady-aim": Advantage on the next attack this turn, consumed by it, cleared at end of turn.
    - Copy: `"🎯 Kaito takes Steady Aim."`.
  - `Encounter.fast_hands(srd, dc: int) -> CheckResult`: "thief-fast-hands", a Bonus Action Dexterity (Sleight of Hand) check.

- [ ] **Step 1: Write the failing tests** (`rogue_fight(after, level=3)`: Kaito, Thief, Kunai and Katana, goes first against two Goblin Warriors)

```python
def test_sneak_attack_with_advantage(srd, rogue_fight):
    enc, kaito, gobs = rogue_fight([2, 14, 3, 4, 2])     # steady aim → adv 2/14 keeps 14; dagger 1d4=3; 2d6=4+2
    enc.steady_aim()
    a = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert ("Sneak Attack", 6, "piercing") in a.extra and gobs[0].dead         # 3 + 3 + 6 = 12

def test_sneak_attack_with_ally_adjacent(srd, rogue_fight):
    ...  # normal roll 14, ally_adjacent=True → Sneak Attack applies

def test_no_sneak_attack_with_disadvantage(srd, rogue_fight):
    ...  # kaito Poisoned (Disadvantage), ally_adjacent=True, hit on the lower die → no Sneak Attack

def test_no_sneak_attack_with_katana(srd, rogue_fight):
    ...  # Katana (longsword, not Finesse) with ally_adjacent → no Sneak Attack

def test_sneak_attack_once_per_turn_including_reactions(srd, rogue_fight):
    ...  # Kaito sneak attacks on his turn; then on the goblin's turn he makes a reaction attack
         # (enc.attack(..., attacker_id="Kaito", reaction=True)) with ally_adjacent → Sneak Attack applies again
         # (new turn); a second reaction in the same turn is refused by the Reaction rule

def test_cunning_action(srd, rogue_fight):
    enc, kaito, _ = rogue_fight([])
    enc.disengage(bonus=True)
    assert enc.turns["Kaito"].action and not enc.turns["Kaito"].bonus_action

def test_cunning_action_needs_level_2(srd, rogue_fight):
    enc, _, _ = rogue_fight([], level=1)
    with pytest.raises(ActionError, match="Cunning Action"):
        enc.dash(bonus=True)

def test_steady_aim_after_moving_refused(srd, rogue_fight):
    enc, kaito, _ = rogue_fight([])
    enc.turns["Kaito"].moved = True
    with pytest.raises(ActionError, match="moved"):
        enc.steady_aim()
    assert enc.turns["Kaito"].bonus_action
```

The reaction-attack test needs `Encounter.attack(..., attacker_id: str | None = None, reaction: bool = False)`. A reaction attack spends the attacker's Reaction and is allowed off-turn; add it here, used for Opportunity Attacks. Write every `...` test with concrete FixedRng values: Kaito Dex 16 (+3), PB 2, dagger 1d4 piercing, Sneak Attack 2d6 at level 3.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: sneak attack, cunning action, steady aim, fast hands"`

---

### Task 8: Weapon Mastery, the Light property and Two-Weapon Fighting

**Files:**
- Modify: `src/isekai_dm/combat/class_features.py`, `src/isekai_dm/combat/encounter.py`, `src/isekai_dm/combat/conditions.py`
- Test: `tests/test_weapon_mastery.py`

**Interfaces:**
- Consumes: Tasks 1, 5.
- Produces: masteries apply when the attacker's character has the weapon's mastery in `weapon_masteries`:
  - **Sap** (on a hit): the target has Disadvantage on its next attack roll before the start of the attacker's next turn. Note: `"Sap: Goblin Warrior has Disadvantage on its next attack."`
  - **Vex** (on a hit that deals damage): the attacker has Advantage on its next attack against that target before the end of its next turn.
  - **Topple** (on a hit): the target makes a Con save, DC = 8 + the attack's ability modifier + PB, or becomes Prone. Note: `"Topple: Goblin Warrior saves 9 vs DC 13 and falls Prone."`
  - **Graze** (on a miss): the target takes damage equal to the attack's ability modifier (if positive), of the weapon's type.
  - **Push / Slow** (on a hit): a note only (movement is Plan 3).
  - **Cleave**: `Encounter.cleave(srd, target_id, weapon) -> CombatAttack`, once per turn, after a hit with that Cleave weapon this turn, against a different creature. Damage adds no positive ability modifier.
  - **Light property**: `Encounter.offhand_attack(srd, target_id, weapon) -> CombatAttack`.
    - It's a Bonus Action that needs an earlier attack this turn with a different Light weapon.
    - Damage adds no positive ability modifier unless the attacker has Two-Weapon Fighting.
    - With **Nick** on either weapon, it's part of the Attack action instead (no Bonus Action), once per turn.
  - A Topple save counts as "forcing a save" for keeping a Rage (Task 6).

- [ ] **Step 1: Write the failing tests** (use Mira level 1 with masteries Katana (sap), greatsword (graze), longbow (slow); Kaito with Kunai (nick) and shortsword (vex); Goro with Handaxe (vex) and Nodachi (graze); and a topple weapon — give a fixture the warhammer or quarterstaff (topple) via `replace(..., weapons=…, weapon_masteries=…)`)

```python
def test_sap(srd, ...): ...      # hit → goblin's next attack has Disadvantage (attack_context reason mentions Sap); cleared at attacker's next turn start
def test_vex(srd, ...): ...      # hit with damage → next attack vs same target has Advantage; not vs another target
def test_topple(srd, ...): ...   # hit; Con save roll fails → Prone; succeeds → not Prone; DC = 8 + Str + PB in the note
def test_graze(srd, ...): ...    # miss with Nodachi → goblin takes 3 slashing (Str +3)
def test_no_mastery_without_choice(srd, ...): ...  # Kaito with Katana (sap) but no longsword mastery → no Sap
def test_cleave_once_per_turn(srd, ...): ...       # greataxe/halberd (cleave): hit, cleave second goblin, second cleave refused
def test_offhand_needs_light_and_bonus_action(srd, ...): ...  # Kunai then shortsword offhand: bonus action spent; damage has no +Dex
def test_nick_offhand_is_free(srd, ...): ...       # with dagger (nick) mastery: offhand doesn't spend the Bonus Action
def test_two_weapon_fighting_adds_modifier(srd, ...): ...
```

Write each test fully, with concrete FixedRng values, before implementing. Each comment above says what it asserts. Check the mastery of every weapon you use with `mastery_of` (e.g. greataxe → cleave, warhammer → push, quarterstaff → topple).

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** Sap and Vex marks live in the Encounter (`self.saps: dict[target_id, attacker_id]`, `self.vexes: set[tuple[attacker_id, target_id]]`) and are cleared on the turn changes named above.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: weapon mastery, light weapons and two-weapon fighting"`

---

### Task 9: Explanations and the classes demo

**Files:**
- Modify: `src/isekai_dm/cli.py` (`classes --seed INT`), `src/isekai_dm/present/combat_explain.py` (`explain_attack_line`)
- Test: `tests/test_cli.py`, `tests/test_class_explain.py`

**Interfaces:**
- Produces: `def explain_attack_line(a: CombatAttack, names: dict[str, str], target_ac: int) -> str`, the attack line used by both demos. It prints:
  - `"→ 15 + 5 = 20 vs AC 15. Hit!"` (with `"Critical hit!"` / `"Miss."` as needed).
  - Then one line per extra damage: `"   + Sneak Attack 2d6: 6 piercing"`.
  - Then the notes.
- The `classes` demo:
  - Level up Goro (Berserker), Mira (Champion) and Kaito (Thief) from 1 to 3, printing each `level_up_summary`.
  - They fight four Goblin Warriors:
    - Goro rages on round 1 and always attacks recklessly.
    - Mira uses Action Surge on round 1 and Second Wind when below half HP.
    - Kaito uses Steady Aim when he hasn't moved and passes `ally_adjacent=True` when Goro or Mira is up.
  - Reproducible with `--seed`. Pick a default seed whose output shows Rage, Frenzy, Action Surge, Sneak Attack and a party win. Check seeds 1–100 run without errors.

- [ ] **Step 1: Write the failing tests:** one per pinned string, plus `test_classes_demo_is_reproducible` (same seed → same output; output contains "🔥", "⚡" and "Sneak Attack").
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; `isekai-dm classes` runs. Take the screenshots.
- [ ] **Step 5: Commit.** `git commit -m "feat: class feature explanations and classes demo"`
