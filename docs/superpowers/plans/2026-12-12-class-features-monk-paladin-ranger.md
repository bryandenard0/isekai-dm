# Class Features, Part 2 (Phase 1, Plan 2c-2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Monks, Paladins and Rangers use their level 1–3 features in a fight: Martial Arts and Unarmed Strikes, Focus (Flurry of Blows, Patient Defense, Step of the Wind), Uncanny Metabolism, Deflect Attacks, Open Hand Technique, Lay on Hands, Divine Smite, Divine Sense, Sacred Weapon, Hunter's Mark, Hunter's Lore and Hunter's Prey.

**Architecture:** Same shape as Plan 2c-1. Features that change an attack plug into `attack_modifiers` (`combat/class_features.py`); per-class actions are `Encounter` methods on the `ClassFeatures` mixin, split into `combat/monk.py`, `combat/paladin.py` and `combat/ranger.py` mixins so `class_features.py` stays focused. Unarmed Strike becomes a weapon record the attack pipeline already understands. Deflect Attacks needs one new hook: a `damage_hook` called on a hit before damage is applied.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE. Rules: SRD 5.2.1 feature text in `5e-SRD-Features.json` (monk-martial-arts, monk-monks-focus, monk-uncanny-metabolism, monk-deflect-attacks, open-hand-technique, paladin-lay-on-hands, paladin-paladins-smite, paladin-channel-divinity, devotion-sacred-weapon, ranger-favored-enemy, hunter-hunters-lore, hunter-hunters-prey) and the Divine Smite and Hunter's Mark spells in `5e-SRD-Spells.json`. Plan 2c-1 (merged) built the choices, resources, rests and attack hook this plan uses.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm classes --party 2`: Lin's Flurry of Blows with Topple, a Deflect Attacks that turns a hit into 0 and redirects it, Aria's Divine Smite on an undead, Fen's Hunter's Mark (Task 8)
- [ ] `pytest -q` all green (end of Task 8)

## Global Constraints

- **Unarmed Strike** (everyone, always proficient): melee, Strength attack, damage 1 + Strength modifier, bludgeoning. It is a synthetic equipment record with index `unarmed-strike`, added by the loader (not in the vendored data), so `resolve_weapon("Unarmed Strike")` works. No mastery.
- **Martial Arts** applies only while the Monk wears no armor and holds no Shield, and attacks with an Unarmed Strike or a Monk weapon (Simple Melee weapons, and Martial Melee weapons with the Light property). Then:
  - The attack and damage use Dexterity if it's higher than Strength.
  - The damage die is the Martial Arts die (`class_specific.martial_arts.dice_count`d`dice_value`, 1d6 at levels 1–4) if it's larger than the weapon's (compare average damage; an Unarmed Strike's flat 1 always loses).
  - Bonus Unarmed Strike: an Unarmed Strike as a Bonus Action.
- **Focus save DC** = 8 + Wisdom modifier + Proficiency Bonus. Flurry of Blows, Patient Defense and Step of the Wind need "monk-monks-focus" (level 2). Spending Focus uses Plan 2c-1's `spend(..., "focus")`.
- **Paladin Channel Divinity save DC** = the Paladin's spell save DC (not used by Divine Sense or Sacred Weapon).
- **Divine Smite** is a spell (level 1, Bonus Action "immediately after hitting a target with a Melee weapon or an Unarmed Strike"):
  - It needs a melee hit by this Paladin earlier this turn, on this turn.
  - Damage: 2d8 Radiant, +1d8 per slot level above 1, +1d8 if the target is a Fiend or Undead. The dice double if that hit was a Critical Hit.
  - With a slot it follows 2b's one-slot-per-turn rule. The free cast (Paladin's Smite, resource `paladins-smite`) uses no slot.
- **Hunter's Mark** (Bonus Action, Concentration):
  - It deals an extra 1d6 Force on each attack-roll hit against the marked target by the caster.
  - It can be cast free (Favored Enemy, resource `favored-enemy`); a free cast doesn't count toward one-slot-per-turn.
  - If the target is at 0 HP, a later Bonus Action moves the mark.
  - Ending the concentration ends the mark.
- **Extra damage of another type:** `AttackMods.extra_damage` entries become `(label, dice, damage_type | None)`. `None` means the weapon's type (Sneak Attack, Frenzy); Hunter's Mark passes `"force"`.
- Every feature checks everything (class, level, uses, action economy, whether the creature can act) before spending anything; failures raise `ActionError` (or `SpellError` for spell rules) with a message for the player.
- Out of scope (narrated): Push distance, jump distance, Divine Sense range and hallowed places, Sacred Weapon's light, Hunter's Mark's Perception/Survival Advantage, Hunter's Prey swapping on a rest, Horde Breaker's "within 5 feet of the original target" (the caller passes only creatures that qualify; positions are Plan 3).

