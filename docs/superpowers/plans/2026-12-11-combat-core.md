# Combat Core (Phase 1, Plan 2a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the rules core into a working fight: combatants built from characters and SRD monsters, damage with resistance and temporary HP, healing, death saves, the 15 conditions, initiative, the turn's action economy, the core actions, rests, and plain-language reasons for every advantage, disadvantage and outcome.

**Architecture:** A new `isekai_dm.combat` package on top of `isekai_dm.rules`. A `Combatant` is the mutable in-fight state of one creature (party character or monster), built from a `Character` or an SRD monster record and written back to the `Character` after the fight. Pure functions apply damage, conditions and actions to combatants and return reports that carry `reasons`/`notes` in plain words, which later become teaching tips. Positions, line of sight and cover arrive in Plan 3; functions here take them as arguments (`within_5ft`, `ranged`, `concealed`).

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE (sections Play, Progression and the shared world, Tournament arc). Rules source: SRD 5.2.1 "Playing the Game" and "Rules Glossary" chapters (https://rules.omnisgm.com/en/dnd/srd-5.2/), and the condition texts in `srd/data/5e-SRD-Conditions.json`.

## Portfolio screenshot checklist (capture during the build)

- [ ] `pytest -q` with every test passing (end of Task 7)
- [ ] `isekai-dm fight` output: initiative order, a few rounds, a death save (Task 7)
- [ ] The PR on GitHub with its description and green checks

## Plan 2 split

Plan 2 is split into three plans that each ship working software: **2a combat core (this plan)**, **2b spellcasting** (slots, spell attacks and saves, concentration, known and prepared spells), **2c class features and subclasses, levels 1–3, all 12 classes** (uses 2a and 2b). Plan 3 (battle board) supplies positions and line of sight to the functions here.

## Global Constraints

- Everything numeric is computed here, never by the AI. Every function that rolls takes `rng`.
- Death and dying (SRD 5.2.1): a character at 0 HP falls Unconscious and makes a death saving throw at the start of each turn: d20, 10 or higher succeeds, 9 or lower fails, no modifier; three successes → Stable, three failures → dead; natural 1 = two failures; natural 20 = regain 1 HP; any damage at 0 HP = one failure, a Critical Hit = two; regaining any HP ends Unconscious and resets both counters.
- Massive damage: if damage remaining after reaching 0 HP is at least the character's HP maximum, the character dies.
- Monsters die the instant they drop to 0 HP.
- **Tutorial characters (`protected=True`) never make death saves and never die:** at 0 HP they become Unconscious and Stable, and massive damage does not kill them. (Spec: "During the tutorial there are no death saving throws: a character at 0 HP is knocked out.")
- **Non-lethal fights (`nonlethal=True`, used by the tournament and knockout duels):** damage that would drop a creature to 0 HP leaves it at 1 HP and Unconscious instead (SRD "Knocking Out"). Spec: "Losing is safe: a tournament loss knocks a character out of the bracket, never kills them."
- Damage order: bonuses/penalties, then Resistance (halve, round down), then Vulnerability (double); several instances of the same one count once; Immunity makes it 0; then Temporary HP absorb first, the rest comes off HP.
- Temporary HP do not stack: keep the higher of the current and new pool. They do not end Unconscious.
- Exhaustion: levels 1–6; every D20 Test (attack rolls, ability checks, saving throws) is reduced by 2 × level; Speed reduced by 5 × level feet; level 6 = death; a Long Rest removes 1 level.
- Initiative: d20 + Dexterity modifier; surprised or Incapacitated → Disadvantage; Invisible → Advantage. Ties: higher initiative bonus, then party before enemies, then name (Claude's ruling standing in for "the GM decides").
- Short Rest: spend Hit Point Dice, each heals the die roll + Constitution modifier (minimum 0 per die). Long Rest: all HP and all spent Hit Point Dice restored, 1 Exhaustion level removed, Temporary HP end.
- Unknown names from the AI (conditions, actions, monster attacks) raise `SrdLookupError` with suggestions, never a bare `KeyError`.
- Monster attack riders other than damage (a condition, a push, a speed change) are **not** automated here: they are returned as text in `riders` for the DM to request through `add_condition` etc. Automating them is Plan 2c/6 scope.

## Review Focus

1. **Odd amounts from the AI:** damage of 0 or a negative number, healing beyond max HP, healing or damaging a dead creature. Expected: no negative HP, healing capped at max, a dead creature stays dead and unchanged. Pinned in Task 3.
2. **A condition the creature is immune to** (Poisoned on a Skeleton). Expected: not applied, with a note saying why. Pinned in Task 4.
3. **A tutorial character hit by massive damage, or a tournament knockout at exactly 0.** Expected: Unconscious and alive (tutorial: Stable at 0 HP; non-lethal: 1 HP), never dead. Pinned in Task 3.
4. **Temporary HP on an unconscious character.** Expected: the pool is set, but the character stays Unconscious at 0 HP. Pinned in Task 3.
5. **Acting out of turn or twice** (a second Action, a Reaction already spent, an Incapacitated creature acting). Expected: refused with an `ActionError` whose message a player can read. Pinned in Task 6.

---

### Task 1: Persistent HP state on the Character, and rests

**Files:**
- Modify: `src/isekai_dm/rules/character.py` (add fields with defaults)
- Create: `src/isekai_dm/rules/rest.py`
- Test: `tests/test_rest.py`

**Interfaces:**
- Produces on `Character` (appended after `gift_id`, all with defaults so old `to_dict` data still loads): `temp_hp: int = 0`, `hit_dice_spent: int = 0`, `exhaustion: int = 0`, `dead: bool = False`. `from_dict` must accept dicts missing these keys.
- Produces in `rest.py`: `@dataclass(frozen=True) class RestResult: character: Character; healed: int; rolls: tuple[int, ...]; notes: tuple[str, ...]`; `def short_rest(srd, ch: Character, dice: int, rng) -> RestResult` (spends up to `dice` unspent Hit Point Dice; hit dice available = level − spent); `def long_rest(ch: Character) -> RestResult`. Both return a new `Character` (`dataclasses.replace`), never mutate. A dead character raises `ValueError("…is dead…")`.

- [ ] **Step 1: Write the failing tests**

```python
from dataclasses import replace
from isekai_dm.rules.character import Character
from isekai_dm.rules.rest import short_rest, long_rest
from isekai_dm.rules.dice import FixedRng

def test_old_saved_characters_still_load(kaito):
    d = kaito.to_dict()
    for k in ("temp_hp", "hit_dice_spent", "exhaustion", "dead"):
        d.pop(k)
    assert Character.from_dict(d) == kaito

def test_short_rest_spends_hit_dice(srd, kaito):
    hurt = replace(kaito, current_hp=3)
    r = short_rest(srd, hurt, dice=1, rng=FixedRng([5]))      # d8 5 + Con 2
    assert (r.character.current_hp, r.character.hit_dice_spent, r.healed, r.rolls) == (10, 1, 7, (5,))

def test_short_rest_caps_at_max_and_available_dice(srd, kaito):
    hurt = replace(kaito, current_hp=1)
    r = short_rest(srd, hurt, dice=3, rng=FixedRng([8]))      # level 1: only one die available
    assert (r.character.current_hp, r.character.hit_dice_spent) == (10, 1)

def test_long_rest_restores_everything(kaito):
    worn = replace(kaito, current_hp=2, temp_hp=5, hit_dice_spent=1, exhaustion=2)
    c = long_rest(worn).character
    assert (c.current_hp, c.temp_hp, c.hit_dice_spent, c.exhaustion) == (10, 0, 0, 1)
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_rest.py -v` → FAIL.
- [ ] **Step 3: Implement** the fields (with `from_dict` defaults) and `rest.py`. Hit die size comes from `srd.cls(ch.class_index)["hit_die"]`.
- [ ] **Step 4: Run to verify they pass**, then `pytest -q` → all pass (the rules-core suite included).
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: persistent HP state and short/long rests"`

---

### Task 2: Combatants from characters and monsters

**Files:**
- Create: `src/isekai_dm/combat/__init__.py`, `src/isekai_dm/combat/combatant.py`
- Modify: `src/isekai_dm/srd/loader.py` (add `monster(name: str) -> dict`)
- Test: `tests/test_combatant.py`

**Interfaces:**
- Consumes: `Character`, `armor_class`, `save_bonus`, `skill_bonus`, `modifier`, `normalize_ability`.
- Produces: `@dataclass class Combatant: id: str; name: str; side: str  # "party" | "enemy"; kind: str  # "character" | "monster"; ac: int; max_hp: int; hp: int; temp_hp: int; speed: int; ability_scores: dict[str, int]; save_bonuses: dict[str, int]; initiative_bonus: int; resistances: frozenset[str]; vulnerabilities: frozenset[str]; immunities: frozenset[str]; condition_immunities: frozenset[str]; conditions: set[str]; exhaustion: int = 0; death_successes: int = 0; death_failures: int = 0; stable: bool = False; dead: bool = False; protected: bool = False; character: Character | None = None; monster_index: str | None = None` with property `conscious -> bool` and `bloodied -> bool` (hp ≤ max_hp // 2);
  `def from_character(srd, ch: Character, *, side: str = "party", protected: bool = False) -> Combatant` (id = `ch.name`); `def from_monster(srd, name: str, *, combatant_id: str, side: str = "enemy") -> Combatant`; `def sync_to_character(c: Combatant) -> Character` (writes `current_hp`, `temp_hp`, `exhaustion`, `dead` back).
- Rules pinned here: monster AC = `armor_class[0]["value"]`; HP = `hit_points`; speed = the number in `speed["walk"]`; save bonus = the `value` of a `saving-throw-<ability>` proficiency if present (it is the full bonus), else the ability modifier; initiative bonus = Dexterity modifier; damage type lists and condition immunities from the record (normalized lowercase indexes).

- [ ] **Step 1: Write the failing tests**

```python
from isekai_dm.combat.combatant import from_character, from_monster, sync_to_character
from isekai_dm.srd import SrdLookupError
import pytest

def test_kaito_combatant(srd, kaito):
    c = from_character(srd, kaito, protected=True)
    assert (c.id, c.side, c.kind, c.ac, c.hp, c.max_hp, c.speed, c.save_bonuses["dex"], c.initiative_bonus, c.protected) == (
        "Kaito", "party", "character", 14, 10, 10, 30, 5, 3, True)

def test_goblin_warrior(srd):
    g = from_monster(srd, "Goblin Warrior", combatant_id="goblin-1")
    assert (g.ac, g.hp, g.speed, g.initiative_bonus, g.side, g.kind) == (15, 10, 30, 2, "enemy", "monster")

def test_skeleton_defenses(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1")
    assert (s.vulnerabilities, s.immunities, s.condition_immunities) == (
        frozenset({"bludgeoning"}), frozenset({"poison"}), frozenset({"exhaustion", "poisoned"}))

def test_monster_save_uses_listed_total(srd):
    z = from_monster(srd, "zombie", combatant_id="z1")
    assert (z.save_bonuses["wis"], z.save_bonuses["str"]) == (0, 1)

def test_unknown_monster_suggests(srd):
    with pytest.raises(SrdLookupError):
        from_monster(srd, "goblin warior", combatant_id="x")

def test_sync_back(srd, kaito):
    c = from_character(srd, kaito)
    c.hp, c.temp_hp, c.exhaustion = 4, 3, 1
    ch = sync_to_character(c)
    assert (ch.current_hp, ch.temp_hp, ch.exhaustion, ch.dead) == (4, 3, 1, False)
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement** `Srd.monster` (same lookup table pattern as the other tables) and `combatant.py`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: combatants from characters and SRD monsters"`

---

### Task 3: Damage, healing, temporary HP and death saves

**Files:**
- Create: `src/isekai_dm/combat/hp.py`
- Test: `tests/test_hp.py`

**Interfaces:**
- Consumes: Task 2 `Combatant`.
- Produces: `@dataclass(frozen=True) class DamageReport: target_id: str; raw: int; taken: int; absorbed_by_temp: int; hp_after: int; dropped_to_zero: bool; died: bool; knocked_out: bool; death_failures_added: int; notes: tuple[str, ...]`;
  `def apply_damage(c: Combatant, amount: int, damage_type: str, *, critical: bool = False, nonlethal: bool = False) -> DamageReport`;
  `def heal(c: Combatant, amount: int) -> int` (HP actually regained);
  `def grant_temp_hp(c: Combatant, amount: int) -> int` (the pool after);
  `@dataclass(frozen=True) class DeathSaveResult: roll: int; success: bool; successes: int; failures: int; stable: bool; died: bool; regained_hp: bool`;
  `def death_save(c: Combatant, rng) -> DeathSaveResult`; `def stabilize(c: Combatant) -> None`.
- Rules pinned here: every rule in Global Constraints under death, massive damage, monsters at 0, protected, non-lethal, damage order and temporary HP. `amount <= 0` deals no damage (note "No damage."). A dead combatant is unchanged by damage or healing (note "is already dead"). Damage to a Stable character at 0 HP ends Stable and adds the failure(s). Dropping to 0 HP adds the conditions `unconscious` and `prone` (Unconscious includes Prone); regaining HP removes `unconscious` (Prone stays).

- [ ] **Step 1: Write the failing tests** (use `from_character(srd, kaito)` → HP 10, and `from_monster(srd, "skeleton", …)`)

```python
def test_vulnerability_doubles(srd):                          # skeleton: vulnerable to bludgeoning
    s = skeleton(srd); r = apply_damage(s, 4, "bludgeoning")
    assert (r.taken, r.hp_after) == (8, 5)

def test_immunity(srd):
    s = skeleton(srd); assert apply_damage(s, 9, "poison").taken == 0

def test_temp_hp_absorbs_first_and_does_not_stack(srd, kaito):
    k = from_character(srd, kaito); grant_temp_hp(k, 5); assert grant_temp_hp(k, 3) == 5
    r = apply_damage(k, 7, "slashing")
    assert (r.absorbed_by_temp, k.temp_hp, k.hp) == (5, 0, 8)

def test_monster_dies_at_zero(srd):
    s = skeleton(srd); r = apply_damage(s, 20, "slashing"); assert r.died and s.dead

def test_character_falls_unconscious(srd, kaito):
    k = from_character(srd, kaito); r = apply_damage(k, 10, "slashing")
    assert (r.dropped_to_zero, r.died, "unconscious" in k.conditions, "prone" in k.conditions) == (True, False, True, True)

def test_massive_damage_kills(srd, kaito):                    # 10 HP: 20 leaves 10 = max
    k = from_character(srd, kaito); assert apply_damage(k, 20, "slashing").died

def test_tutorial_character_never_dies(srd, kaito):
    k = from_character(srd, kaito, protected=True); r = apply_damage(k, 50, "fire")
    assert (r.died, k.stable, k.hp, "unconscious" in k.conditions) == (False, True, 0, True)

def test_nonlethal_leaves_one_hp(srd, kaito):
    k = from_character(srd, kaito); r = apply_damage(k, 10, "bludgeoning", nonlethal=True)
    assert (r.knocked_out, k.hp, r.died, "unconscious" in k.conditions) == (True, 1, False, True)

def test_death_saves(srd, kaito):
    k = from_character(srd, kaito); apply_damage(k, 10, "slashing")
    assert death_save(k, FixedRng([12])).successes == 1
    assert death_save(k, FixedRng([1])).failures == 2           # natural 1 = two failures
    assert death_save(k, FixedRng([9])).died

def test_natural_20_wakes_with_1_hp(srd, kaito):
    k = from_character(srd, kaito); apply_damage(k, 10, "slashing")
    r = death_save(k, FixedRng([20]))
    assert (r.regained_hp, k.hp, "unconscious" in k.conditions, k.death_failures) == (True, 1, False, 0)

def test_damage_at_zero_adds_failures(srd, kaito):
    k = from_character(srd, kaito); apply_damage(k, 10, "slashing")
    assert apply_damage(k, 2, "slashing", critical=True).death_failures_added == 2

def test_odd_amounts(srd, kaito):
    k = from_character(srd, kaito)
    assert apply_damage(k, -5, "fire").taken == 0 and k.hp == 10
    apply_damage(k, 4, "fire"); assert heal(k, 99) == 4 and k.hp == 10

def test_dead_stays_dead(srd):
    s = skeleton(srd); apply_damage(s, 99, "slashing")
    assert heal(s, 5) == 0 and s.hp == 0 and apply_damage(s, 3, "fire").taken == 0

def test_temp_hp_does_not_wake(srd, kaito):
    k = from_character(srd, kaito); apply_damage(k, 10, "slashing"); grant_temp_hp(k, 5)
    assert (k.temp_hp, k.hp, "unconscious" in k.conditions) == (5, 0, True)
```

(`skeleton(srd)` is a small helper in the test file: `from_monster(srd, "skeleton", combatant_id="s1")`.)

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement `hp.py`.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: damage, healing, temporary HP and death saves"`

---

### Task 4: Conditions and how they change rolls

**Files:**
- Create: `src/isekai_dm/combat/conditions.py`
- Test: `tests/test_conditions.py`

**Interfaces:**
- Consumes: Task 2 `Combatant`; `RollMode`, `combine_modes`.
- Produces: `CONDITIONS: tuple[str, ...]` (the 15 indexes in the data); `def normalize_condition(name: str) -> str` (raises `SrdLookupError` with suggestions);
  `def add_condition(c: Combatant, name: str) -> tuple[bool, str]` (applied?, note) — immunity → `(False, "<Name> is immune to Poisoned.")`; `exhaustion` raises the level by 1 (6 → `dead = True`); `paralyzed`, `stunned`, `petrified` and `unconscious` also imply `incapacitated`; `unconscious` also adds `prone`;
  `def remove_condition(c: Combatant, name: str) -> None` (removing `exhaustion` lowers the level by 1; implied `incapacitated` is removed only when no source remains);
  `def d20_penalty(c: Combatant) -> int` (−2 × exhaustion); `def effective_speed(c: Combatant, base: int) -> int` (0 if grappled, paralyzed, petrified, restrained or unconscious; else base − 5 × exhaustion, minimum 0);
  `@dataclass(frozen=True) class RollContext: mode: RollMode; reasons: tuple[str, ...]; auto_fail: bool = False; auto_crit: bool = False`;
  `def attack_context(attacker: Combatant, target: Combatant, *, within_5ft: bool, ranged: bool, attacker_grappled_by: str | None = None, help_from: str | None = None, target_dodging: bool = False) -> RollContext`;
  `def save_context(c: Combatant, ability: str, *, dodging: bool = False) -> RollContext`; `def check_context(c: Combatant) -> RollContext`.
- Rules pinned here, from the condition texts: attacks **by** a Blinded, Poisoned, Prone, Restrained or Frightened creature have Disadvantage; a Grappled attacker has Disadvantage against anyone but its grappler; an Invisible attacker has Advantage. Attacks **against** a Blinded, Paralyzed, Petrified, Restrained, Stunned or Unconscious target have Advantage; against an Invisible target Disadvantage; against a Prone target Advantage within 5 ft, Disadvantage otherwise; against a Dodging target Disadvantage (lost if the target is Incapacitated or its Speed is 0); Help gives Advantage. A hit within 5 ft on a Paralyzed or Unconscious target is a Critical Hit (`auto_crit`). Paralyzed, Petrified, Stunned and Unconscious creatures automatically fail Strength and Dexterity saves; Restrained → Disadvantage on Dexterity saves; Dodging → Advantage on Dexterity saves. Poisoned and Frightened → Disadvantage on ability checks. All sources combine with `combine_modes` (any advantage + any disadvantage = normal). Each reason is a plain sentence, e.g. `"Disadvantage: Kaito is Poisoned."`, `"Advantage: the goblin is Prone and you're within 5 feet."`.

- [ ] **Step 1: Write the failing tests** (`pair(srd, kaito)` returns `from_character(srd, kaito)` and `from_monster(srd, "goblin-warrior", combatant_id="goblin-1")`)

```python
def test_poisoned_attacker(srd, kaito):
    k, g = pair(srd, kaito); add_condition(k, "Poisoned")
    ctx = attack_context(k, g, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.DISADVANTAGE and ctx.reasons == ("Disadvantage: Kaito is Poisoned.",)

def test_prone_target_near_and_far(srd, kaito):
    k, g = pair(srd, kaito); add_condition(g, "prone")
    assert attack_context(k, g, within_5ft=True, ranged=False).mode is RollMode.ADVANTAGE
    assert attack_context(k, g, within_5ft=False, ranged=True).mode is RollMode.DISADVANTAGE

def test_advantage_and_disadvantage_cancel(srd, kaito):
    k, g = pair(srd, kaito); add_condition(k, "poisoned"); add_condition(g, "restrained")
    ctx = attack_context(k, g, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.NORMAL and len(ctx.reasons) == 2

def test_unconscious_target_auto_crit_only_within_5ft(srd, kaito):
    k, g = pair(srd, kaito); add_condition(g, "unconscious")
    assert attack_context(k, g, within_5ft=True, ranged=False).auto_crit
    assert not attack_context(k, g, within_5ft=False, ranged=True).auto_crit
    assert "prone" in g.conditions and "incapacitated" in g.conditions

def test_stunned_auto_fails_dex_save(srd, kaito):
    k, _ = pair(srd, kaito); add_condition(k, "Stunned")
    assert save_context(k, "dex").auto_fail and not save_context(k, "wis").auto_fail

def test_dodge_gives_disadvantage_and_dex_advantage(srd, kaito):
    k, g = pair(srd, kaito)
    assert attack_context(k, g, within_5ft=True, ranged=False, target_dodging=True).mode is RollMode.DISADVANTAGE
    assert save_context(g, "dex", dodging=True).mode is RollMode.ADVANTAGE

def test_dodge_lost_when_incapacitated(srd, kaito):
    k, g = pair(srd, kaito); add_condition(g, "incapacitated")
    ctx = attack_context(k, g, within_5ft=True, ranged=False, target_dodging=True)
    assert ctx.mode is RollMode.NORMAL and not any("Dodg" in r for r in ctx.reasons)

def test_removing_stunned_clears_implied_incapacitated(srd, kaito):
    k, _ = pair(srd, kaito); add_condition(k, "stunned"); add_condition(k, "paralyzed")
    remove_condition(k, "stunned"); assert "incapacitated" in k.conditions
    remove_condition(k, "paralyzed"); assert "incapacitated" not in k.conditions

def test_immune_condition_not_applied(srd):
    s = from_monster(srd, "skeleton", combatant_id="s1"); applied, note = add_condition(s, "poisoned")
    assert (applied, "poisoned" in s.conditions) == (False, False) and "immune" in note

def test_exhaustion_levels(srd, kaito):
    k, _ = pair(srd, kaito)
    for _ in range(2):
        add_condition(k, "exhaustion")
    assert (k.exhaustion, d20_penalty(k), effective_speed(k, 30)) == (2, -4, 20)
    for _ in range(4):
        add_condition(k, "exhaustion")
    assert k.dead

def test_unknown_condition_suggests():
    with pytest.raises(SrdLookupError) as e:
        normalize_condition("poisened")
    assert "poisoned" in str(e.value)
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement `conditions.py`.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: the 15 conditions and their roll effects"`

---

### Task 5: Attacks in combat (characters and monsters)

**Files:**
- Modify: `src/isekai_dm/rules/resolve.py` (add `extra_parts` and `auto_crit` parameters)
- Create: `src/isekai_dm/combat/attack.py`
- Test: `tests/test_combat_attack.py`

**Interfaces:**
- Consumes: Tasks 2–4; `weapon_attack`.
- Produces in `resolve.py`: `weapon_attack(..., extra_parts: tuple[tuple[str, int], ...] = (), auto_crit: bool = False)`, `saving_throw(..., extra_parts=())`, `ability_check(..., extra_parts=())` — extra parts are added to `parts` and the bonus (used for `("Exhaustion", -2)`); `auto_crit` makes any hit a Critical Hit.
- Produces in `attack.py`: `@dataclass(frozen=True) class CombatAttack: attacker_id: str; target_id: str; name: str; roll: RollResult; attack_bonus: int; hit: bool; critical: bool; damage: DamageReport | None; context: RollContext; riders: tuple[str, ...]`;
  `def character_attack(srd, attacker: Combatant, target: Combatant, weapon: str, *, within_5ft: bool, ranged: bool, rng, **context_kwargs) -> CombatAttack` (attacker must have `.character`);
  `def monster_attack(srd, attacker: Combatant, target: Combatant, action: str, *, within_5ft: bool, ranged: bool, rng, nonlethal: bool = False, **context_kwargs) -> CombatAttack`.
- Rules pinned here: define `class ActionError(ValueError)` in `combat/__init__.py` (Task 6 reuses it); an Incapacitated, dead or 0-HP attacker raises it. Monster attack: bonus = the action's `attack_bonus`; damage = each `damage` entry rolled (crit doubles the dice of every entry); an entry after the first is skipped unless the attack had Advantage when the action's `desc` says "if the attack roll had Advantage"; text after the damage sentence (", and the target has the Poisoned condition…") goes into `riders`. Unknown action names raise `SrdLookupError` with the monster's action names. Damage goes through `apply_damage` with the attack's `critical`.

- [ ] **Step 1: Write the failing tests**

```python
def test_kunai_hits_goblin_and_deals_damage(srd, kaito):
    k, g = combatants(srd, kaito)
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([12, 3]))
    assert (a.hit, a.damage.taken, g.hp) == (True, 6, 4)          # 12+5=17 vs AC 15

def test_exhaustion_penalty_in_parts(srd, kaito):
    k, g = combatants(srd, kaito); add_condition(k, "exhaustion")
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([12, 3]))
    assert a.attack_bonus == 3

def test_attack_on_unconscious_within_5ft_is_critical(srd, kaito):
    k, g = combatants(srd, kaito); add_condition(g, "unconscious")
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([4, 12, 2, 3]))
    assert a.critical and a.context.mode is RollMode.ADVANTAGE

def test_goblin_scimitar(srd, kaito):
    k, g = combatants(srd, kaito)
    a = monster_attack(srd, g, k, "Scimitar", within_5ft=True, ranged=False, rng=FixedRng([11, 4]))
    assert (a.hit, a.damage.taken, k.hp) == (True, 6, 4)          # 1d6+2, no Advantage: no extra 1d4

def test_goblin_bonus_die_with_advantage(srd, kaito):
    k, g = combatants(srd, kaito); add_condition(k, "prone")
    a = monster_attack(srd, g, k, "Scimitar", within_5ft=True, ranged=False, rng=FixedRng([3, 11, 4, 2]))
    assert a.damage.taken == 8

def test_unknown_monster_action(srd, kaito):
    k, g = combatants(srd, kaito)
    with pytest.raises(SrdLookupError) as e:
        monster_attack(srd, g, k, "Bite", within_5ft=True, ranged=False, rng=FixedRng([10]))
    assert "Scimitar" in str(e.value)

def test_incapacitated_cannot_attack(srd, kaito):
    k, g = combatants(srd, kaito); add_condition(k, "stunned")
    with pytest.raises(ActionError):
        character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([10, 1]))
```

(`combatants(srd, kaito)` returns `from_character(srd, kaito)` and `from_monster(srd, "goblin-warrior", combatant_id="goblin-1")`.)

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement** the `resolve.py` parameters and `attack.py`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass (rules-core tests unchanged).
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: character and monster attacks in combat"`

---

### Task 6: Initiative, turns and the core actions

**Files:**
- Create: `src/isekai_dm/combat/encounter.py`
- Test: `tests/test_encounter.py`

**Interfaces:**
- Consumes: Tasks 2–5; `ability_check` for Hide and Search.
- Produces: `@dataclass class TurnState: action: bool = True; bonus_action: bool = True; reaction: bool = True; movement: int = 0; disengaged: bool = False; dodging: bool = False`;
  `class Encounter:` constructed with `(combatants: list[Combatant], rng, *, surprised: set[str] = frozenset(), nonlethal: bool = False)`; attributes `order: list[str]`, `initiative: dict[str, int]`, `round: int`, `current: str`, `turns: dict[str, TurnState]`, `hide_totals: dict[str, int]`, `help_marks: dict[str, str]` (target id → helper id); methods `start_turn() -> list[str]` (notes; makes the death save for a character at 0 HP who is not Stable, and returns its result as a note; clears that combatant's `dodging`), `end_turn() -> str` (next id; skips the dead; new round after the last), `use(kind: str)` where kind ∈ {"action", "bonus_action", "reaction"} (raises `ActionError` when spent, or when the current combatant is Incapacitated, dead or at 0 HP), `dash()`, `disengage()`, `dodge()`, `help_attack(target_id)` (the next attack roll by any ally of the helper against that target has Advantage, then it is used up), `hide(srd, *, concealed: bool) -> CheckResult` (requires `concealed`, else `ActionError("You need cover or heavy obscurement to hide.")`; DC 15 Dexterity (Stealth); success adds `invisible` and stores the total), `search(srd, hidden_id) -> CheckResult` (Wisdom (Perception) against the stored total; success removes `invisible`), `attack(srd, target_id, weapon_or_action, *, within_5ft, ranged) -> CombatAttack`, `is_over() -> str | None` ("party" or "enemy" when one side has no conscious members).
- Rules pinned here: initiative as in Global Constraints; movement at turn start = `effective_speed`; Dash adds the creature's Speed; Dodge, Dash, Disengage, Help, Hide and Search each spend the Action.

- [ ] **Step 1: Write the failing tests** (initiative rolls are drawn in the order combatants are passed in)

```python
def test_initiative_order_and_tiebreak(srd, kaito):
    k, g = pair(srd, kaito); enc = Encounter([g, k], FixedRng([15, 14]))       # 17 vs 17
    assert enc.order == ["Kaito", "goblin-1"] and enc.round == 1 and enc.current == "Kaito"

def test_surprised_rolls_with_disadvantage(srd, kaito):
    k, g = pair(srd, kaito); enc = Encounter([k, g], FixedRng([14, 5, 15]), surprised={"Kaito"})
    assert enc.initiative == {"Kaito": 8, "goblin-1": 17} and enc.order[0] == "goblin-1"

def test_second_action_refused(srd, kaito):
    enc = Encounter(list(pair(srd, kaito)), FixedRng([14, 10])); enc.start_turn(); enc.use("action")
    with pytest.raises(ActionError) as e:
        enc.use("action")
    assert "already used your action" in str(e.value)

def test_dash_doubles_movement_and_exhaustion_slows(srd, kaito):
    k, g = pair(srd, kaito); add_condition(k, "exhaustion"); add_condition(k, "exhaustion")
    enc = Encounter([k, g], FixedRng([14, 10])); enc.start_turn(); enc.dash()
    assert enc.turns["Kaito"].movement == 40

def test_help_grants_advantage_once(srd, kaito, mira):
    k, g = pair(srd, kaito); m = from_character(srd, mira)
    enc = Encounter([m, k, g], FixedRng([18, 14, 2, 10, 12, 3]))             # Mira 19, Kaito 17, goblin 4
    enc.start_turn(); enc.help_attack("goblin-1")
    enc.end_turn(); enc.start_turn()
    first = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert first.context.mode is RollMode.ADVANTAGE and first.hit and enc.help_marks == {}

def test_hide_needs_concealment_then_search(srd, kaito):
    k, g = pair(srd, kaito); enc = Encounter([k, g], FixedRng([14, 10, 13, 13]))
    enc.start_turn()
    with pytest.raises(ActionError):
        enc.hide(srd, concealed=False)
    assert enc.hide(srd, concealed=True).total == 18 and "invisible" in k.conditions
    enc.end_turn(); enc.start_turn()
    assert enc.search(srd, "Kaito").success is False                          # 13 - 1 = 12 < 18

def test_death_save_at_turn_start(srd, kaito):
    k, g = pair(srd, kaito); apply_damage(k, 10, "slashing")
    enc = Encounter([k, g], FixedRng([14, 10, 12]))
    assert any("death saving throw" in n for n in enc.start_turn())

def test_protected_makes_no_death_save(srd, kaito):
    k, g = pair(srd, kaito); k.protected = True; apply_damage(k, 10, "slashing")
    enc = Encounter([k, g], FixedRng([14, 10]))
    assert not any("death saving throw" in n for n in enc.start_turn())

def test_dead_are_skipped_and_fight_ends(srd, kaito):
    k, g = pair(srd, kaito); enc = Encounter([k, g], FixedRng([14, 10])); apply_damage(g, 99, "slashing")
    assert enc.end_turn() == "Kaito" and enc.round == 2 and enc.is_over() == "party"
```

(`mira` is a new `conftest.py` fixture: the rules-core Fighter from `test_fighter_heavy_armor_and_shield`, named Mira. `Encounter.attack(srd, target_id, weapon_or_action, *, within_5ft, ranged)` spends the Action and calls `character_attack` or `monster_attack` for the current combatant, passing `help_from` when the target is marked as helped and clearing that mark.)

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement `encounter.py`.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: initiative, turns and core actions"`

---

### Task 7: Combat explanations and the fight demo

**Files:**
- Create: `src/isekai_dm/present/combat_explain.py`
- Modify: `src/isekai_dm/cli.py` (add `fight --seed INT`)
- Test: `tests/test_combat_explain.py`, `tests/test_cli.py` (add one test)

**Interfaces:**
- Produces: `def explain_context(ctx: RollContext) -> str` (each reason on its own `📘` line; empty string for a plain roll); `def explain_damage(r: DamageReport, target_name: str) -> str`; `def explain_death_save(r: DeathSaveResult, name: str) -> str`; `def explain_initiative(enc: Encounter, names: dict[str, str]) -> str`.
- Exact copy pinned here:
  - damage: `"Goblin takes 8 bludgeoning damage (vulnerable: doubled). 2 HP left."`; resistance `"(resistant: halved)"`; immunity `"Skeleton is immune to poison damage."`; temp HP `"Kaito's temporary HP absorb 5."` before the damage line; drop to 0 `"Kaito falls unconscious!"`; death `"The goblin is defeated."` for monsters, `"Kaito has died."` for characters; non-lethal `"Kaito is knocked out."`
  - death save: `"💀 Kaito's death saving throw: 12. Success (1 of 3)."`, `"💀 Kaito's death saving throw: 1. Natural 1: two failures (2 of 3)."`, `"💀 Kaito's death saving throw: 20. Natural 20: Kaito wakes up with 1 HP!"`, and on the third success `"Kaito is stable."`
  - initiative: one line per combatant in order, `"1. Kaito (17)"`.
- `fight` demo: Kaito (tutorial-protected) and Mira (the Task 4 rules-core Fighter) against two Goblin Warriors, auto-played for up to 5 rounds with simple choices (characters attack the first conscious goblin with their first weapon; goblins use Scimitar on the first conscious party member), printing initiative, each attack's explanation, damage lines and death saves; reproducible with `--seed`.

- [ ] **Step 1: Write the failing tests** — one per pinned string above, plus `test_fight_demo_is_reproducible` (same seed → same output; output contains `"Initiative"` and at least one of `"defeated"` / `"falls unconscious"`).
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement** `combat_explain.py` and the `fight` subcommand.
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; `isekai-dm fight --seed 3` prints a full fight. Take the screenshots.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: combat explanations and fight demo"`
