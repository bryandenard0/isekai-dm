# Spellcasting (Phase 1, Plan 2b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Characters of the eight casting classes can learn, prepare and cast SRD 5.2.1 spells of levels 0–3 in and out of combat: spell slots (including Pact Magic), cantrips and their upgrades, spell attacks, saving throws against the caster's DC, healing, upcasting, rituals, concentration (and conditions that end with it), with plain-language explanations.

**Architecture:** Three layers. `rules/spellcasting.py` holds a character's spell choices and slots (persistent, on `Character`). `srd/spell_profiles.py` turns each spell's record and description text into a `SpellProfile` (what the spell does in numbers), with a small reviewed overrides table for spells the text can't express. `combat/spells.py` casts a profile inside an `Encounter`: it checks preparation, action economy and slots, rolls attacks or saves, applies damage, healing and conditions through the combat core, and tracks concentration.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Roll order in tests:** `FixedRng` values are consumed in this order: attack d20 → damage dice → each target's save d20, in target order. Save spells roll damage before saves.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE (Reincarnation, Play, Progression; grimoires are Plan 2c+). Rules source: SRD 5.2.1 "Spells" chapter and Rules Glossary (https://rules.omnisgm.com/en/dnd/srd-5.2/spells/, …/rules-glossary/), class spellcasting text in `srd/data/5e-SRD-Classes.json`, per-level slot and prepared-spell counts in `5e-SRD-Levels.json`.

## Portfolio screenshot checklist (capture during the build)

- [ ] `pytest -q` with every test passing (end of Task 6)
- [ ] `isekai-dm spells` output: a Fire Bolt hit, a Burning Hands with saves, Bless broken by damage (Task 6)
- [ ] The spell-coverage line printed by `pytest tests/test_spell_profiles.py -q -s` (Task 3)

## Global Constraints

- Spellcasting ability per class comes from the data (`spellcasting.spellcasting_ability`): Bard, Paladin, Sorcerer, Warlock = Charisma; Cleric, Druid, Ranger = Wisdom; Wizard = Intelligence. Barbarian, Fighter, Monk, Rogue have none (their subclasses that cast are Plan 2c).
- Spell save DC = 8 + spellcasting ability modifier + Proficiency Bonus. Spell attack modifier = spellcasting ability modifier + Proficiency Bonus.
- Slots, cantrips known and prepared-spell counts per class level come from `5e-SRD-Levels.json` (`spellcasting.spell_slots_level_N`, `cantrips_known`, `prepared_spells`). Never hand-typed.
- **One spell slot per turn:** a creature can expend only one spell slot per turn (e.g. not one with the Magic action and another with a Bonus Action). Cantrips use no slot.
- Casting a spell with a higher slot makes it that level; per-level increases come from the spell's "Using a Higher-Level Spell Slot" text.
- **Cantrip Upgrade:** damage cantrips add one damage die at character levels 5, 11 and 17 (from each cantrip's "Cantrip Upgrade" text); exceptions such as Eldritch Blast (extra beams) come from the overrides table.
- Damage from a spell that hits several targets is rolled once and applied to each (Burning Hands, Fireball); a save for half applies `damage // 2` to targets that succeed.
- **Concentration:** one concentration effect at a time; starting another ends the first; it ends when the caster is Incapacitated or dies; after taking damage the caster makes a Constitution saving throw with DC = max(10, damage // 2), capped at 30. Ending concentration ends the spell's ongoing effects (its conditions are removed).
- Rest recovery: a Long Rest restores all slots; a Short Rest restores Warlock (Pact Magic) slots.
- Changing prepared spells: Cleric, Druid, Wizard — any number after a Long Rest; Paladin, Ranger — one after a Long Rest; Bard, Sorcerer, Warlock — one when gaining a level. Wizards prepare only from their spellbook.
- Ritual: a prepared spell with the ritual tag can be cast as a ritual without a slot (10 minutes longer); out of combat only.
- Spells that have no mechanical effect the engine can compute (most utility spells) still spend the slot and action, start concentration if they have it, and return their rules text for the DM to narrate.
- Out of scope: area templates, range and line of sight (Plan 3 supplies targets), monster spellcasting actions (Plan 2c/6), material component costs and spell foci, multiclassing.

## Review Focus

1. **Spell names typed by the AI or a player** ("fire bolt", "Cure  Wounds", "firebolt"): case and spacing ignored, unknown names raise `SrdLookupError` with suggestions. Pinned in Task 3.
2. **Casting what you can't:** a spell not prepared, a slot level above what the caster has, a slot level below the spell's level, no slots left, a cantrip cast "with a slot". Each raises `SpellError` with a message the player can read, and nothing is spent. Pinned in Task 4.
3. **A spell with a save against a creature that automatically fails** (Hold Person on a Stunned target; Burning Hands on an Unconscious target). Expected: auto-fail, no roll, with the reason in the result. Pinned in Task 4.
4. **Concentration edge cases:** the caster takes 0 damage (no save), takes 70 damage (DC 30, not 35), is knocked unconscious (concentration ends without a save), recasts the same concentration spell (the old one ends first). Pinned in Task 5.
5. **Healing a dead target or a monster at full HP** with Cure Wounds: no HP change, a note, slot still spent (the spell was cast). Pinned in Task 4.

---

### Task 1: Spell state on the Character, slots and rests

**Files:**
- Modify: `src/isekai_dm/rules/character.py` (new fields), `src/isekai_dm/rules/rest.py` (slot recovery)
- Create: `src/isekai_dm/rules/spellcasting.py`
- Test: `tests/test_spellcasting.py`, `tests/conftest.py` (fixtures `rin` — Wizard, `sora` — Cleric)

**Interfaces:**
- Produces on `Character` (defaults, old saves still load): `cantrips: tuple[str, ...] = ()`, `prepared_spells: tuple[str, ...] = ()`, `spellbook: tuple[str, ...] = ()`, `slots_expended: dict[int, int] = field(default_factory=dict)`. `to_dict` writes `slots_expended` keys as strings; `from_dict` turns them back into ints.
- Produces in `spellcasting.py`: `class SpellError(ValueError)`; `def casting_ability(srd, ch) -> str | None`; `def spell_save_dc(srd, ch) -> int`; `def spell_attack_bonus(srd, ch) -> int`; `def max_slots(srd, ch) -> dict[int, int]` (only levels with at least one slot); `def slots_left(srd, ch) -> dict[int, int]`; `def expend_slot(srd, ch, level: int) -> Character` (new Character; `SpellError` when none left at that level); `def is_pact_caster(ch) -> bool` (Warlock).
- `long_rest` also clears `slots_expended`; `short_rest` clears it for Warlocks.
- Fixtures: `rin` = Wizard, Elf, Sage, scores `{"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10}`, increase `{"int": 2, "con": 1}`, class skills `["Investigation", "Medicine"]` → Int 17, Con 14, HP 8. `sora` = Cleric, Human, Acolyte, scores `{"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12}`, increase `{"wis": 2, "cha": 1}`, class skills `["Medicine", "Persuasion"]`, armor `"chain-shirt"`, shield → Wis 17. Spell choices are added in Task 2.

- [ ] **Step 1: Write the failing tests**

```python
def test_dc_and_attack(srd, rin, sora, kaito):
    assert (spell_save_dc(srd, rin), spell_attack_bonus(srd, rin)) == (13, 5)
    assert (casting_ability(srd, sora), spell_save_dc(srd, sora)) == ("wis", 13)
    assert casting_ability(srd, kaito) is None

def test_slots_by_level(srd, rin):
    assert max_slots(srd, rin) == {1: 2}
    assert max_slots(srd, replace(rin, level=3)) == {1: 4, 2: 2}

def test_warlock_pact_slots(srd):
    w = warlock(srd, level=3)                     # helper in the test file builds a level-3 Warlock
    assert max_slots(srd, w) == {2: 2} and is_pact_caster(w)

def test_expend_and_run_out(srd, rin):
    r = expend_slot(srd, expend_slot(srd, rin, 1), 1)
    assert slots_left(srd, r) == {1: 0}
    with pytest.raises(SpellError, match="no level 1 spell slots left"):
        expend_slot(srd, r, 1)
    with pytest.raises(SpellError):
        expend_slot(srd, rin, 2)

def test_rests_restore_slots(srd, rin):
    spent = expend_slot(srd, rin, 1)
    assert slots_left(srd, short_rest(srd, spent, dice=0, rng=FixedRng([])).character) == {1: 1}
    assert slots_left(srd, long_rest(spent).character) == {1: 2}
    w = expend_slot(srd, warlock(srd, level=3), 2)
    assert slots_left(srd, short_rest(srd, w, dice=0, rng=FixedRng([])).character) == {2: 2}

def test_slot_state_round_trips(srd, rin):
    spent = expend_slot(srd, rin, 1)
    assert Character.from_dict(json.loads(json.dumps(spent.to_dict()))) == spent
```

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_spellcasting.py -v` → FAIL.
- [ ] **Step 3: Implement** the fields, `spellcasting.py` and the rest changes.
- [ ] **Step 4: Run to verify they pass**, then `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: spell slots, spell DC and attack bonus, slot recovery on rests"`

---

### Task 2: Choosing and changing spells

**Files:**
- Modify: `src/isekai_dm/rules/spellcasting.py`, `src/isekai_dm/srd/loader.py` (add `spell(name)` and `spells()`)
- Test: `tests/test_spell_choices.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `def class_spells(srd, class_index: str, max_level: int) -> list[dict]` (spells whose `classes` include the class, level ≤ `max_level`); `def max_spell_level(srd, ch) -> int` (highest slot level the character has; 0 if none); `def choose_spells(srd, ch, *, cantrips: list[str], prepared: list[str], spellbook: list[str] | None = None) -> Character` (initial choice at creation; raises `CreationError`); `def change_prepared(srd, ch, prepared: list[str], *, occasion: str) -> Character` where `occasion` ∈ {"long_rest", "level_up"} (raises `SpellError` when the class's swap limit or occasion is broken).
- Rules pinned here: cantrips count = `cantrips_known`, prepared count = `prepared_spells` (both from the class level); every spell must be on the class list; cantrips must be level 0; prepared spells must be level 1 up to `max_spell_level`; Wizards must give a `spellbook` of exactly 6 level-1 Wizard spells at level 1 and prepare only from it; non-Wizards must not give a spellbook. Swap limits as in Global Constraints (count the spells not in the old list).

- [ ] **Step 1: Write the failing tests**

```python
WIZ_BOOK = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]

def test_wizard_choices(srd, rin):
    w = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                      prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)
    assert w.cantrips == ("fire-bolt", "light", "mage-hand") and len(w.spellbook) == 6

def test_wrong_class_spell(srd, rin):
    with pytest.raises(CreationError, match="Cure Wounds isn't a Wizard spell"):
        choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                      prepared=["Cure Wounds", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)

def test_spell_level_too_high(srd, rin):
    with pytest.raises(CreationError, match="level 3"):
        choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                      prepared=["Fireball", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)

def test_wizard_prepares_only_from_spellbook(srd, rin):
    with pytest.raises(CreationError, match="spellbook"):
        choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                      prepared=["Thunderwave", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)

def test_counts_enforced(srd, sora):
    with pytest.raises(CreationError, match="3 cantrips"):
        choose_spells(srd, sora, cantrips=["Sacred Flame"], prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])