## Review Focus

1. **Martial Arts conditions.** A Monk in armor or holding a Shield, or attacking with a non-Monk weapon (a greatsword), gets no Martial Arts die, no Dexterity swap and no Bonus Unarmed Strike. A non-Monk's Unarmed Strike does 1 + Strength. Pinned in Task 1.
2. **Deflect Attacks edge cases.**
   - A miss, or a hit with only Fire damage: the Reaction isn't spent.
   - A reduction bigger than the damage leaves 0, never negative.
   - A redirect when the damage wasn't reduced to 0: no redirect, no Focus spent, with a note.
   - An Incapacitated Monk, or one whose Reaction is already used, can't Deflect (`ActionError` before the attack roll).
   - Pinned in Task 3.
3. **Divine Smite timing.**
   - Refused without a melee hit by the Paladin this turn: a ranged hit, a miss, a hit on an earlier turn.
   - Refused if another slot was already expended this turn (unless free).
   - A free cast when the free use is gone is refused.
   - The Critical Hit doubling is checked.
   - Pinned in Task 4.
4. **Hunter's Mark lifecycle.**
   - The extra damage only applies against the marked target.
   - It stops when Concentration breaks.
   - A free cast with no Favored Enemy uses left is refused (it doesn't silently use a slot).
   - Moving the mark is refused while the target is above 0 HP.
   - Pinned in Task 6.
5. **Lay on Hands amounts.**
   - More than the pool is refused.
   - Healing beyond the target's missing HP spends only what was restored.
   - 0 without curing is refused, and a dead target is refused.
   - Curing Poisoned costs 5 and heals nothing.
   - Pinned in Task 4.

---

### Task 1: Unarmed Strike and Martial Arts

**Files:**
- Modify: `src/isekai_dm/srd/loader.py` (synthetic `unarmed-strike` record in the equipment table), `src/isekai_dm/rules/resolve.py` (always proficient with `unarmed-strike`; `weapon_attack(..., martial_arts: str | None = None)`), `src/isekai_dm/combat/attack.py` (`AttackMods.martial_arts: str | None = None`), `src/isekai_dm/combat/class_features.py`
- Create: `src/isekai_dm/combat/monk.py` (`MonkFeatures` mixin)
- Test: `tests/test_monk_martial_arts.py`; fixture `lin3` in `tests/conftest.py` (lin leveled to 3, Warrior of the Open Hand)

**Interfaces:**
- Consumes: 2c-1's `attack_modifiers`, `_resolve_attack(..., attack_action=False)`, `class_specific`.
- Produces:
  - `weapon_attack(..., martial_arts=dice)`: use the higher of Str/Dex for attack and damage; use `dice` instead of the weapon's damage if its average is higher.
  - `def martial_arts_dice(srd, combatant, weapon_index) -> str | None` in `monk.py`: the die when Martial Arts applies (Global Constraints), else None. `attack_modifiers` sets `AttackMods.martial_arts` from it.
  - `Encounter.bonus_unarmed_strike(srd, target_id) -> CombatAttack`: needs Martial Arts to apply; spends the Bonus Action.
  - `Encounter.attack(srd, target, "Unarmed Strike", ...)` works for anyone.

- [ ] **Step 1: Write the failing tests** (use `tests/helpers.fight`; Lin level 3: Dex 15 (+2), Str 10, Wis 16, PB 2; Goblin Warrior AC 15, 10 HP)

```python
def test_monk_unarmed_strike(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 4])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.attack_bonus == 4 and a.damage.taken == 6                 # Dex +2, PB 2; 1d6=4 + 2

def test_anyone_can_punch(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [12])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.hit and a.damage.taken == 4 and a.damage.damage_type == "bludgeoning"   # 1 + Str 3

def test_bonus_unarmed_strike(srd, lin3):
    enc, _, _ = fight(srd, lin3, [12, 4, 12, 3])
    enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    enc.bonus_unarmed_strike(srd, "goblin-1")
    assert not enc.turns["Lin"].bonus_action

def test_monk_weapon_uses_dex(srd, lin3):
    enc, _, _ = fight(srd, replace(lin3, weapons=("Quarterstaff",)), [12, 4])
    assert enc.attack(srd, "goblin-1", "Quarterstaff", within_5ft=True, ranged=False).attack_bonus == 4

def test_no_martial_arts_in_armor(srd, lin3):
    armored = replace(lin3, armor="leather-armor")
    enc, _, _ = fight(srd, armored, [14])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.attack_bonus == 2 and a.damage.taken == 1                 # Str +0: 1 + 0
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")

def test_no_martial_arts_with_shield_or_big_weapon(srd, lin3):
    enc, _, _ = fight(srd, replace(lin3, shield=True), [])
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")
    assert martial_arts_dice(srd, enc.combatants["Lin"], "greatsword") is None

def test_bonus_unarmed_strike_not_for_others(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_monk_martial_arts.py -v` → FAIL.
- [ ] **Step 3: Implement.** The synthetic record has `equipment_categories` weapons / melee-weapons, `damage: {"damage_dice": "1", "damage_type": {"index": "bludgeoning"}}`, no properties. `Encounter` inherits `MonkFeatures` through `ClassFeatures`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: unarmed strike and monk martial arts"`

---

### Task 2: Focus — Flurry of Blows, Patient Defense, Step of the Wind, Uncanny Metabolism, Open Hand Technique

**Files:**
- Modify: `src/isekai_dm/combat/monk.py`, `src/isekai_dm/combat/encounter.py` (track who has had a turn; clear "addled" at the creature's turn start; refuse Opportunity Attacks by an addled creature)
- Test: `tests/test_monk_focus.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `def focus_dc(srd, ch) -> int` in `monk.py`.
  - `Encounter.flurry_of_blows(srd, targets: list[str], technique: str | None = None) -> list[CombatAttack]`:
    - Spends 1 Focus and the Bonus Action, then makes two Unarmed Strikes.
    - `targets` has 1 or 2 ids; one id means both strikes hit that creature.
    - `technique` needs "open-hand-technique". It is applied to each strike that hits a creature still standing:
      - "addle": the effect "addled" stops Opportunity Attacks until the start of the target's next turn.
      - "push": Str save vs `focus_dc`; on a fail, a note.
      - "topple": Dex save vs `focus_dc`; on a fail, Prone.
    - Copy for topple: `"Topple: Goblin Warrior saves 7 vs DC 13 and falls Prone."` / `"… and stays up."`. Push: `"Push: Goblin Warrior saves 4 vs DC 13 and is pushed up to 15 feet away."` / `"… and holds its ground."`. Addle: `"Addle: Goblin Warrior can't make Opportunity Attacks until its next turn."`.
  - `Encounter.patient_defense(srd, focus: bool = False) -> str`: Bonus Action Disengage; with `focus`, spends 1 Focus for Disengage + Dodge.
  - `Encounter.step_of_the_wind(srd, focus: bool = False) -> str`: Bonus Action Dash; with `focus`, spends 1 Focus for Disengage + Dash and adds the note `"Lin's jump distance is doubled this turn."`.
  - `Encounter.uncanny_metabolism(srd, combatant_id: str) -> str`:
    - Allowed only in round 1 before that Monk's first turn ("when you roll Initiative").
    - Restores all Focus and heals 1 Martial Arts die + Monk level, then spends `uncanny-metabolism`.
    - Copy: `"🌀 Lin's Uncanny Metabolism: Focus restored and 7 HP regained."`.

- [ ] **Step 1: Write the failing tests**

```python
def test_flurry_two_strikes(srd, lin3):
    enc, lin, gobs = fight(srd, lin3, [12, 4, 12, 3])
    results = enc.flurry_of_blows(srd, ["goblin-1"])
    assert [r.damage.taken for r in results] == [6, 5] and uses_left(srd, lin.character)["focus"] == 2
    assert not enc.turns["Lin"].bonus_action

def test_flurry_with_topple(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 1, 5, 12, 1, 15], goblins=2)        # Dex saves: 5+2 fail, 15+2 pass
    results = enc.flurry_of_blows(srd, ["goblin-1", "goblin-2"], technique="topple")
    assert "prone" in gobs[0].conditions and "prone" not in gobs[1].conditions
    assert "Topple: Goblin Warrior saves 7 vs DC 13 and falls Prone." in results[0].notes

def test_flurry_with_push_and_addle(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 1, 5, 12, 1, 15])                    # Str saves: 5-1 = 4 fails, 15-1 passes
    results = enc.flurry_of_blows(srd, ["goblin-1", "goblin-2"], technique="push")
    assert "Push: Goblin Warrior saves 4 vs DC 13 and is pushed up to 15 feet away." in results[0].notes
    enc, _, gobs = fight(srd, lin3, [12, 1, 12, 1])
    enc.flurry_of_blows(srd, ["goblin-1"], technique="addle")
    enc.end_turn()                                                             # goblin-1's turn starts later
    with pytest.raises(ActionError, match="Addle"):                          # an addled goblin can't make
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False,    # an Opportunity Attack
                   attacker_id="goblin-1", reaction=True)

