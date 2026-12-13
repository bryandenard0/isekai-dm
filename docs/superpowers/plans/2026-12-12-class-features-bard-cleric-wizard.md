# Class Features, Part 3 (Phase 1, Plan 2c-3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Full casters level from 1 to 3 with their real spell growth. Bards, Clerics and Wizards also get their level 1–3 class and subclass features (College of Lore, Life Domain, Evoker), both out of combat and in a fight.

**Architecture:** Same shape as Plan 2c-1/2c-2. `rules/features.py` and `rules/levelup.py` take the new choices. Resources move to a per-class table. `rules/derived.py` and `rules/resolve.py` fold in Jack of All Trades and Thaumaturge. Fight features are mixins: `combat/bard.py`, `combat/cleric.py`, `combat/wizard.py`. Out-of-combat features (Arcane Recovery, Ritual Adept) are rules functions.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE. Rules: SRD 5.2.1 feature text in `5e-SRD-Features.json`:
- Bard: bard-bardic-inspiration, bard-expertise, bard-jack-of-all-trades, lore-bonus-proficiencies, lore-cutting-words.
- Cleric: cleric-divine-order, cleric-channel-divinity, life-disciple-of-life, life-domain-spells, life-preserve-life.
- Wizard: wizard-arcane-recovery, wizard-ritual-adept, wizard-scholar, evoker-evocation-savant, evoker-potent-cantrip.
- Spellcasting: the *-spellcasting features for prepared-spell and spellbook growth.

**Next plan (2c-4):** Druid (Primal Order, Wild Shape, Wild Companion, Circle of the Land), Sorcerer (Innate Sorcery, Font of Magic, Metamagic, Draconic Sorcery) and Warlock (Eldritch Invocations at levels 1–3, Magical Cunning, Fiend Patron). This plan's level-up rules already cover their spell growth.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm classes --party 3`: Bardic Inspiration turning a miss into a hit, Cutting Words, Turn Undead, Preserve Life, Potent Cantrip (Task 7)
- [ ] `pytest -q` all green (end of Task 7)

## Global Constraints

- **Spell growth on level-up (all six full casters):**
  - When the new level's `prepared_spells` or `cantrips_known` is higher, `level_up` requires `prepared` (and `cantrips` if cantrips grow). They're checked by 2b's rules plus this plan's always-prepared spells.
  - A Wizard also adds exactly 2 Wizard spells to the spellbook per level (`spellbook_add`), each of a level the Wizard has slots for.
  - Missing or wrong lists raise `CreationError`, and the character is unchanged.