def test_cleric_swaps_any_after_long_rest(srd, cleric_with_spells):
    c = change_prepared(srd, cleric_with_spells, ["Shield of Faith", "Command", "Guiding Bolt", "Healing Word"], occasion="long_rest")
    assert "shield-of-faith" in c.prepared_spells

def test_warlock_swaps_one_only_on_level_up(srd, warlock_with_spells):
    with pytest.raises(SpellError, match="level"):
        change_prepared(srd, warlock_with_spells, ["Hex", "Bane"], occasion="long_rest")
    with pytest.raises(SpellError, match="one spell"):
        change_prepared(srd, warlock_with_spells, ["Bane", "Charm Person"], occasion="level_up")
    assert "bane" in change_prepared(srd, warlock_with_spells, ["Hex", "Bane"], occasion="level_up").prepared_spells
```

`cleric_with_spells` and `warlock_with_spells` are fixtures in this test file built with `choose_spells`: Sora with cantrips Sacred Flame, Guidance, Spare the Dying and prepared Bless, Cure Wounds, Guiding Bolt, Healing Word; a level-1 Warlock (2 cantrips, 2 prepared, per the Levels data) with cantrips Eldritch Blast, Minor Illusion and prepared Hex, Hellish Rebuke.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.** Spell names go through `Srd.spell` (same lookup table pattern) and are stored as indexes.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: choosing and changing spells by the 2024 rules"`