def test_addle_clears_at_targets_turn(srd, lin3):
    enc, _, gobs = fight(srd, lin3, [12, 1, 12, 1])
    enc.flurry_of_blows(srd, ["goblin-1"], technique="addle")
    enc.end_turn()
    enc.start_turn()                                                           # goblin-1's turn
    assert "addled" not in gobs[0].effects

def test_technique_needs_open_hand(srd, lin):
    two = level_up(srd, lin)
    enc, _, _ = fight(srd, two, [])
    with pytest.raises(ActionError, match="Open Hand"):
        enc.flurry_of_blows(srd, ["goblin-1"], technique="topple")
    assert enc.turns["Lin"].bonus_action and uses_left(srd, enc.combatants["Lin"].character)["focus"] == 2

def test_flurry_needs_focus_and_level_2(srd, lin, lin3):
    enc, _, _ = fight(srd, lin, [])
    with pytest.raises(ActionError, match="Flurry of Blows"):
        enc.flurry_of_blows(srd, ["goblin-1"])
    enc, _, _ = fight(srd, replace(lin3, resources_spent={"focus": 3}), [])
    with pytest.raises(ActionError, match="Focus"):
        enc.flurry_of_blows(srd, ["goblin-1"])

def test_patient_defense(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [])
    enc.patient_defense(srd, focus=True)
    t = enc.turns["Lin"]
    assert t.disengaged and t.dodging and t.action and uses_left(srd, lin.character)["focus"] == 2