- **Choices by class level** (added to 2c-1's `LEVEL_CHOICES`):
  - Cleric 1: Divine Order, `order` ∈ {"protector", "thaumaturge"}. Cleric 3: subclass.
  - Bard 2: Expertise in 2 proficient skills. Bard 3: subclass; College of Lore adds 3 new skill proficiencies (`bonus_skills`).
  - Wizard 2: Scholar, Expertise in 1 proficient skill among Arcana, History, Investigation, Medicine, Nature, Religion. Wizard 3: subclass; Evoker adds 2 Evocation-school Wizard spells of level ≤ 2 to the spellbook free (`savant`).
- **Divine Order:**
  - Protector adds `martial-weapons` to weapon proficiencies (Heavy armor training isn't tracked yet; noted).
  - Thaumaturge allows one extra cantrip (in `choose_spells`), and Intelligence (Arcana or Religion) checks get `("Thaumaturge", max(1, Wis modifier))`.
- **Jack of All Trades** (Bard 2+): an ability check with a skill the character lacks proficiency in adds `("Jack of All Trades", PB // 2)`.
- **Always prepared:** Life Domain 3+ has Aid, Bless, Cure Wounds and Lesser Restoration (added to 2c-1's `_ALWAYS_PREPARED`).
- **Resources** (extend 2c-1's table; one key can belong to several classes):

  | key | class, level | max | Short Rest restores |
  |---|---|---|---|
  | bardic-inspiration | Bard 1+ | max(1, Cha modifier) | none |
  | channel-divinity | Cleric 2+ (Paladin 3+ as before) | channel_divinity_charges | 1 |
  | arcane-recovery | Wizard 1+ | 1 | none |
- **Bardic Inspiration:**
  - Bonus Action, given to another creature; a creature holds at most one die. The die is the Levels `bardic_inspiration_die` (d6 at levels 1–4).
  - The holder adds it only after failing a D20 Test (attack roll, saving throw or ability check), and it is spent then. Held dice persist across turns for the whole fight (the one-hour limit isn't tracked).
- **Cutting Words:** a Reaction that spends a Bardic Inspiration use when a creature the Bard can see hits with an attack roll or rolls damage. Roll the die and subtract it from that attack roll (possibly turning the hit into a miss) or from its damage.
- **Cleric Channel Divinity DC** = the Cleric's spell save DC.
  - **Divine Spark** (Magic action): 1d8 + Wisdom modifier; either heal a creature, or the target makes a Con save and takes that much Necrotic or Radiant damage (half on a success).
  - **Turn Undead** (Magic action): each chosen Undead makes a Wis save; on a fail it is Frightened and Incapacitated. This ends for that creature when it takes damage, or for all of them when the Cleric is Incapacitated or dies.
- **Disciple of Life:** a healing spell cast with a slot heals each target 2 + slot level more.
- **Preserve Life** (Magic action, Channel Divinity): split up to 5 × Cleric level HP among Bloodied creatures (HP ≤ half max), raising none above half its max.
- **Arcane Recovery:** once per Long Rest, after a Short Rest. Regain expended slots whose levels add up to at most ceil(Wizard level / 2), each slot level ≤ 5.
- **Ritual Adept:** a Wizard casts a Ritual spell from the spellbook without preparing it.
- **Potent Cantrip:** when a Wizard cantrip misses with its attack roll or the target succeeds on its save, the target takes half its damage (rounded down) and no other effect.
- Every feature checks everything before spending anything. Combat failures raise `ActionError` or `SpellError`; creation failures raise `CreationError`.

## Review Focus

1. **Full-caster level-up mistakes:**
   - A missing `prepared` list when the count grows, or a list with the wrong count.
   - Wizard spellbook additions that are missing, not Wizard spells, or above the Wizard's slot level.
   - Savant spells that aren't Evocation or are above level 2.
   - Lore skills the Bard already has.
   - A Scholar skill that isn't proficient or isn't on the list.
   - Expected for all: `CreationError`, character unchanged. Pinned in Task 1.
2. **Bardic Inspiration holding and use.**
   - The Bard can't inspire themselves, and a creature can't hold two dice.
   - The die is used only on a failure, is spent exactly once, and stays held across turns.
   - Pinned in Task 3.
3. **Turn Undead lifecycle.**
   - Non-Undead targets are refused.
   - A turned Undead that takes damage is freed (both conditions removed).
   - All turned creatures are freed when the Cleric is Incapacitated.
   - Pinned in Task 4.
4. **Preserve Life limits.**
   - Only Bloodied creatures, never above half max HP, a total ≤ 5 × level, dead creatures refused.
   - Pinned in Task 5.
5. **Arcane Recovery limits.**
   - Once per Long Rest, the combined level cap, only expended slots, and old saves loading.
   - Pinned in Task 6.

---

### Task 1: Full-caster choices and level-up spell growth

**Files:**
- Modify: `src/isekai_dm/rules/character.py` (field `order: str | None = None`), `src/isekai_dm/rules/features.py` (choices table, `choose_class_options(..., order=None)`), `src/isekai_dm/rules/levelup.py` (`level_up(..., cantrips=None, spellbook_add=None, bonus_skills=(), savant=())`), `src/isekai_dm/rules/spellcasting.py` (Thaumaturge extra cantrip; Life Domain always-prepared), `src/isekai_dm/rules/resolve.py` and `src/isekai_dm/rules/derived.py` (Jack of All Trades, Thaumaturge parts)
- Test: `tests/test_full_caster_levelup.py`; fixture `mei` in `tests/conftest.py`:
  - Bard, Human, Acolyte. Scores `{"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15}`, increase `{"cha": 2, "wis": 1}`, class skills `["Performance", "Persuasion", "Deception"]`, weapons `("Kunai",)`, leather armor. Cha 17 (+3).
  - Plus `mei1` = Mei with `choose_spells(cantrips=["Vicious Mockery", "Light"], prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray"])`.

**Interfaces:**
- Consumes: 2b `choose_spells`, `change_prepared`; 2c-1 `apply_choices`, `LEVEL_CHOICES`, `level_up`.
- Produces:
  - The new `level_up` parameters (Global Constraints).
  - `choose_class_options(srd, ch, ..., order=...)` for Cleric level 1.
  - `def spellbook_slots_ok(srd, ch, spells) -> None` (raises `CreationError`).

- [ ] **Step 1: Write the failing tests**

```python
def test_cleric_order_choices(srd, sora):
    p = choose_class_options(srd, sora, order="Protector")
    assert p.order == "protector" and "martial-weapons" in p.weapon_proficiencies
    with pytest.raises(CreationError, match="Divine Order"):
        choose_class_options(srd, sora)

def test_thaumaturge_extra_cantrip_and_check_bonus(srd, sora):
    t = choose_class_options(srd, sora, order="thaumaturge")
    t = choose_spells(srd, t, cantrips=["Sacred Flame", "Guidance", "Spare the Dying", "Light"],
                      prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])
    r = ability_check(srd, t, "int", skill="Religion", dc=10, rng=FixedRng([5]))
    assert ("Thaumaturge", 3) in r.parts

def test_cleric_grows_prepared_list(srd, cleric1):          # cleric1: Sora, Protector, 4 prepared
    c2 = level_up(srd, cleric1, prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Command"])
    with pytest.raises(CreationError, match="prepare"):
        level_up(srd, c2, subclass="Life Domain")
    c3 = level_up(srd, c2, subclass="Life Domain",
                  prepared=["Bless", "Guiding Bolt", "Healing Word", "Command", "Spiritual Weapon", "Hold Person"])
    assert {"aid", "bless", "cure-wounds", "lesser-restoration"} <= set(always_prepared(srd, c3))

def test_wizard_spellbook_grows(srd, wizard1):              # wizard1: Rin with the 2b spellbook, 4 prepared
    w2 = level_up(srd, wizard1, spellbook_add=["Thunderwave", "Feather Fall"], expertise=["Investigation"],
                  prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])
    assert len(w2.spellbook) == 8 and w2.expertise == frozenset({"investigation"})
    six = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Shatter", "Scorching Ray"]
    with pytest.raises(CreationError, match="spellbook"):                     # only one new spell
        level_up(srd, w2, subclass="Evoker", spellbook_add=["Shatter"], savant=["Scorching Ray", "Acid Arrow"],
                 prepared=six)
    with pytest.raises(CreationError, match="Evocation"):                     # Misty Step is Conjuration
        level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Shatter"],
                 savant=["Misty Step", "Acid Arrow"], prepared=six)
    w3 = level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Shatter"],
                  savant=["Scorching Ray", "Acid Arrow"], prepared=six)
    assert {"scorching-ray", "acid-arrow", "misty-step", "shatter"} <= set(w3.spellbook) and len(w3.spellbook) == 12
```

```python
def test_scholar_needs_listed_proficient_skill(srd, wizard1):
    with pytest.raises(CreationError, match="Scholar"):
        level_up(srd, wizard1, spellbook_add=["Thunderwave", "Feather Fall"], expertise=["Perception"],
                 prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])

def test_bard_expertise_jack_and_lore(srd, mei1):
    b2 = level_up(srd, mei1, expertise=["Performance", "Persuasion"],
                  prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave"])
    r = ability_check(srd, b2, "str", skill="Athletics", dc=10, rng=FixedRng([5]))
    assert ("Jack of All Trades", 1) in r.parts
    assert ("Jack of All Trades", 1) not in ability_check(srd, b2, "cha", skill="Deception", dc=10,
                                                         rng=FixedRng([5])).parts
    b3 = level_up(srd, b2, subclass="College of Lore", bonus_skills=["Arcana", "History", "Nature"],
                  prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave",
                            "Hold Person"])
    assert {"arcana", "history", "nature"} <= b3.skill_proficiencies
    with pytest.raises(CreationError, match="already"):                       # Mei already has Deception
        level_up(srd, b2, subclass="College of Lore", bonus_skills=["Deception", "History", "Nature"],
                 prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave",
                           "Hold Person"])
```

Fixtures in this file:
- `cleric1` = Sora + Protector + `choose_spells(cantrips=["Sacred Flame", "Guidance", "Spare the Dying"], prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])`.
- `wizard1` = Rin + 2b's `WIZ_BOOK` choice.

Note that a Life Domain Cleric's always-prepared Bless and Cure Wounds don't count toward the 6.

- [ ] **Step 2: Run to verify they fail.** `pytest tests/test_full_caster_levelup.py -v` → FAIL.
- [ ] **Step 3: Implement.** Keep `level_up` all-or-nothing: build the new character fully, then return it.
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass. Existing 2c-1 tests that leveled Sora or Rin without lists get `prepared=` lists (ledger a ruling).
- [ ] **Step 5: Commit.** `git commit -m "feat: full-caster level-up spell growth, divine order, scholar, lore and savant choices"`

---

### Task 2: Resources for several classes, and rests

**Files:**
- Modify: `src/isekai_dm/rules/features.py` (`ResourceRule.classes: dict[str, int]` mapping class → first level; Bard, Cleric and Wizard rows), `tests/test_resources.py`
- Test: `tests/test_caster_resources.py`

**Interfaces:**
- Produces: `max_uses`/`uses_left`/`spend` unchanged in shape.

- [ ] **Step 1: Write the failing tests**

```python
def test_caster_resources(srd, mei1, cleric1, wizard1):
    assert max_uses(srd, mei1) == {"bardic-inspiration": 3}
    assert max_uses(srd, cleric1) == {} and max_uses(srd, replace(cleric1, level=2)) == {"channel-divinity": 2}
    assert max_uses(srd, wizard1) == {"arcane-recovery": 1}

def test_low_charisma_bard_still_has_one(srd, mei1):
    assert max_uses(srd, replace(mei1, ability_scores={**mei1.ability_scores, "cha": 8})) == {"bardic-inspiration": 1}

def test_cleric_channel_divinity_short_rest(srd, cleric1):
    c = spend(srd, spend(srd, replace(cleric1, level=2), "channel-divinity"), "channel-divinity")
    assert uses_left(srd, short_rest(srd, c, dice=0, rng=FixedRng([])).character)["channel-divinity"] == 1

def test_paladin_channel_divinity_unchanged(srd, paladin3):
    assert max_uses(srd, paladin3)["channel-divinity"] == 2
```

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: bard, cleric and wizard resources"`

---

### Task 3: Bardic Inspiration and Cutting Words

**Files:**
- Create: `src/isekai_dm/combat/bard.py` (`BardFeatures` mixin)
- Modify:
  - `src/isekai_dm/rules/resolve.py` (`weapon_attack(..., rescue_die: str | None = None)`; `ability_check(..., rescue_die=None)`)
  - `src/isekai_dm/combat/combatant.py` (`combatant_save(..., rescue_die=None)`)
  - `src/isekai_dm/combat/attack.py` (`AttackMods.rescue_die`; `monster_attack(..., attack_hook=None)` and `character_attack(..., attack_hook=None)`)
  - `src/isekai_dm/combat/encounter.py`: `self.inspiration: dict[str, tuple[str, str]]` (holder → (bard id, die)); attacks, saves and `_skill_check` use a held die; `attack(..., cutting_words: tuple[str, str] | None = None)`.
- Test: `tests/test_bard_features.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - A `rescue_die` is rolled only if the D20 Test failed, and added as a part `("Bardic Inspiration", n)`. The result is recomputed: an attack hit follows normal hit rules with the new total; a natural 1 still misses.
  - `Encounter.inspire(srd, target_id) -> str`:
    - Bonus Action; Bard 1+; spends `bardic-inspiration`.
    - Refused for oneself or a holder who already has a die.
    - Copy: `"🎵 Mei inspires Goro: a d6 of Bardic Inspiration. (2 left)"`.
  - A held die is used automatically on the holder's next failed attack roll, saving throw (via `Encounter.save(srd, combatant_id, ability, dc)`, added here) or ability check in this Encounter.
  - `attack_hook: Callable[[int], tuple[int, list[str]]] | None` is called with the attack total when the attack would hit (before damage); it returns the new total and notes.
  - `attack(..., cutting_words=(bard_id, "attack" | "damage"))`:
    - Checks before the roll that the bard has "lore-cutting-words", a free Reaction, can act, and has a `bardic-inspiration` use.
    - The Reaction and the use are spent only when it triggers: a hit for "attack", a damage roll for "damage".
    - Copy: `"✂️ Mei's Cutting Words: -4 to the attack roll."` / `"✂️ Mei's Cutting Words: -4 damage."`.

- [ ] **Step 1: Write the failing tests** (use `tests/helpers.fight` with Mei as the hero and Goro or Kaito as allies; Bardic die d6)

```python
def test_inspire_and_use_on_a_miss(srd, mei1, barbarian3):
    enc, mei, _ = fight(srd, mei1, [4, 10, 5, 3, 4], allies=[barbarian3])
    assert enc.inspire(srd, "Goro") == "🎵 Mei inspires Goro: a d6 of Bardic Inspiration. (2 left)"
    enc.end_turn()                                             # Goro's turn
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)   # 10+5 = 15 hits AC 15: no die used
    ...

def test_die_used_only_on_failure_and_only_once(srd, mei1, barbarian3): ...   # 8+5=13 misses → +4 = 17 hits;
                                                                              # "Goro" not in enc.inspiration afterwards
def test_one_die_at_a_time_and_not_self(srd, mei1, barbarian3): ...           # inspire Goro twice → ActionError("already");
                                                                              # inspire Mei → ActionError("yourself")
def test_inspiration_on_a_failed_save(srd, mei1, barbarian3): ...             # enc.save(srd, "Goro", "wis", 13) roll 7 fails → +die
def test_cutting_words_turns_a_hit_into_a_miss(srd, mei1): ...                # goblin 12+4 = 16 vs Mei AC 13;
                                                                              # cutting_words=("Mei","attack") roll 4 → 12: miss;
                                                                              # reaction and a use spent
def test_cutting_words_on_damage(srd, mei1): ...                              # Scimitar 1d6+2 = 6 → -4 = 2
def test_cutting_words_not_spent_on_a_miss(srd, mei1): ...                    # natural 3 → reaction unspent
def test_cutting_words_needs_lore_and_reaction(srd, mei1): ...                # Mei level 1 → ActionError("Cutting Words");
                                                                              # reaction gone → ActionError("reaction")
```

Write every `...` test fully with FixedRng values, before implementing. Goro: +5 to hit with the Nodachi. Mei: leather armor AC 11 + Dex 2 = 13. Goblin Scimitar: +4, 1d6+2. For the level-3 Bard use `mei3` (Mei leveled per Task 1's Lore path) in a conftest fixture.

- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: bardic inspiration and cutting words"`

---

### Task 4: Cleric Channel Divinity — Divine Spark and Turn Undead

**Files:**
- Create: `src/isekai_dm/combat/cleric.py` (`ClericFeatures` mixin)
- Modify: `src/isekai_dm/combat/encounter.py` (`self.turned: dict[str, str]` undead → cleric; `after_damage` frees a turned creature; `start_turn` frees everyone a downed or Incapacitated cleric turned)
- Test: `tests/test_cleric_channel_divinity.py`; fixture `cleric3` (Sora, Protector, Life Domain, level 3; Wis 17, spell DC 13)

**Interfaces:**
- Produces:
  - `Encounter.divine_spark(srd, target_id, mode: str) -> str`, with mode "heal", "radiant" or "necrotic".
    - Magic action (the Action); spends `channel-divinity`.
    - Copy: `"✨ Sora's Divine Spark: Goro regains 7 HP."` / `"✨ Sora's Divine Spark: Goblin Warrior saves 9 vs DC 13 and takes 3 radiant damage."` / `"… fails 4 vs DC 13 and takes 7 radiant damage."`.
  - `Encounter.turn_undead(srd, target_ids: list[str]) -> list[str]`:
    - Action; spends `channel-divinity`. Every target must be Undead (else `ActionError` before spending).
    - A Wis save per target; on a fail, Frightened + Incapacitated.
    - Copy: `"☀️ Skeleton fails 6 vs DC 13 and is turned: Frightened and Incapacitated."` / `"☀️ Zombie saves 14 vs DC 13 and holds its ground."`.
    - It ends with `"Skeleton shakes off Turn Undead."`.

- [ ] **Step 1: Write the failing tests:**
  - `test_divine_spark_heals`
  - `test_divine_spark_damages_half_on_save`
  - `test_divine_spark_needs_channel_divinity` (level 1, or 0 uses → `ActionError`, Action unspent)
  - `test_turn_undead_turns_and_frees_on_damage`
  - `test_turn_undead_refuses_living_targets`
  - `test_turned_undead_freed_when_cleric_incapacitated`

  Write each fully with FixedRng values (Sora Wis +3; d8 heal; Zombie Wis 6 (−2); Skeleton Wis 8 (−1)).
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: divine spark and turn undead"`

---

### Task 5: Life Domain — Disciple of Life and Preserve Life

**Files:**
- Modify: `src/isekai_dm/combat/spells.py` (heal path adds Disciple of Life when cast with a slot), `src/isekai_dm/combat/cleric.py`
- Test: `tests/test_life_domain.py`

**Interfaces:**
- Produces:
  - A healing spell with a slot cast by a caster with "life-disciple-of-life" heals each target `2 + slot_level` more, as part `("Disciple of Life", n)` in `TargetOutcome.notes`.
  - `Encounter.preserve_life(srd, allotments: dict[str, int]) -> str`:
    - Action; spends `channel-divinity`; total ≤ 5 × Cleric level.
    - Each target is Bloodied and not dead, and its HP after healing ≤ max_hp // 2. Otherwise `ActionError` naming the creature, nothing spent.
    - Copy: `"🌿 Sora's Preserve Life: Goro regains 8 HP, Kaito regains 5 HP."`.

- [ ] **Step 1: Write the failing tests:**
  - `test_cure_wounds_with_disciple_of_life` (2d8 + 3 + 3 for a level 1 slot)
  - `test_healing_word_upcast_disciple` (level 2 slot: +4)
  - `test_cantrips_and_free_casts_get_no_bonus`
  - `test_preserve_life_splits_healing`
  - `test_preserve_life_limits` (not Bloodied, over half, over the pool, a dead creature → each `ActionError`, nothing spent)

  Write each fully.
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: disciple of life and preserve life"`

---

### Task 6: Wizard — Arcane Recovery, Ritual Adept, Potent Cantrip

**Files:**
- Modify: `src/isekai_dm/rules/spellcasting.py` (`arcane_recovery(srd, ch, slots: dict[int, int]) -> Character`; `cast_ritual` accepts spellbook rituals for "wizard-ritual-adept"), `src/isekai_dm/combat/spells.py` (Potent Cantrip)
- Test: `tests/test_wizard_features.py`; fixture `wizard3` (Rin, Evoker, level 3, per Task 1)

**Interfaces:**
- Produces:
  - `arcane_recovery(srd, ch, slots)`:
    - Restores those expended slots and spends `arcane-recovery`.
    - Raises `SpellError` when the levels add up to more than ceil(level / 2), a slot isn't expended, a slot level is above 5, or the use is gone.
    - It runs after `short_rest`; it's a rules function, called by the session layer.
  - `cast_ritual(srd, ch, spell)` also accepts an unprepared spellbook Ritual for Wizards.
  - **Potent Cantrip:** in `resolve_spell`, for a caster with "evoker-potent-cantrip" casting a level-0 spell:
    - A missed attack still rolls damage and applies half.
    - A successful save applies half.
    - Note: `"Potent Cantrip: half damage."`.

- [ ] **Step 1: Write the failing tests:**
  - `test_arcane_recovery` (level 3: two level-1 slots back, use spent)
  - `test_arcane_recovery_limits` (three levels' worth, an unexpended slot, a second use → `SpellError`, unchanged)
  - `test_ritual_from_spellbook` (Detect Magic in the book but not prepared → allowed; a Cleric can't)
  - `test_potent_cantrip_on_a_miss` (Fire Bolt misses: half of 1d10)
  - `test_potent_cantrip_on_a_save` (Acid Splash, a Dex save succeeds: half)
  - `test_no_potent_cantrip_for_leveled_spells`

  Write each fully with FixedRng values.
- [ ] **Step 2: Run to verify they fail.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify they pass.** `pytest -q` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: arcane recovery, ritual adept and potent cantrip"`

---

### Task 7: The third party demo

**Files:**
- Modify: `src/isekai_dm/cli.py` (`classes --party 3`)
- Test: `tests/test_cli.py`

**Interfaces:**
- Produces: `isekai-dm classes --party 3 [--seed N]`.
  - Mei (Lore), Sora (Life) and Rin (Evoker) level up from 1 to 3, printing their summaries.
  - They fight a Zombie, a Skeleton and two Goblin Warriors:
    - Mei inspires Rin on round 1, uses Cutting Words on the first goblin attack that would hit, and casts Vicious Mockery.
    - Sora uses Turn Undead on round 1, Preserve Life when two allies are Bloodied, otherwise Sacred Flame.
    - Rin casts Fire Bolt each turn (Potent Cantrip on misses) and Burning Hands once.
  - The party is protected. Pick a default seed that shows Inspiration used, Cutting Words, Turn Undead, Preserve Life, Potent Cantrip and a win. Seeds 1–100 run without errors for all three parties.

- [ ] **Step 1: Write the failing test:** `test_party_3_demo_is_reproducible` (same default output twice; contains "🎵", "✂️", "☀️", "🌿", "Potent Cantrip" and "party wins").
- [ ] **Step 2: Run to verify it fails.** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** `pytest -q` → all pass; `ruff check .` → clean; all parties run on seeds 1–100. Take the screenshots.
- [ ] **Step 5: Commit.** `git commit -m "feat: bard, cleric and wizard demo"`