---

### Task 3: Spell profiles — what each spell does in numbers

**Files:**
- Create: `src/isekai_dm/srd/spell_profiles.py`
- Test: `tests/test_spell_profiles.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class SpellProfile: index: str; name: str; level: int; casting: str  # "action" | "bonus_action" | "reaction" | "long"; concentration: bool; ritual: bool; kind: str  # "attack" | "save" | "heal" | "auto_damage" | "utility"; attack: str | None  # "melee" | "ranged"; save_ability: str | None; dice: str | None  # e.g. "3d6"; damage_type: str | None; add_mod: bool  # spellcasting modifier added (Cure Wounds); half_on_success: bool; per_slot: str | None  # dice added per slot level above `level`; cantrip_die: str | None  # die added at 5/11/17; conditions_on_fail: tuple[str, ...]; repeat_save: bool  # target repeats the save at the end of each of its turns; projectiles: int = 1; per_slot_projectiles: int = 0; rules_text: str`;
  `def spell_profile(srd, name: str) -> SpellProfile`; `def damage_dice(p: SpellProfile, *, slot_level: int, character_level: int) -> str | None` (final dice for one projectile/target after upcasting and cantrip upgrade);
  `OVERRIDES: dict[str, dict]` — field overrides keyed by spell index, each with a one-line comment quoting the rule it encodes.