def test_step_of_the_wind(srd, lin3):
    enc, lin, _ = fight(srd, lin3, [])
    before = enc.turns["Lin"].movement
    note = enc.step_of_the_wind(srd, focus=True)
    assert enc.turns["Lin"].movement == before + 40 and enc.turns["Lin"].disengaged and "jump" in note

def test_uncanny_metabolism(srd, lin3):
    enc, lin, _ = fight(srd, replace(lin3, resources_spent={"focus": 3}), [4], hp=10)
    assert enc.uncanny_metabolism(srd, "Lin") == "🌀 Lin's Uncanny Metabolism: Focus restored and 7 HP regained."
    assert lin.hp == 17 and uses_left(srd, lin.character) == {"focus": 3, "uncanny-metabolism": 0}
    with pytest.raises(ActionError):
        enc.uncanny_metabolism(srd, "Lin")

def test_uncanny_metabolism_only_at_the_start(srd, lin3):
    enc, _, _ = fight(srd, lin3, [])
    next_turn_of(enc, "Lin")
    with pytest.raises(ActionError, match="Initiative"):
        enc.uncanny_metabolism(srd, "Lin")
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** The flurry strikes go through `_resolve_attack(..., attack_action=False)`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: monk focus, flurry of blows, open hand technique, uncanny metabolism"`

---

### Task 3: Deflect Attacks

**Files:**
- Modify: `src/isekai_dm/combat/attack.py` (`damage_hook` parameter on `monster_attack` and `character_attack`), `src/isekai_dm/combat/encounter.py` (`attack(..., deflect: bool = False, redirect_to: str | None = None)`), `src/isekai_dm/combat/monk.py`
- Test: `tests/test_deflect_attacks.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - `damage_hook: Callable[[list[tuple[int, str]]], tuple[list[tuple[int, str]], list[str]]] | None`: called on a hit with the rolled damage parts before `apply_hit`. It returns the parts to apply and notes for `CombatAttack.notes`.
  - With `deflect=True`, `Encounter.attack` checks before the roll that:
    - the target has "monk-deflect-attacks";
    - its Reaction is free;
    - it can act;
    - and `redirect_to` exists.
    - Otherwise `ActionError`.
  - The hook runs only if a part is bludgeoning, piercing or slashing. Then it:
    - spends the target's Reaction;
    - rolls 1d10 + Dex modifier + Monk level;
    - subtracts that from the parts in order, never below 0.
  - **Redirect** happens only if every part is now 0, `redirect_to` was given, and 1 Focus is left.
    - It spends 1 Focus, and the creature makes a Dex save vs `focus_dc`.
    - On a fail it takes 2 Martial Arts dice + Dex modifier of the attack's first damage type.
  - Copy:
    - `"🛡️ Lin deflects 9 damage."`
    - `"🛡️ Lin redirects the blow: Goblin Warrior saves 7 vs DC 13 and takes 9 slashing damage."` / `"… and dodges it."`
    - When not reduced to 0: `"Lin can't redirect: the damage wasn't reduced to 0."`

- [ ] **Step 1: Write the failing tests** (the goblin's Scimitar is +4 to hit, 1d6+2 slashing; Lin level 3 AC 15)

```python
def lin_attacked(srd, lin3, after):
    enc, lin, gobs = fight(srd, lin3, after)
    enc.end_turn()                                   # goblin-1's turn
    return enc, lin, gobs

def test_deflect_to_zero_and_redirect(srd, lin3):
    enc, lin, gobs = lin_attacked(srd, lin3, [18, 5, 4, 5, 3, 4])   # hit 7; deflect 4+2+3=9; save 5+2; 3+4+2
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 0 and lin.hp == lin.max_hp and not enc.turns["Lin"].reaction
    assert gobs[1].hp == 1 and uses_left(srd, lin.character)["focus"] == 2
    assert "🛡️ Lin redirects the blow: Goblin Warrior saves 7 vs DC 13 and takes 9 slashing damage." in a.notes

def test_partial_deflect(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [18, 5, 1])                 # 7 - (1+2+3) = 1
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 1 and uses_left(srd, lin.character)["focus"] == 3
    assert "Lin can't redirect: the damage wasn't reduced to 0." in a.notes

def test_miss_keeps_the_reaction(srd, lin3):
    enc, _, _ = lin_attacked(srd, lin3, [3])
    enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    assert enc.turns["Lin"].reaction

def test_fire_damage_cant_be_deflected(srd, lin3):
    ...  # call the hook path directly: a hit whose only part is (7, "fire") → reaction unspent, 7 taken
         # (build it with character_attack/monster_attack's damage_hook via a Fire Bolt–like monster action,
         # or unit-test the hook function from monk.py with parts [(7, "fire")])