- Rules pinned here, from the description text: `kind` = "attack" when the data has `attack_type`; else "save" when the text says "<Ability> saving throw"; else "heal" when it says "regains … Hit Points equal to <dice>"; else "auto_damage" when an override says so (Magic Missile); else "utility". `casting` from `casting_time` ("Action" → action, "Bonus Action" → bonus_action, starts with "Reaction" → reaction, otherwise long). `dice`/`damage_type` from `damage.damage_at_slot_level[str(level)]` when present, else the first "NdM <Type> damage" in the text; healing dice from the "Hit Points equal to NdM" phrase with `add_mod` when followed by "plus your spellcasting ability modifier". `half_on_success` when the text says "half as much damage". `per_slot` from "increases by NdM for each spell slot level above N" (damage or healing). `cantrip_die` from "Cantrip Upgrade. The damage increases by NdM". `conditions_on_fail` = every standard condition named as "has the <Condition> condition" in a save spell. `repeat_save` when the text says the target "repeats the save at the end of each of its turns".
- `OVERRIDES` must at least contain: `magic-missile` (kind auto_damage, dice "1d4+1", force, projectiles 3, per_slot_projectiles 1, per_slot None), `eldritch-blast` (cantrip_die None; extra beams at 5/11/17 handled by `projectiles` growth: 2 at level 5 — encode as `beams_at_upgrade: True` and grow projectiles in `damage_dice`' sibling `projectile_count(p, slot_level, character_level) -> int`, also exported), `scorching-ray` (projectiles 3, per_slot_projectiles 1, kind attack, dice "2d6", fire). Add further overrides only where Step 4's coverage test finds a spell the text rules mis-read; each with its quoted rule.

- [ ] **Step 1: Write the failing tests**

```python
def test_fire_bolt(srd):
    p = spell_profile(srd, "fire bolt")
    assert (p.kind, p.attack, p.dice, p.damage_type, p.cantrip_die, p.casting) == ("attack", "ranged", "1d10", "fire", "1d10", "action")
    assert damage_dice(p, slot_level=0, character_level=5) == "2d10"

def test_sacred_flame_save(srd):
    p = spell_profile(srd, "Sacred Flame")
    assert (p.kind, p.save_ability, p.dice, p.damage_type, p.half_on_success) == ("save", "dex", "1d8", "radiant", False)

def test_burning_hands_upcast(srd):
    p = spell_profile(srd, "burning-hands")
    assert (p.save_ability, p.half_on_success, p.per_slot) == ("dex", True, "1d6")
    assert damage_dice(p, slot_level=3, character_level=5) == "5d6"

def test_cure_wounds(srd):
    p = spell_profile(srd, "Cure Wounds")
    assert (p.kind, p.dice, p.add_mod, p.per_slot) == ("heal", "2d8", True, "2d8")

def test_healing_word_is_bonus_action(srd):
    assert spell_profile(srd, "healing word").casting == "bonus_action"

def test_hold_person(srd):
    p = spell_profile(srd, "Hold Person")
    assert (p.kind, p.save_ability, p.conditions_on_fail, p.concentration, p.repeat_save) == ("save", "wis", ("paralyzed",), True, True)

def test_bless_is_utility_with_concentration(srd):
    p = spell_profile(srd, "Bless")
    assert (p.kind, p.concentration) == ("utility", True) and "1d4" in p.rules_text

def test_magic_missile_override(srd):
    p = spell_profile(srd, "Magic Missile")
    assert (p.kind, p.dice, p.projectiles) == ("auto_damage", "1d4+1", 3)
    assert projectile_count(p, slot_level=2, character_level=3) == 4

def test_eldritch_blast_beams(srd):
    p = spell_profile(srd, "Eldritch Blast")
    assert (projectile_count(p, slot_level=0, character_level=1), projectile_count(p, slot_level=0, character_level=5)) == (1, 2)
    assert damage_dice(p, slot_level=0, character_level=5) == "1d10"

def test_unknown_spell_suggests(srd):
    with pytest.raises(SrdLookupError) as e:
        spell_profile(srd, "firebolt")
    assert "fire-bolt" in str(e.value)

def test_every_low_level_spell_has_a_profile(srd, capsys):
    counts = Counter(spell_profile(srd, s["index"]).kind for s in srd.spells() if s["level"] <= 3)
    with capsys.disabled():
        print(f"\nSpell coverage, levels 0-3: {dict(counts)}")
    assert sum(counts.values()) == 183

def test_numeric_spells_are_not_utility(srd):
    for s in srd.spells():
        if s["level"] <= 3 and (s.get("damage") or s.get("attack_type")):
            p = spell_profile(srd, s["index"])
            assert p.kind != "utility" and p.dice, s["index"]
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement** `spell_profiles.py` and `Srd.spell`/`Srd.spells` if Task 2 did not already.
- [ ] **Step 4: Run to verify they pass.** For every spell `test_numeric_spells_are_not_utility` reports, read its text and either fix a parsing rule (if it is a pattern several spells share) or add an override with its quoted rule. `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: spell profiles parsed from SRD text, with reviewed overrides"`

---

### Task 4: Casting spells in a fight

**Files:**
- Create: `src/isekai_dm/combat/spells.py`
- Modify: `src/isekai_dm/combat/encounter.py` (add `cast`, track the slot spent this turn), `src/isekai_dm/combat/combatant.py` (add `combatant_save`)
- Test: `tests/test_casting.py`

**Interfaces:**
- Consumes: Tasks 1–3; combat core (`attack_context`, `save_context`, `d20_penalty`, `apply_hit`, `heal`, `add_condition`, `require_can_act`, `ActionError`).
- Produces: in `combatant.py`, `@dataclass(frozen=True) class SaveResult: combatant_id: str; ability: str; dc: int; roll: RollResult | None; total: int; success: bool; auto_fail: bool; reasons: tuple[str, ...]` and `def combatant_save(c, ability: str, dc: int, rng, *, dodging: bool = False) -> SaveResult` (uses `save_bonuses`, `save_context`, Exhaustion penalty; auto-fail rolls nothing);
  in `spells.py`, `@dataclass(frozen=True) class TargetOutcome: target_id: str; hit: bool | None; critical: bool; save: SaveResult | None; damage: DamageReport | None; healed: int; conditions: tuple[str, ...]; notes: tuple[str, ...]`, `@dataclass(frozen=True) class SpellResult: caster_id: str; spell: SpellProfile; slot_level: int  # 0 for cantrips; outcomes: tuple[TargetOutcome, ...]; damage_roll: RollResult | None; concentration_started: bool; concentration_ended: str | None  # index of a spell it replaced; notes: tuple[str, ...]`;
  `Encounter.cast(srd, spell: str, *, targets: list[str], slot_level: int | None = None, within_5ft: bool = False) -> SpellResult` (`slot_level=None` means the spell's own level; cantrips must not pass one).
- Rules pinned here: the caster must be a character combatant whose `Character` has the spell as a cantrip or prepared (`SpellError` otherwise); `casting` "action" spends the Action, "bonus_action" the Bonus Action, "reaction" the Reaction, "long" raises `SpellError("…takes longer than a turn…")`; a slot spell checks the one-slot-per-turn rule (`Encounter` remembers who expended a slot this turn) and expends the slot on the caster's `Character` (the combatant's `character` is replaced with the updated one); nothing is spent when any check fails. Attack spells: one spell attack per target per projectile with `attack_context` (ranged spells pass `ranged=True`), crit doubles dice. Save spells: roll damage once, then each target's `combatant_save` in the order given; full damage on a failure, `//2` on a success when `half_on_success`, none otherwise; `conditions_on_fail` added on a failure. Heal: `dice` (+ modifier when `add_mod`) per target via `heal`; a dead target heals 0 with the note "… is dead.". Auto damage (Magic Missile): each projectile hits, assigned round-robin over the targets given. Utility: no rolls; `notes` carries `rules_text`.

- [ ] **Step 1: Write the failing tests** (a module helper builds an `Encounter` with Rin or Sora first in initiative and one or two Goblin Warriors, using `FixedRng` initiative values that put the caster first)

```python
def test_fire_bolt_hits(srd, rin_caster):
    enc, rin, goblins = rin_caster(rng_after_initiative=[12, 7])
    r = enc.cast(srd, "Fire Bolt", targets=["goblin-1"])
    assert (r.slot_level, r.outcomes[0].hit, r.outcomes[0].damage.taken, goblins[0].hp) == (0, True, 7, 3)

def test_burning_hands_one_roll_two_saves(srd, rin_caster):
    enc, rin, goblins = rin_caster(rng_after_initiative=[3, 4, 5, 15, 5], goblins=2)   # 3d6=12; saves 15+2 pass, 5+2 fail
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1", "goblin-2"])
    assert [o.damage.taken for o in r.outcomes] == [6, 12] and goblins[1].dead
    assert slots_left(srd, enc.combatants["Rin"].character) == {1: 1}

def test_one_slot_per_turn(srd, sora_caster):
    enc, sora, goblins = sora_caster(rng_after_initiative=[15, 2, 2, 2, 2])   # Guiding Bolt 15+5 hits, 4d6
    enc.cast(srd, "Guiding Bolt", targets=["goblin-1"])
    with pytest.raises(SpellError, match="one spell slot per turn"):
        enc.cast(srd, "Healing Word", targets=["Sora"])

def test_cantrip_plus_bonus_action_slot_is_fine(srd, sora_caster):
    enc, sora, goblins = sora_caster(rng_after_initiative=[4, 1, 2, 3])   # Sacred Flame 1d8=4, save 1; Healing Word 2d4=2+3
    enc.cast(srd, "Sacred Flame", targets=["goblin-1"])
    enc.cast(srd, "Healing Word", targets=["Sora"])

def test_not_prepared_spends_nothing(srd, rin_caster):
    enc, rin, _ = rin_caster(rng_after_initiative=[])
    with pytest.raises(SpellError, match="not prepared"):
        enc.cast(srd, "Fireball", targets=["goblin-1"], slot_level=3)
    assert enc.turns["Rin"].action and slots_left(srd, enc.combatants["Rin"].character) == {1: 2}

def test_slot_errors(srd, rin_caster):
    enc, _, _ = rin_caster(rng_after_initiative=[])
    with pytest.raises(SpellError):
        enc.cast(srd, "Magic Missile", targets=["goblin-1"], slot_level=2)     # no level 2 slots
    with pytest.raises(SpellError):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"], slot_level=1)         # cantrips use no slot

def test_magic_missile_never_misses(srd, rin_caster):
    enc, _, goblins = rin_caster(rng_after_initiative=[1, 1, 1])
    r = enc.cast(srd, "Magic Missile", targets=["goblin-1"])
    assert sum(o.damage.taken for o in r.outcomes if o.damage) == 6

def test_save_auto_fail_on_stunned(srd, sora_caster):
    enc, sora, goblins = sora_caster(rng_after_initiative=[], level=3)   # level 3 Sora prepares Hold Person
    add_condition(goblins[0], "stunned")
    r = enc.cast(srd, "Hold Person", targets=["goblin-1"])
    assert r.outcomes[0].save.auto_fail and "paralyzed" in goblins[0].conditions

def test_cure_wounds_and_dead_target(srd, sora_caster, kaito):
    enc, sora, goblins = sora_caster(rng_after_initiative=[3, 4], party=[kaito])
    apply_damage(enc.combatants["Kaito"], 10, "slashing")
    r = enc.cast(srd, "Cure Wounds", targets=["Kaito"])
    assert r.outcomes[0].healed == 10 and enc.combatants["Kaito"].conscious     # 3+4+3 = 10
```

  Plus `test_healing_a_dead_target_spends_the_slot` (dead goblin as target: `healed == 0`, note contains "is dead", slot spent).

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement** `combatant_save`, `spells.py` and `Encounter.cast`.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: casting attack, save, healing and utility spells in a fight"`

---

### Task 5: Concentration

**Files:**
- Modify: `src/isekai_dm/combat/encounter.py`, `src/isekai_dm/combat/spells.py`
- Test: `tests/test_concentration.py`

**Interfaces:**
- Consumes: Task 4.
- Produces: `@dataclass class Concentration: caster_id: str; spell: str; effects: list[tuple[str, str]]  # (target_id, condition)`; `Encounter.concentration: dict[str, Concentration]`; `Encounter.end_concentration(caster_id: str, reason: str) -> list[str]` (removes the spell's conditions; returns notes); `Encounter.after_damage(target_id: str, report: DamageReport) -> list[str]` (called by `attack` and `cast` for every damaged combatant: concentration save, or end on Incapacitated/death); repeat saves in `end_turn` for conditions from `repeat_save` spells (the creature whose turn ends rolls its save against the stored DC; success removes the condition).
- Rules pinned here: as in Global Constraints. DC = `min(30, max(10, report.taken // 2))`; no save when `report.taken == 0`; `start_turn`/`attack`/`cast` results carry the notes (`SpellResult.notes`, and `CombatAttack` gains `notes: tuple[str, ...] = ()`).

- [ ] **Step 1: Write the failing tests** — `test_new_concentration_ends_old` (Bless then Hold Person: Bless ends, `concentration_ended == "bless"`), `test_damage_forces_con_save` (12 damage → DC 10; roll 5 + Sora's Con save +2 = 7 fails → Hold Person's Paralyzed removed from its target), `test_zero_damage_no_save` (temp HP absorb all: no roll consumed), `test_huge_damage_caps_dc_at_30` (70 damage on a tough target: the note says "DC 30"), `test_unconscious_caster_drops_concentration` (no roll consumed), `test_repeat_save_ends_paralysis` (goblin held; at the end of the goblin's turn it saves with roll 15: 15 − 1 = 14 ≥ 13 → condition removed), `test_recast_same_spell_restarts` (Bless twice: one entry, a note that the first ended).
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: concentration and repeat saves"`

---

### Task 6: Rituals, explanations and the spells demo

**Files:**
- Modify: `src/isekai_dm/rules/spellcasting.py` (ritual), `src/isekai_dm/cli.py` (`spells --seed INT`)
- Create: `src/isekai_dm/present/spell_explain.py`
- Test: `tests/test_spell_explain.py`, `tests/test_cli.py` (one test)

**Interfaces:**
- Produces: `def cast_ritual(srd, ch, spell: str) -> SpellProfile` (prepared + ritual tag, else `SpellError`; no slot spent); `def explain_spell(r: SpellResult, names: dict[str, str]) -> str`.
- Exact copy pinned here: header `"✨ Rin casts Burning Hands (level 1 slot)."` / cantrip `"✨ Rin casts Fire Bolt (cantrip)."`; spell attack line like weapon attacks, `"→ Goblin 1: 12 + 5 = 17 vs AC 15. Hit for 7 fire damage."`; save line `"→ Goblin 1: Dexterity save 17 vs DC 13. Success: half damage, 6 fire."` / `"… Failure: 12 fire damage. Goblin 2 is defeated."`; auto-fail `"→ Goblin 1 automatically fails (Stunned)."`; healing `"→ Kaito regains 10 HP."`; concentration `"🔮 Sora is concentrating on Bless."`, `"🔮 Sora's concentration breaks: Bless ends."`; slots left `"Slots left: level 1 ●○"` (● available, ○ spent, one group per slot level).
- `spells` demo: Rin (Wizard) and Sora (Cleric, level 3) against three Goblin Warriors: Rin casts Fire Bolt then Burning Hands on two goblins; Sora casts Bless on the party, takes a goblin hit and rolls concentration, then casts Healing Word; prints with `explain_spell` and the Task 7 combat lines from Plan 2a; reproducible with `--seed`.

- [ ] **Step 1: Write the failing tests** — one per pinned string, `test_ritual_needs_prepared_and_tag` (Detect Magic prepared → returns its profile, no slot spent; Shield → `SpellError` "not a ritual"), and `test_spells_demo_is_reproducible` (same seed → same output; contains "✨" and "Slots left").
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; `isekai-dm spells --seed 2` prints the demo. Take the screenshots.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat: rituals, spell explanations and spells demo"`