def test_deflect_needs_reaction_and_ability_to_act(srd, lin3):
    enc, lin, _ = lin_attacked(srd, lin3, [])
    enc.turns["Lin"].reaction = False
    with pytest.raises(ActionError, match="reaction"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    enc, lin, _ = lin_attacked(srd, lin3, [])
    add_condition(lin, "stunned")
    with pytest.raises(ActionError):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
    assert enc.turns["goblin-1"].action                               # nothing spent

def test_deflect_needs_the_feature(srd, lin):
    enc, _, _ = lin_attacked(srd, lin, [])
    with pytest.raises(ActionError, match="Deflect Attacks"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True)
```

Make the hook a module function `deflect_hook(enc, srd, monk, *, redirect_to, melee) -> Callable` in `monk.py`, so `test_fire_damage_cant_be_deflected` calls it directly with `[(7, "fire")]` and asserts the parts come back unchanged and the Reaction is unspent. Write that test out.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: deflect attacks with redirect"`

---

### Task 4: Paladin — Lay on Hands, Divine Smite, Divine Sense

**Files:**
- Create: `src/isekai_dm/combat/paladin.py` (`PaladinFeatures` mixin)
- Modify: `src/isekai_dm/combat/encounter.py` (remember this turn's melee hits: `self._melee_hits[attacker_id] = (target_id, critical)`, cleared on turn change)
- Test: `tests/test_paladin_features.py`; fixture `paladin3` exists (Aria, Oath of Devotion, Str 15, Cha 16, Katana +4, three level-1 slots)

**Interfaces:**
- Consumes: 2b's `expend_slot`, `slots_left`, `_slot_spent`; 2c-1's `spend`, `uses_left`, `always_prepared`.
- Produces:
  - `Encounter.lay_on_hands(srd, target_id, amount: int, cure_poison: bool = False) -> str`:
    - Bonus Action, Paladin 1+.
    - It heals `min(amount, missing HP)` and spends that plus 5 if `cure_poison`. Curing removes Poisoned.
    - Copy: `"🙏 Aria lays on hands: Kaito regains 8 HP. (7 left in the pool)"`; with cure: `"… Kaito is no longer Poisoned. …"`.
  - `Encounter.smite(srd, slot_level: int | None = None, free: bool = False) -> str`, per Global Constraints:
    - Needs Divine Smite prepared or always prepared.
    - Spends the Bonus Action and a slot, or `paladins-smite`.
    - Damage is Radiant to the target of this turn's latest melee hit, through `after_damage`.
    - Copy: `"✨ Aria smites Goblin Warrior for 7 radiant damage."`.
  - `Encounter.divine_sense(srd) -> str`:
    - Bonus Action, spends `channel-divinity` (Paladin 3+).
    - It lists every Celestial, Fiend or Undead combatant (monster `type`).
    - Copy: `"👁️ Aria senses: Zombie (Undead)."` / `"👁️ Aria senses no Celestials, Fiends or Undead nearby."`.

- [ ] **Step 1: Write the failing tests**

```python
def test_lay_on_hands(srd, paladin3, kaito):
    enc, _, _ = fight(srd, paladin3, [], allies=[kaito])
    enc.combatants["Kaito"].hp = 2
    assert enc.lay_on_hands(srd, "Kaito", 8) == "🙏 Aria lays on hands: Kaito regains 8 HP. (7 left in the pool)"

def test_lay_on_hands_spends_only_what_heals(srd, paladin3, kaito):
    enc, aria, _ = fight(srd, paladin3, [], allies=[kaito])
    enc.combatants["Kaito"].hp = 7
    enc.lay_on_hands(srd, "Kaito", 10)                                # Kaito misses 3 HP
    assert uses_left(srd, aria.character)["lay-on-hands"] == 12

def test_lay_on_hands_limits(srd, paladin3, kaito):
    ...  # 16 > pool 15 → ActionError, bonus action unspent; amount 0 without cure → ActionError;
         # dead target → ActionError; cure_poison with amount 0 on a Poisoned Kaito → Poisoned removed,
         # HP unchanged, pool 10

def test_smite_after_melee_hit(srd, paladin3):
    enc, aria, gobs = fight(srd, paladin3, [15, 5, 3, 4])            # Katana 5+2 = 7; Smite 2d8 = 7
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert enc.smite(srd) == "✨ Aria smites Goblin Warrior for 7 radiant damage."
    assert gobs[0].dead and slots_left(srd, aria.character) == {1: 2} and not enc.turns["Aria"].bonus_action

def test_smite_on_undead_and_crit(srd, paladin3):
    ...  # vs a Zombie (monster index "zombie", AC 8, 15 HP): smite rolls 3d8;
         # after a natural-20 hit on a goblin, slot level 1 smite rolls 4d8 (doubled 2d8)

def test_free_smite(srd, paladin3):
    ...  # free=True: slots unchanged, paladins-smite 0; a second free=True → ActionError("…Paladin's Smite…")

def test_smite_needs_a_melee_hit_this_turn(srd, paladin3):
    ...  # no attack yet → ActionError("…melee hit…"); after a miss → same; after a hit on the previous turn
         # (next_turn_of) → same; after a javelin thrown (ranged=True) hit → same; nothing spent each time

def test_smite_respects_one_slot_per_turn(srd, paladin3):
    ...  # cast Bless (slot) this turn, then hit, then smite(slot) → SpellError("…one spell slot per turn…");
         # smite(free=True) still works

def test_divine_sense(srd, paladin3):
    ...  # with a zombie in the fight → "👁️ Aria senses: Zombie (Undead)." and channel-divinity 1 left;
         # goblins only → "👁️ Aria senses no Celestials, Fiends or Undead nearby."
```

Write every `...` test fully before implementing, with FixedRng values from Aria's numbers (Katana: +4 to hit, 1d8+2 slashing; Smite d8s) and the Zombie's (AC 8, 15 HP, Undead). To add a zombie, build `from_monster(srd, "zombie", combatant_id="zombie-1")` and append it to `enc.combatants` / `enc.order` (add a `monsters=` parameter to `tests/helpers.fight` for this).

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: lay on hands, divine smite, divine sense"`

---

### Task 5: Sacred Weapon

**Files:**
- Modify: `src/isekai_dm/combat/paladin.py`, `src/isekai_dm/combat/class_features.py`, `src/isekai_dm/rules/resolve.py` (`weapon_attack(..., damage_type: str | None = None)`), `src/isekai_dm/combat/attack.py` (`AttackMods.damage_type: str | None = None`), `src/isekai_dm/combat/encounter.py` (`attack(..., sacred_weapon: bool = False)`)
- Test: `tests/test_sacred_weapon.py`

**Interfaces:**
- Consumes: Task 4.
- Produces:
  - `attack(..., sacred_weapon=True)` with the Attack action:
    - Needs "devotion-sacred-weapon", a Channel Divinity use, and a melee weapon. Checked before spending.
    - Spends `channel-divinity` and sets `self.sacred_weapons[cid] = weapon_index`; using it again replaces the weapon.
    - Note: `"✨ Aria's Katana glows with sacred light."`.
  - While set, `attack_modifiers` adds `("Sacred Weapon", max(1, Cha modifier))` to attacks with that weapon.
  - It also sets `damage_type="radiant"` when Radiant does more against the target than the weapon's type: the target resists or is immune to the weapon's type and not to Radiant, or is vulnerable to Radiant and not to the weapon's type.

- [ ] **Step 1: Write the failing tests**

```python
def test_sacred_weapon_adds_charisma(srd, paladin3):
    enc, aria, _ = fight(srd, paladin3, [8, 5])
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    assert a.attack_bonus == 7 and a.hit and "✨ Aria's Katana glows with sacred light." in a.notes   # +4 +3
    assert uses_left(srd, aria.character)["channel-divinity"] == 1

def test_sacred_weapon_lasts(srd, paladin3):
    ...  # next turn, a plain attack with the Katana still has +7; with another weapon (javelin) it doesn't

def test_radiant_against_slashing_resistance(srd, paladin3):
    enc, _, gobs = fight(srd, paladin3, [15, 5])
    gobs[0].resistances = frozenset({"slashing"})
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, sacred_weapon=True)
    assert a.damage.damage_type == "radiant" and a.damage.taken == 7

def test_sacred_weapon_refusals(srd, paladin3, fighter3):
    ...  # no Channel Divinity left → ActionError, Action unspent; a Fighter → ActionError;
         # javelin thrown with ranged=True → ActionError("…Melee weapon…")
```

Write the `...` tests out with concrete FixedRng values.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: sacred weapon"`

---

### Task 6: Ranger — Hunter's Mark, Favored Enemy, Hunter's Lore

**Files:**
- Create: `src/isekai_dm/combat/ranger.py` (`RangerFeatures` mixin)
- Modify: `src/isekai_dm/combat/encounter.py` (`cast(..., free: bool = False)`; `self.marks: dict[str, str]`; `end_concentration` drops the caster's mark), `src/isekai_dm/combat/attack.py` and `src/isekai_dm/rules/resolve.py` (typed `extra_damage` entries per Global Constraints; existing Sneak Attack and Frenzy pass `None`), `src/isekai_dm/combat/class_features.py`
- Test: `tests/test_ranger_features.py`; fixture `ranger3` in `tests/conftest.py`. It is Fen leveled with:
  - Archery and Stealth Expertise at level 2;
  - Hunter / colossus-slayer at level 3;
  - the prepared lists from 2c-1's `test_ranger_level_2_and_3`.
  - Fen has Dex 15 and the Yumi (longbow): +6 to hit with Archery, 1d8+2.

**Interfaces:**
- Consumes: 2b cast pipeline, 2c-1 `always_prepared`.
- Produces:
  - `Encounter.cast(srd, "Hunter's Mark", targets=[id], free=True)`:
    - Allowed only for "ranger-favored-enemy" casting Hunter's Mark.
    - Spends `favored-enemy` instead of a slot and doesn't touch `_slot_spent`. With no uses left: `SpellError("No Favored Enemy uses left; cast it with a spell slot instead.")`.
  - Casting Hunter's Mark (free or not) sets `self.marks[caster] = target` and adds a Hunter's Lore note if the caster has "hunter-hunters-lore":
    - `"🔎 Skeleton: Vulnerable to bludgeoning; Immune to poison."`
    - `"🔎 Goblin Warrior has no Immunities, Resistances or Vulnerabilities."`
  - `attack_modifiers` adds `("Hunter's Mark", "1d6", "force")` when the attacker's mark is the target.
  - `Encounter.move_mark(srd, target_id) -> str`:
    - Bonus Action. Needs the caster's mark target at 0 HP and the caster still concentrating on Hunter's Mark.
    - Copy: `"🎯 Fen moves Hunter's Mark to Goblin Warrior."` plus the Lore note.

- [ ] **Step 1: Write the failing tests**

```python
def test_free_hunters_mark(srd, ranger3):
    enc, fen, _ = fight(srd, ranger3, [])
    r = enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    assert slots_left(srd, fen.character) == {1: 3} and uses_left(srd, fen.character)["favored-enemy"] == 1
    assert enc.marks["Fen"] == "goblin-1" and not enc.turns["Fen"].bonus_action
    assert any("Goblin Warrior has no Immunities" in n for n in r.notes)

def test_mark_damage_only_on_marked_target(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [14, 4, 3, 14, 4])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    a = enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    assert ("Hunter's Mark", 3, "force") in a.extra and a.damage.taken == 9
    enc.turns["Fen"].action = True
    b = enc.attack(srd, "goblin-2", "Yumi", within_5ft=False, ranged=True)
    assert not any(label == "Hunter's Mark" for label, _, _ in b.extra)

def test_mark_ends_with_concentration(srd, ranger3):
    ...  # cast, then enc.end_concentration("Fen") → "Fen" not in enc.marks; next hit on goblin-1 has no mark damage

def test_free_cast_without_uses_refused(srd, ranger3):
    ...  # resources_spent={"favored-enemy": 2} → SpellError("No Favored Enemy uses left…"), bonus action and slots unchanged

def test_free_cast_doesnt_count_toward_slot_rule(srd, ranger3):
    ...  # cast Cure Wounds with a slot (Action), then Hunter's Mark free (Bonus Action) the same turn → allowed

def test_move_mark(srd, ranger3):
    ...  # mark goblin-1; kill it (apply_damage 50); next turn move_mark(srd, "goblin-2") → marks["Fen"] == "goblin-2";
         # moving while the target still has HP → ActionError("…0 Hit Points…")

def test_hunters_lore_lists_traits(srd, ranger3):
    ...  # mark a Skeleton (monster index "skeleton") → note "🔎 Skeleton: Vulnerable to bludgeoning; Immune to poison."
```

Write the `...` tests out with concrete FixedRng values. Fen's Yumi: +6 to hit, 1d8+2 piercing, Hunter's Mark 1d6 force. Colossus Slayer (Task 7) is in this fixture too: keep each Task 6 test's target at full HP when it's hit, or account for its 1d8.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: hunter's mark, favored enemy and hunter's lore"`

---

### Task 7: Hunter's Prey — Colossus Slayer and Horde Breaker

**Files:**
- Modify: `src/isekai_dm/combat/ranger.py`, `src/isekai_dm/combat/class_features.py`
- Test: `tests/test_hunters_prey.py`

**Interfaces:**
- Consumes: Tasks 6, 2c-1's once-per-turn set and `_turn_attacks`.
- Produces:
  - **Colossus Slayer** (`hunters_prey == "colossus-slayer"`): `attack_modifiers` adds `("Colossus Slayer", "1d8", None)` on a weapon attack when the target is below its max HP and it hasn't been used this turn. It's marked used only on a hit that dealt it.
  - **Horde Breaker** (`hunters_prey == "horde-breaker"`): `Encounter.horde_breaker(srd, target_id, weapon) -> CombatAttack`.
    - Once on each of the Ranger's own turns.
    - Needs an earlier attack this turn with the same weapon (hit or miss), against a creature not attacked this turn. No action cost.

- [ ] **Step 1: Write the failing tests**

```python
def test_colossus_slayer_on_hurt_target(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [14, 4, 5])
    gobs[0].hp = 9
    a = enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    assert ("Colossus Slayer", 5, "piercing") in a.extra

def test_no_colossus_slayer_at_full_hp_or_twice(srd, ranger3):
    ...  # full-HP target → no extra; two hits on hurt targets in one turn (reset action) → only the first gets it

def test_horde_breaker(srd, ranger3):
    hb = replace(ranger3, hunters_prey="horde-breaker")
    enc, _, gobs = fight(srd, hb, [14, 4, 14, 3])
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    b = enc.horde_breaker(srd, "goblin-2", "Yumi")
    assert b.hit and enc.turns["Fen"].bonus_action

def test_horde_breaker_rules(srd, ranger3):
    ...  # before any attack → ActionError; against goblin-1 again → ActionError("…haven't attacked…");
         # with a different weapon → ActionError("…same weapon…"); a second horde_breaker → ActionError("…once…");
         # a Colossus Slayer ranger → ActionError("…Horde Breaker…")
```

Write the `...` tests out with concrete FixedRng values.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: colossus slayer and horde breaker"`

---

### Task 8: The second party demo

**Files:**
- Modify: `src/isekai_dm/cli.py` (`classes --party {1,2}`, default 1)
- Test: `tests/test_cli.py`

**Interfaces:**
- Produces: `isekai-dm classes --party 2 --seed N`.
  - Lin (Open Hand), Aria (Devotion) and Fen (Hunter, Colossus Slayer) level up from 1 to 3, printing each `level_up_summary`.
  - They fight two Goblin Warriors, a Zombie and a Skeleton.
  - In order: Aria uses Divine Sense on round 1.
  - Fen casts Hunter's Mark free on round 1, shoots with the Yumi each turn, and moves the mark when its target drops.
  - Lin attacks with an Unarmed Strike, then uses Flurry of Blows with Topple while she has Focus, otherwise a Bonus Unarmed Strike.
  - Aria attacks with the Katana, uses Sacred Weapon on round 2, smites on a hit against an Undead (free use first, then slots), and uses Lay on Hands on an ally below half HP.
  - The goblins attack Lin and always Deflect (redirecting to the nearest other enemy); the undead attack Aria.
  - Pick a default seed whose output shows Flurry, Topple, a Deflect, a Smite, Hunter's Mark damage and a party win. Seeds 1–100 run without errors for `--party 1` and `--party 2`.

- [ ] **Step 1: Write the failing test:** `test_party_2_demo_is_reproducible` (same seed → same output; output contains "Flurry", "🛡️", "✨ Aria smites" and "Hunter's Mark"), and keep the existing party-1 test passing.
- [ ] **Step 2: Run to verify it fails.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; both parties run on seeds 1–100. Take the screenshots.
- [ ] **Step 5: Commit.** `git commit -m "feat: monk, paladin and ranger demo"`
