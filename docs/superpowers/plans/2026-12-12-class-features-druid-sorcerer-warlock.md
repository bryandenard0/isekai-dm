# Class Features, Part 4 (Phase 1, Plan 2c-4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Druids, Sorcerers and Warlocks get their level 1–3 class and subclass features (Circle of the Land, Draconic Sorcery, Fiend Patron), both out of combat and in a fight. After this plan, all 12 classes are playable to level 3.

**Architecture:** Same shape as Plan 2c-3:
- Choices go through `rules/features.py` and `rules/levelup.py`.
- Two new tables live in their own modules, `rules/invocations.py` and `rules/sorcery.py`.
- Out-of-combat features are rules functions: Font of Magic, Magical Cunning, familiars.
- Fight features are mixins: `combat/druid.py`, `combat/sorcerer.py` and `combat/warlock.py`.
- Spell-time effects go into `combat/spells.py` as keyword arguments: Innate Sorcery, Metamagic and Agonizing Blast.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE. Rules: SRD 5.2.1 feature text in `5e-SRD-Features.json`:
- Druid: druid-primal-order, druid-wild-shape, druid-wild-companion, land-circle-of-the-land-spells, land-lands-aid.
- Sorcerer: sorcerer-innate-sorcery, sorcerer-font-of-magic, sorcerer-metamagic, draconic-sorcery-draconic-resilience, draconic-sorcery-draconic-spells.
- Warlock: warlock-eldritch-invocations, warlock-magical-cunning, fiend-patron-dark-ones-blessing, fiend-patron-fiend-spells.

The Metamagic and Eldritch Invocation option lists aren't in the vendored data. The tables below were hand-checked against the SRD 5.2.1 class pages and are the authority for this plan.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm classes --party 4`: Wild Shape, Land's Aid, Innate Sorcery, a Metamagic option, Agonizing Blast, Dark One's Blessing (Task 9)
- [ ] `isekai-dm classes --party 4` level-up summary showing Invocations, Metamagic and Known Forms (Task 9)
- [ ] `pytest -q` all green (end of Task 9)

## Global Constraints

- **Conventions from 2c-3 hold:**
  - Every feature checks everything before spending anything: action, Bonus Action, Reaction, slot, resource.
  - A refused level-up raises `CreationError` and leaves the character unchanged. A refused fight action raises `ActionError`. A refused spell raises `SpellError`.
  - Commit with the 2c-3 trailers. Run `ruff check . --fix --unsafe-fixes -q; ruff check . -q && pytest -q` before every commit.
- **New `Character` fields.** Defaults keep old saves loading; `from_dict`/`to_dict` round-trip them:
  - `wild_forms: tuple[str, ...] = ()`, holding monster indexes.
  - `land: str | None = None`.
  - `metamagic: tuple[str, ...] = ()`.
  - `invocations: tuple[str, ...] = ()`. A cantrip-bound entry is written `"<invocation>:<cantrip index>"`, e.g. `"agonizing-blast:eldritch-blast"`.
  - `pact_weapon: str | None = None`, a weapon name as in `weapons`.
  - `tome_spells: tuple[str, ...] = ()`.
  - `familiar: str | None = None` and `familiar_source: str | None = None`.
  - `created_slots: dict[int, int] = {}`.
- **Choices by class level** (added to `LEVEL_CHOICES`):
  - Druid 1: Primal Order, `order` ∈ {"magician", "warden"}, chosen in `choose_class_options`. Druid 2: `wild_forms`, exactly 4 beasts. Druid 3: subclass, plus `land` ∈ {"arid", "polar", "temperate", "tropical"} for Circle of the Land.
  - Sorcerer 2: `metamagic`, exactly 2 options. Sorcerer 3: subclass. At each later Sorcerer level-up, `replace_metamagic=(old, new)` may swap one option.
  - Warlock 1: `invocations`, exactly 1, chosen in `choose_class_options`. Warlock 2: 2 more (total 3). Warlock 3: subclass. At each Warlock level-up, `replace_invocation=(old, new)` may swap one invocation. It can't remove one that another depends on; none at levels 1–3 do.
- **Primal Order:**
  - Magician allows one extra cantrip (already in `EXTRA_CANTRIP_ORDERS`). Intelligence (Arcana or Nature) checks get `("Magician", max(1, Wis modifier))`.
  - Warden adds `martial-weapons` to weapon proficiencies. Medium armor training isn't tracked, the same ruling as Protector.
- **Wild Shape forms:** Beast stat blocks with CR ≤ 1/4 and no `fly` speed. There are 38 in the data, e.g. wolf, rat, riding-horse, spider. No duplicates.
- **Always prepared** (added to `_ALWAYS_PREPARED`). Land spells depend on `ch.land`, so those rows carry the land:
  - Circle of the Land 3 by land: arid has Blur, Burning Hands and Fire Bolt; polar has Fog Cloud and Hold Person; temperate has Misty Step; tropical has Acid Splash, Ray of Sickness and Web. A cantrip listed there counts as a known cantrip.
  - Draconic Sorcery 3: Alter Self, Chromatic Orb, Command, Dragon's Breath.
  - Fiend Patron 3: Burning Hands, Command, Scorching Ray, Suggestion.
- **Draconic Resilience:**
  - Max HP +3 at Sorcerer 3 (current HP +3 too). +1 per later Sorcerer level, which is untestable now.
  - With no armor, AC is `max(10 + Dex, 10 + Dex + Cha)`, and a Shield still adds.
- **Resources** (added to `RESOURCES`):

  | key | name | class, from level | max | Short Rest |
  |---|---|---|---|---|
  | `wild-shape` | Wild Shape | druid 2 | `class_specific["wild_shape_uses"]` (2) | `"one"` |
  | `innate-sorcery` | Innate Sorcery | sorcerer 1 | 2 | `"none"` |
  | `sorcery-points` | Sorcery Points | sorcerer 2 | `class_specific["sorcery_points"]` (2, then 3) | `"none"` |
  | `magical-cunning` | Magical Cunning | warlock 2 | 1 | `"none"` |
- **Metamagic table** (`rules/sorcery.py`, `METAMAGIC: dict[str, Metamagic(name, cost, combinable)]`):

  | index | name | cost | effect in this engine |
  |---|---|---|---|
  | `careful` | Careful Spell | 1 | Save spell. Up to max(1, Cha mod) named creatures succeed on the save automatically, and take no damage where they'd take half. |
  | `distant` | Distant Spell | 1 | Note only (ranges aren't modeled): "Distant Spell: range doubled." |
  | `empowered` | Empowered Spell | 1 | Damage spell. Reroll up to max(1, Cha mod) of the lowest damage dice that show less than half the die size, rounded up; the new rolls stand. Combinable. |
  | `extended` | Extended Spell | 1 | Concentration spell. Advantage on Con saves to keep concentrating on it. |
  | `heightened` | Heightened Spell | 2 | Save spell. One named target has Disadvantage on its save against it. |
  | `quickened` | Quickened Spell | 2 | A spell with a 1-action casting time costs a Bonus Action instead. Refused if the caster has already cast a level 1+ spell this turn. |
  | `seeking` | Seeking Spell | 1 | Attack spell. The first missed attack roll is rerolled once; the new roll stands. Combinable. |
  | `subtle` | Subtle Spell | 1 | Note only: "Subtle Spell: no Verbal, Somatic or Material components." |
  | `transmuted` | Transmuted Spell | 1 | A spell dealing acid, cold, fire, lightning, poison or thunder damage deals another of those types instead. |
  | `twinned` | Twinned Spell | 1 | A spell whose profile gains a target per slot level counts as one slot level higher for its number of targets only. |

  Only one option per casting, plus `empowered` and/or `seeking` alongside.
- **Invocation table** (`rules/invocations.py`, `INVOCATIONS: dict[str, Invocation(name, min_level, needs, repeatable)]`). `needs` is `None`, `"damage"` (a known Warlock cantrip that deals damage) or `"attack"` (a known Warlock cantrip that deals damage with an attack roll). Only options with prerequisites at Warlock level ≤ 3:

  | index | name | min level | needs | repeatable | in this engine |
  |---|---|---|---|---|---|
  | `agonizing-blast` | Agonizing Blast | 2 | damage | yes | +Cha mod to the bound cantrip's damage |
  | `armor-of-shadows` | Armor of Shadows | 1 | — | no | `Encounter.invoke`: AC 13 + Dex with no armor, for the fight |
  | `devils-sight` | Devil's Sight | 2 | — | no | sheet only (light isn't modeled) |
  | `eldritch-mind` | Eldritch Mind | 1 | — | no | Advantage on Con saves to keep concentrating |
  | `eldritch-spear` | Eldritch Spear | 2 | damage | yes | sheet only (ranges aren't modeled) |
  | `fiendish-vigor` | Fiendish Vigor | 2 | — | no | `Encounter.invoke`: 12 temporary HP, an action (False Life maximized: 2d4 + 4) |
  | `mask-of-many-faces` | Mask of Many Faces | 2 | — | no | sheet only (Disguise Self at will) |
  | `misty-visions` | Misty Visions | 2 | — | no | sheet only (Silent Image at will) |
  | `otherworldly-leap` | Otherworldly Leap | 2 | — | no | sheet only (Jump on self at will) |
  | `pact-of-the-blade` | Pact of the Blade | 1 | — | no | the `pact_weapon` attacks with Cha if higher, is proficient, and may deal `pact_damage` |
  | `pact-of-the-chain` | Pact of the Chain | 1 | — | no | `summon_familiar(..., pay="pact")`, free |
  | `pact-of-the-tome` | Pact of the Tome | 1 | — | no | `tome_spells`: 3 cantrips (any class) and 2 level 1 Ritual spells (any class), always prepared |
  | `repelling-blast` | Repelling Blast | 2 | attack | yes | on a hit with the bound cantrip, a Large or smaller target gets the note "pushed 10 feet away" |

  Lessons of the First Ones is left out because feats aren't modeled yet. Ledger it.
- **Pact of the Blade** takes `pact_weapon` (must already be in `weapons`). It takes an optional `pact_damage` ∈ {"necrotic", "psychic", "radiant"}; a new `Character` field `pact_damage: str | None = None` also round-trips.
- **Copy:**
  - Wild Shape: "🐾 Hana shifts into a Wolf: AC 12, 3 temporary HP. (1 Wild Shape left)". When the form ends for any reason: "🐾 Hana's Wild Shape ends."
  - Land's Aid: "🌸 Goblin 1 fails 7 vs DC 13 and takes 8 necrotic damage." / "🌸 Goblin 1 saves 15 vs DC 13 and takes 4 necrotic damage." / "🌸 Ren regains 6 HP."
  - Innate Sorcery: "✨ Ren's Innate Sorcery: +1 spell save DC and Advantage on spell attacks for 1 minute. (1 left)"
  - Font of Magic: "🔮 Ren turns a level 1 slot into 1 Sorcery Point. (3 left)" / "🔮 Ren spends 2 Sorcery Points on a level 1 spell slot. (0 left)"
  - Metamagic, one result note per option: "🔮 Quickened Spell (-2 Sorcery Points, 1 left)."
  - Agonizing Blast, an outcome note: "Agonizing Blast: +3 damage."
  - Dark One's Blessing: "😈 Dark One's Blessing: Akira gains 6 temporary HP."
- **Dark One's Blessing:** only when the Fiend Warlock's own attack or spell drops an enemy to 0. Kills by others within 10 feet wait for positions; ledger it. Temporary HP don't stack: keep the higher.

## Review Focus

1. A Druid dropped to 0 HP while in Wild Shape: the temporary HP absorb damage first, then the form ends with "🐾 … Wild Shape ends." and the normal down rules apply. A Druid who already has more temporary HP keeps the higher amount. (Task 3: `test_wild_shape_ends_at_zero_hp`, `test_wild_shape_temp_hp_dont_stack`)
2. Sorcery Point bookkeeping: converting a slot never takes points above the maximum. Created slots are spent after regular slots and vanish on a Long Rest. An old save with none of the new fields loads. (Task 5: `test_convert_slot_refused_at_max`, `test_created_slots_spent_last_and_cleared`; Task 1: `test_old_save_loads_without_new_fields`)
3. Metamagic misuse refuses the whole casting with nothing spent (slot, points, action): an option the Sorcerer doesn't know, two non-combinable options, too few points, an option that doesn't fit the spell, a bad transmute type. (Task 6: `test_metamagic_refusals_spend_nothing`)
4. Invocation prerequisites: a level 2 invocation at level 1; Agonizing Blast bound to a non-damaging or non-Warlock cantrip, or one the Warlock doesn't know; a non-repeatable picked twice; Pact of the Blade with a weapon not carried. All raise `CreationError` with the character unchanged. (Task 2: `test_invocation_prerequisites`)
5. Spellcasting while in Wild Shape is refused (`SpellError`, nothing spent), but Land's Aid (not a spell) and leaving the form still work. Using Wild Shape while already shifted changes the form. (Task 3: `test_no_spells_in_wild_shape`; Task 4: `test_lands_aid_in_wild_shape`)

---

### Task 1: Druid and Sorcerer choices, new Character fields, resources, always-prepared spells

**Files:**
- Modify: `src/isekai_dm/rules/character.py`, `rules/features.py`, `rules/levelup.py`, `rules/spellcasting.py`, `rules/resolve.py`, `rules/derived.py`
- Test: `tests/test_druid_sorcerer_levelup.py`, plus fixtures in `tests/conftest.py`

**Interfaces:**
- Produces:
  - All Character fields from Global Constraints.
  - `ORDERS["druid"] = ("magician", "warden")` with `ORDER_NAMES["druid"] = "Primal Order"`.
  - `WILD_SHAPE_FORMS: frozenset[str]`, computed from the SRD once.
  - `LANDS = ("arid", "polar", "temperate", "tropical")`.
  - The resource keys from the table.
  - `level_up(..., wild_forms=(), land=None)`.
  - `always_prepared(srd, ch)` includes Land, Draconic and Fiend spells.
  - Fixtures `hana` (Druid 1), `hana3`, `ren` (Sorcerer 1), `ren3`, `akira` (Warlock 1), `akira3`. The Warlock fixtures depend on Task 2's choices; Task 2 adds those two.

- [ ] **Step 1: Write the fixtures and failing tests**

Fixtures:
- `hana`: Elf Druid, Sage. Scores str 8, dex 14, con 13, int 10, wis 15, cha 12; increase {"wis": 2, "con": 1}, so Wis 17 and Con 14. Skills Medicine and Perception, leather armor, shield. `hana_base` is the same character before `choose_class_options`.
  - Order Magician.
  - Cantrips Produce Flame, Shillelagh, Guidance.
  - Prepared Cure Wounds, Healing Word, Entangle, Faerie Fire.
- `hana2`: level 2 with `wild_forms=["Wolf", "Rat", "Riding Horse", "Spider"]` plus 5 prepared, `HANA_5` (add Thunderwave).
- `hana3`: from `hana2`, `subclass="Circle of the Land", land="arid"` plus 6 prepared, `HANA_6` (add Moonbeam).
- `ren`: Dragonborn Sorcerer, Acolyte. Scores str 8, dex 14, con 13, int 10, wis 12, cha 15; increase {"cha": 2, "wis": 1}, so Cha 17. Skills Arcana and Persuasion, no armor.
  - Cantrips Fire Bolt, Sorcerous Burst, Light, Mage Hand.
  - Prepared Magic Missile and Shield.
- `ren2`: level 2 with `metamagic=["Quickened Spell", "Transmuted Spell"]` plus 4 prepared, `REN_4` (add Sleep and Thunderwave). Task 2 supplies the `metamagic` keyword, so in Task 1 this fixture and the tests using it are written but marked `xfail(strict=True, reason="metamagic in Task 2")`. Task 2 removes the marks.
- `ren3`: from `ren2`, `subclass="Draconic Sorcery"` plus 6 prepared, `REN_6` (add Scorching Ray and Ray of Sickness).

```python
def test_primal_order(srd, hana):
    assert hana.order == "magician" and len(hana.cantrips) == 3
    parts = ability_check(srd, hana, "int", skill="Nature", dc=10, rng=FixedRng([10])).parts
    assert ("Magician", 3) in parts
    warden = choose_class_options(srd, hana_base, order="Warden")
    assert "martial-weapons" in warden.weapon_proficiencies
    with pytest.raises(CreationError, match="Primal Order"):
        choose_class_options(srd, hana_base, order="Protector")

def test_wild_forms_at_druid_2(srd, hana, hana3):
    assert hana3.wild_forms == ("wolf", "rat", "riding-horse", "spider")
    for forms, match in [(["Wolf", "Rat", "Spider"], "4"), (["Wolf", "Rat", "Spider", "Wolf"], "twice"),
                         (["Wolf", "Rat", "Spider", "Giant Eagle"], "Fly|Challenge"),
                         (["Wolf", "Rat", "Spider", "Goblin Warrior"], "Beast")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, hana, wild_forms=forms, prepared=HANA_5)
    with pytest.raises(CreationError, match="Wild Shape"):
        level_up(srd, hana, prepared=HANA_5)

def test_circle_of_the_land(srd, hana3, hana2):
    assert hana3.land == "arid"
    assert {"blur", "burning-hands", "fire-bolt"} <= set(always_prepared(srd, hana3))
    for land in (None, "swamp"):
        with pytest.raises(CreationError, match="land"):
            level_up(srd, hana2, subclass="Circle of the Land", land=land, prepared=HANA_6)
    with pytest.raises(CreationError, match="land"):                       # a land for a non-Druid
        level_up(srd, ren2, subclass="Draconic Sorcery", land="arid", prepared=REN_6)

def test_draconic_resilience(srd, ren2, ren3):
    assert ren3.max_hp == ren2.max_hp + 5 + 3          # fixed d6 gain 4 + Con 1, plus Draconic Resilience 3
    assert armor_class(srd, ren3) == 10 + 2 + 3       # Dex 14, Cha 17
    assert {"alter-self", "chromatic-orb", "command", "dragons-breath"} <= set(always_prepared(srd, ren3))

def test_new_resources(srd, hana, hana3, ren, ren3):
    assert "wild-shape" not in max_uses(srd, hana) and max_uses(srd, hana3)["wild-shape"] == 2
    assert max_uses(srd, ren) == {"innate-sorcery": 2}
    assert max_uses(srd, ren3)["sorcery-points"] == 3
    spent = spend(srd, spend(srd, hana3, "wild-shape"), "wild-shape")
    assert uses_left(srd, short_rest(srd, spent, dice=0, rng=FixedRng([])).character)["wild-shape"] == 1

def test_old_save_loads_without_new_fields(srd, mira):
    data = mira.to_dict()
    for key in ("wild_forms", "land", "metamagic", "invocations", "pact_weapon", "pact_damage", "tome_spells",
                "familiar", "familiar_source", "created_slots"):
        data.pop(key, None)
    assert Character.from_dict(data) == mira
    assert Character.from_dict(hana3_dict := hana3.to_dict()).wild_forms == hana3.wild_forms   # round-trip
```

- [ ] **Step 2: Run, expect failures** — `pytest tests/test_druid_sorcerer_levelup.py -q`. Expected: FAIL (unknown order, unexpected keyword `wild_forms`, and so on).

- [ ] **Step 3: Implement**
  - Character fields.
  - `LEVEL_CHOICES` rows: `("druid", 1): {"order": 1}`, `("druid", 2): {"wild_forms": 1}`, `("sorcerer", 2): {"metamagic": 1}`, `("warlock", 1): {"invocations": 1}`, `("warlock", 2): {"invocations": 1}`. The Sorcerer and Warlock rows are filled in by Task 2.
  - The Druid order in `apply_choices`.
  - `_check_feature_parts` gets Magician (Int, Arcana or Nature).
  - Land and Draconic Resilience in `level_up`, applied when the subclass is taken.
  - The Draconic AC branch in `armor_class`.
  - Resources.
  - `_ALWAYS_PREPARED` gains an optional land column. Change the rows to `(class, subclass, level, spell, land=None)`, or keep a separate `LAND_SPELLS: dict[str, tuple[str, ...]]`; either is fine.
  - Always-prepared cantrips count as known: `choose_spells`/`change_prepared` must not count them against `cantrips_known`. The combat cast check accepts them.

- [ ] **Step 4: Run** `pytest tests/test_druid_sorcerer_levelup.py -q` → PASS, then the full suite and ruff.

- [ ] **Step 5: Commit** — `feat: druid and sorcerer choices, new character fields and resources`

### Task 2: Metamagic and Eldritch Invocation choices

**Files:**
- Create: `src/isekai_dm/rules/sorcery.py` (the `METAMAGIC` table only, for now), `src/isekai_dm/rules/invocations.py`
- Modify: `rules/features.py` (`choose_class_options(..., invocations=(), pact_weapon=None, pact_damage=None, tome_cantrips=(), tome_rituals=())`), `rules/levelup.py` (`metamagic=()`, `replace_metamagic=None`, `invocations=()`, `replace_invocation=None`, plus the same pact/tome keywords), `rules/spellcasting.py` (tome spells always prepared; tome cantrips known)
- Test: `tests/test_metamagic_invocation_choices.py`; fixtures `akira`, `akira3`

**Interfaces:**
- Consumes: Task 1's Character fields and `LEVEL_CHOICES` rows.
- Produces:
  - `METAMAGIC`, `Metamagic(name: str, cost: int, combinable: bool)`.
  - `INVOCATIONS`, `Invocation(name: str, min_level: int, needs: str | None, repeatable: bool)`.
  - `invocation_names(ch) -> list[str]`, display names, e.g. "Agonizing Blast (Eldritch Blast)".
  - `has_invocation(ch, index: str, cantrip: str | None = None) -> bool`.
- Names are matched case-insensitively against the table names ("Quickened Spell", "Agonizing Blast"). A cantrip-bound invocation is written `"Agonizing Blast: Eldritch Blast"` by callers.

Fixtures (Akira: Tiefling Warlock, Acolyte; scores as Ren's, increase {"cha": 2, "wis": 1}, so Cha 17; skills Deception and Intimidation; leather armor; weapons ("Katana",), the longsword reskin):
- `akira_base`: before `choose_class_options`.
- `akira`: `invocations=["Pact of the Blade"], pact_weapon="Katana"`. Cantrips Eldritch Blast and Chill Touch; prepared Hex and Charm Person.
- `akira3`:
  - Level 2: `invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"]` plus 3 prepared, `AKIRA_3` (add Hellish Rebuke).
  - Level 3: `subclass="Fiend Patron"` plus 4 prepared, `AKIRA_4` (add Misty Step).

- [ ] **Step 1: Write failing tests**

```python
def test_metamagic_choice(srd, ren, ren2, ren3):
    assert ren3.metamagic == ("quickened", "transmuted")
    for picks, match in [(["Quickened Spell"], "2"), (["Quickened Spell", "Quickened Spell"], "twice"),
                         (["Quickened Spell", "Hasty Spell"], "Metamagic")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, ren, metamagic=picks, prepared=REN_4)
    swapped = level_up(srd, ren2, subclass="Draconic Sorcery", prepared=REN_6,
                       replace_metamagic=("Transmuted Spell", "Careful Spell"))
    assert swapped.metamagic == ("quickened", "careful")

def test_invocation_choices(srd, akira, akira3):
    assert akira.invocations == ("pact-of-the-blade",) and akira.pact_weapon == "Katana"
    assert set(akira3.invocations) == {"pact-of-the-blade", "agonizing-blast:eldritch-blast", "fiendish-vigor"}
    assert invocation_names(akira3) == ["Pact of the Blade", "Agonizing Blast (Eldritch Blast)", "Fiendish Vigor"]

@pytest.mark.parametrize("kwargs, match", [
    ({"invocations": ["Devil's Sight"]}, "level 2"),                       # at Warlock 1
    ({"invocations": ["Pact of the Blade"], "pact_weapon": "Nodachi"}, "carr"),           # not in `weapons`
    ({"invocations": ["Pact of the Tome"], "tome_cantrips": ["Light"], "tome_rituals": ["Detect Magic"]}, "3 cantrips"),
    ({"invocations": ["Pact of the Tome"], "tome_cantrips": ["Light", "Guidance", "Fire Bolt"],
      "tome_rituals": ["Detect Magic", "Magic Missile"]}, "Ritual"),
    ({"invocations": ["Lessons of the First Ones"]}, "Invocation"),
])
def test_invocation_prerequisites_at_1(srd, akira_base, kwargs, match):  # akira_base: before choose_class_options
    with pytest.raises(CreationError, match=match):
        choose_class_options(srd, akira_base, **kwargs)

def test_invocation_prerequisites(srd, akira):
    for picks, match in [(["Agonizing Blast: Light", "Fiendish Vigor"], "damage"),
                         (["Agonizing Blast: Fire Bolt", "Fiendish Vigor"], "know|Warlock"),
                         (["Repelling Blast: Chill Touch", "Pact of the Blade"], "already"),   # duplicate pact
                         (["Fiendish Vigor"], "2")]:
        with pytest.raises(CreationError, match=match):
            level_up(srd, akira, invocations=picks, prepared=AKIRA_3)
    # repeatable with a different cantrip is fine
    both = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Agonizing Blast: Chill Touch"],
                    prepared=AKIRA_3)
    assert len(both.invocations) == 3

def test_tome_spells(srd, akira_base):
    t = choose_class_options(srd, akira_base, invocations=["Pact of the Tome"],
                             tome_cantrips=["Light", "Guidance", "Sacred Flame"],
                             tome_rituals=["Detect Magic", "Find Familiar"])
    assert {"light", "guidance", "sacred-flame", "detect-magic", "find-familiar"} == set(t.tome_spells)
    assert {"detect-magic", "find-familiar"} <= set(always_prepared(srd, t))
```

(Chill Touch is a melee spell attack that deals damage, so Repelling Blast may bind to it; that case fails only on the duplicate Pact of the Blade.)

- [ ] **Step 2: Run, expect failures** for unknown keywords.
- [ ] **Step 3: Implement** the tables, validation, choices and swaps. A cantrip bound by `needs` must be a known Warlock cantrip, checked against `ch.cantrips` after any cantrip changes in the same level-up. "Deals damage" means the spell profile has damage dice. "Attack" means the profile kind is `"attack"`.
- [ ] **Step 4: Run** the file and the full suite.
- [ ] **Step 5: Commit** — `feat: metamagic and eldritch invocation choices`

### Task 3: Wild Shape in a fight

**Files:**
- Create: `src/isekai_dm/combat/druid.py` (`DruidFeatures` mixin, `WildForm` dataclass)
- Modify: `combat/class_features.py` (add the mixin), `combat/encounter.py` (state, routing, turn-start/after-damage endings), `combat/attack.py` (`monster_attack(..., stat_block: str | None = None)` and `_monster_action` reads actions from that stat block)
- Test: `tests/test_wild_shape.py`

**Interfaces:**
- Produces:
  - `Encounter.wild_shape(srd, form: str) -> str`, a Bonus Action that spends `wild-shape`.
  - `Encounter.leave_wild_shape() -> str`, a Bonus Action.
  - `Encounter.wild_forms: dict[str, WildForm]`, with `WildForm(beast: str, saved_ac: int, saved_speed: int, saved_scores: dict, saved_saves: dict)`.
  - `Encounter._wild_shape_lapses() -> list[str]`.
- Rules while shifted (from the SRD text):
  - The Druid keeps their own HP and Int/Wis/Cha.
  - They use the beast's AC, Str/Dex/Con and walking speed.
  - A Str/Dex/Con save uses the higher of the beast's save and the beast's ability modifier plus the Druid's PB if the Druid is proficient.
  - They gain temporary HP equal to Druid level, keeping the higher if they already have some.
  - Attacks use the beast's actions: `enc.attack(srd, target, "Bite", ...)` routes to `monster_attack` with `stat_block=beast`.
  - No spellcasting: `cast` raises `SpellError("Hana can't cast spells in Wild Shape.")`.
  - The form ends on `leave_wild_shape`, on a new `wild_shape`, at 0 HP, on death, or when Incapacitated. Endings are checked in `start_turn` and `after_damage`, as Turn Undead's are. Ending restores the saved stats; the temporary HP stay.

- [ ] **Step 1: Write failing tests** (hero `hana3` with `fight` from helpers):
  - `test_wild_shape_into_a_wolf`: the copy line, AC 12, speed 40, Str 14, temp HP 3, Bonus Action spent, 1 use left.
  - `test_wolf_bite`: with `FixedRng([15, 4, 3])`, the Bite hits AC 15 using the wolf's +4. It deals 2d4+2 = 9 piercing.
  - `test_unknown_form_and_no_uses`: "Bear" → ActionError "know"; with 0 uses → "Wild Shape"; nothing spent.
  - `test_no_spells_in_wild_shape`: cast Produce Flame → SpellError, action unspent.
  - `test_wild_shape_ends_at_zero_hp`: set hp 1 and temp 3, take 6 → temp absorbs 3, HP to 0. The form ends with the copy and the saved AC is back.
  - `test_wild_shape_temp_hp_dont_stack`: the Druid has temp 5 → after shifting still 5.
  - `test_leave_and_reshape`: `leave_wild_shape` restores AC and uses a Bonus Action. On the next turn, `wild_shape("Rat")` from wolf form changes the form directly.
  - `test_incapacitated_ends_wild_shape`: `add_condition(hana, "incapacitated")`, then at the next turn start the form ends.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the full suite.
- [ ] **Step 5: Commit** — `feat: wild shape`

### Task 4: Land's Aid, Wild Companion and familiars

**Files:**
- Create: `src/isekai_dm/rules/familiar.py`
- Modify: `combat/druid.py` (`lands_aid`), `rules/rest.py` (`long_rest` clears created slots and a Wild Companion familiar)
- Test: `tests/test_lands_aid_familiar.py`

**Interfaces:**
- Produces:
  - `Encounter.lands_aid(srd, target_ids: list[str], heal_id: str | None) -> list[str]`, a Magic action that spends `wild-shape`.
    - It rolls 2d6 necrotic once (shared) and each target makes a Con save against the Druid's spell save DC, taking half on a success.
    - It rolls a separate 2d6 heal for `heal_id`.
    - It uses `after_damage` notes.
    - It's allowed in Wild Shape.
    - It refuses an empty target list or a dead heal target.
  - `FAMILIAR_FORMS: tuple[str, ...]` (bat, cat, frog, hawk, lizard, owl, rat, raven, spider, weasel).
  - `CHAIN_FORMS`: FAMILIAR_FORMS plus imp, pseudodragon, quasit, skeleton, sprite, venomous-snake (all in the data).
  - `summon_familiar(srd, ch, form: str, *, pay: str) -> Character`, with `pay` ∈ {"slot", "wild-shape", "pact"}:
    - "slot" expends the lowest available slot.
    - "wild-shape" is Druid 2+ (Wild Companion) and sets `familiar_source="wild-companion"`.
    - "pact" needs Pact of the Chain and allows CHAIN_FORMS.
    - "slot" requires Find Familiar to be prepared, or Wild Companion.
    - It replaces an existing familiar.
- Familiars don't join fights yet: no combat creature until the battle board. Ledger it.

- [ ] **Step 1: Write failing tests:**
  - `test_lands_aid_damage_and_heal` with `FixedRng([3, 5, 7, 15, 4, 2])`: damage 8. Goblin 1 fails 7 (takes 8); Goblin 2 saves 15+2 (takes 4); Ren regains 6. Check the copy lines.
  - `test_lands_aid_in_wild_shape`.
  - `test_lands_aid_refusals_spend_nothing` (no uses; empty targets; dead heal target).
  - `test_wild_companion` (owl via wild-shape → `familiar == "owl"`, a use spent; long rest clears it).
  - `test_familiar_slot_pay_needs_the_spell`.
  - `test_pact_of_the_chain_imp` (free, kept through a long rest).
  - `test_bad_familiar_form` ("Wolf" → error naming the allowed forms).
- [ ] **Step 2–4:** run → fail, implement, run → pass, full suite.
- [ ] **Step 5: Commit** — `feat: land's aid, wild companion and familiars`

### Task 5: Font of Magic and Innate Sorcery

**Files:**
- Modify: `rules/sorcery.py` (`convert_slot`, `create_slot`), `rules/spellcasting.py` (`slots_left` adds `created_slots`; `expend_slot` spends regular slots first, then created ones), `rules/rest.py`; create `combat/sorcerer.py` (`SorcererFeatures`: `innate_sorcery`, `convert_slot`, `create_slot`); modify `combat/spells.py` (`resolve_spell(..., dc_bonus: int = 0, attack_mode: RollMode = RollMode.NORMAL)`) and `combat/encounter.py` (pass them while Innate Sorcery is active)
- Test: `tests/test_font_of_magic.py`

**Interfaces:**
- Produces:
  - `convert_slot(srd, ch, level: int) -> Character`, which gains `level` points and refuses if points would exceed the max.
  - `create_slot(srd, ch, level: int) -> Character`, which costs 2 for a level 1 slot (Sorcerer 2+) and 3 for a level 2 slot (Sorcerer 3+), and refuses higher levels at 3. Both raise `SpellError`.
  - `Encounter.convert_slot` (no action) and `Encounter.create_slot` (Bonus Action). Both return the copy line.
  - `Encounter.innate_sorcery(srd) -> str`, a Bonus Action. While active (until the start of the caster's turn 10 rounds later), the caster's spells get `dc_bonus=1` and spell attack rolls have Advantage.
  - `Encounter.innate: dict[str, int]`, caster → the round it ends.

- [ ] **Step 1: Write failing tests:**
  - `test_convert_and_create` (ren3: convert level 1 → 3 points after spending 1; create level 1 → 2 points spent, `slots_left[1]` up by one).
  - `test_convert_slot_refused_at_max`.
  - `test_create_slot_limits` (a level 2 slot at Sorcerer 2 → "level 3"; too few points; level 3 slot → refused).
  - `test_created_slots_spent_last_and_cleared` (spend regular first; long rest → `created_slots == {}`).
  - `test_create_slot_is_a_bonus_action`.
  - `test_innate_sorcery_dc_and_advantage`: Ray of Sickness DC 14 instead of 13. A Fire Bolt rolls two d20s and keeps the higher (`FixedRng([3, 17, 6])` hits).
  - `test_innate_sorcery_ends_after_a_minute` (step 10 rounds with `next_turn_of`).
  - `test_innate_sorcery_uses` (2, then ActionError "Long Rest").
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: font of magic and innate sorcery`

### Task 6: Metamagic when casting

**Files:**
- Modify: `rules/sorcery.py` (`check_metamagic(srd, ch, p, options: dict, targets) -> int`, which validates and returns the total cost), `combat/encounter.py` (`cast(..., metamagic: dict[str, bool | str | list[str]] | None = None)`), `combat/spells.py` (`careful: frozenset[str]`, `heightened: str | None`, `empowered: int`, `seeking: bool`, `transmute: str | None`, `extra_targets: int`), `combat/concentration` record (an `advantage` flag for Extended), and `combat/combatant.py` (`combatant_save(..., mode: RollMode = RollMode.NORMAL)`)
- Test: `tests/test_metamagic.py`

**Interfaces:**
- `metamagic` keys are table indexes. Values:
  - `True` for distant, empowered, extended, quickened, seeking, subtle and twinned.
  - A target id for heightened.
  - A list of ids for careful.
  - A damage type for transmuted.
- The cost is spent after every check passes, together with the slot. Result notes use the Metamagic copy.

- [ ] **Step 1: Write failing tests:**
  - `test_quickened_uses_bonus_action` (Fire Bolt quickened: action still available, Bonus Action spent, 2 points spent).
  - `test_quickened_refused_after_a_levelled_spell` (Magic Missile, then quickened Ray of Sickness → SpellError).
  - `test_transmuted_fire_bolt_cold`.
  - `test_careful_allies_take_nothing`: Burning Hands on goblin-1 and Mei with `careful=["Mei"]` → Mei auto-succeeds and takes 0.
  - `test_heightened_disadvantage`: the save uses two d20s, the lower kept.
  - `test_empowered_rerolls_low_dice`: Burning Hands 3d6 rolls `[1, 6, 2]`; with Cha mod 3 it rerolls the 1 and the 2 (the 6 is not below 3.5) and uses the new rolls.
  - `test_seeking_rerolls_a_miss`.
  - `test_extended_concentration_advantage` (Hold Person extended; a Con save rolls two d20s).
  - `test_twinned_extra_target` (Hold Person at level 2 on two targets; without Twinned it's refused for two).
  - `test_metamagic_refusals_spend_nothing` (parametrized, from Review Focus 3).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: metamagic`

### Task 7: Warlock features in play

**Files:**
- Create: `src/isekai_dm/combat/warlock.py` (`WarlockFeatures`: `invoke`, `_dark_ones_blessing`)
- Modify:
  - `combat/spells.py`: Agonizing Blast adds Cha mod to the bound cantrip's damage expression with an outcome note; Repelling Blast adds a note on a hit.
  - `rules/resolve.py` + `combat/attack.py`: `weapon_attack(..., ability: str | None = None)`; `AttackMods.pact` gives Cha for the pact weapon if higher, proficiency, and `pact_damage`.
  - `rules/spellcasting.py`: `magical_cunning(srd, ch) -> Character`, which regains up to ceil(max Pact slots / 2) expended Pact slots, once per Long Rest.
  - `combat/encounter.py`: Eldritch Mind and Extended both make concentration saves use Advantage; call `_dark_ones_blessing` where attacks and spells drop an enemy.
- Test: `tests/test_warlock_features.py`

**Interfaces:**
- Produces:
  - `Encounter.invoke(srd, name: str) -> str` for "Armor of Shadows" and "Fiendish Vigor", both actions.
    - "🌑 Akira's Armor of Shadows: AC 15." (13 + Dex 2, refused while wearing armor).
    - "💜 Akira's Fiendish Vigor: 12 temporary HP." (keep the higher temporary HP).
    - Refused without the invocation.
  - `magical_cunning`.

- [ ] **Step 1: Write failing tests:**
  - `test_agonizing_blast` (akira3 Eldritch Blast `[15, 6]` → 6 + 3 = 9 force, note "Agonizing Blast: +3 damage."; Chill Touch gets no bonus).
  - `test_repelling_blast_note`.
  - `test_pact_blade_uses_charisma` (Katana with Cha 17 vs Str 8: attack +5, damage +3).
  - `test_pact_damage_type`.
  - `test_armor_of_shadows`.
  - `test_fiendish_vigor`.
  - `test_invoke_needs_the_invocation`.
  - `test_eldritch_mind_concentration`.
  - `test_magical_cunning` (Warlock 3 with 2 slots expended → regains 1; once per Long Rest; refused for non-Warlocks).
  - `test_dark_ones_blessing_on_a_kill` (temp HP = Cha 3 + 3 = 6; not on a non-kill; not for another creature's kill; keeps higher temp).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: eldritch invocations, magical cunning and dark one's blessing`

### Task 8: Sheets and explainers

**Files:**
- Modify: `present/spell_explain.py` (show Agonizing Blast like Disciple of Life: "(Agonizing Blast +3)"; Metamagic notes), the character sheet/level-up summary in `rules/levelup.py` (`level_up_summary` lists new Known Forms, Land, Metamagic and Invocations), the class explainer in `present/` (Wild Shape, Sorcery Points and Invocations lines on the sheet)
- Test: `tests/test_class_explain.py` (append), `tests/test_spell_explain.py` (append)

- [ ] **Step 1: Write failing tests:**
  - The level-up summary for hana3 includes "Wild Shape forms: Wolf, Rat, Riding Horse, Spider" and "Land: Arid".
  - ren3's includes "Metamagic: Quickened Spell, Transmuted Spell".
  - akira3's includes "Invocations: Agonizing Blast (Eldritch Blast), Fiendish Vigor".
  - The Eldritch Blast explain line has "(Agonizing Blast +3)".
  - The sheet shows "Sorcery Points 3/3" and "Wild Shape 2/2".
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: sheets and explainers for druid, sorcerer and warlock`

### Task 9: `classes --party 4` demo

**Files:**
- Modify: `src/isekai_dm/cli.py` (`_wild_party(srd)`, `_classes_wild(seed)`, `PARTY_4_SEED`, `--party` choices 1–4)
- Test: `tests/test_cli.py` (append)

**Party and foes:**
- Party:
  - Hana: Druid 3, Circle of the Land (arid).
  - Ren: Sorcerer 3, Draconic, with Quickened and Transmuted.
  - Akira: Warlock 3, Fiend, Pact of the Blade (Katana), Agonizing Blast, Fiendish Vigor.
  - The builds are the fixtures'. Print the level-up summaries.
- Foes: two Bandits, a Tough and a Goblin Warrior ("A bandit crew ambushes the road!").
- Behaviour:
  - Hana: round 1 Wild Shape into a Wolf and Bite. Land's Aid once 2+ foes are up and an ally is Bloodied.
  - Ren: round 1 Innate Sorcery plus Quickened Fire Bolt, then Ray of Sickness or Fire Bolt.
  - Akira: round 1 Fiendish Vigor, then Eldritch Blast, or the Katana when a foe is adjacent (always, in this text fight).
  - Foes attack the lowest-AC conscious party member.
  - Protected party as in parties 1–3.

- [ ] **Step 1: Write the failing test** `test_party_4_demo_is_reproducible`: two runs give identical output, and the output contains "Level 3 Druid", "🐾", "🌸", "✨", "🔮", "Agonizing Blast", "😈" and "party wins".
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.** Scan seeds 1–100 for all four parties with no errors. Pick the lowest party-4 seed that shows every needle and a win; ledger the win rate.
- [ ] **Step 4: Run** the full suite, ruff, and `isekai-dm classes --party 4`.
- [ ] **Step 5: Commit** — `feat: druid, sorcerer and warlock demo`

## Not in this plan (ledger if touched)

- Familiars and Wild Companion as creatures in a fight; ranges, light and positions. That covers Distant Spell, Eldritch Spear, Devil's Sight, the Repelling Blast push and Dark One's Blessing for others' kills.
- Lessons of the First Ones (feats).
- Swapping a Wild Shape form or the Land on a Long Rest.
- Ability checks made in beast form use the Druid's sheet.
- Warden's Medium armor training.

**Next plans:** 3 battle board · 4 Gifts library · 5 Discord shell, sessions, Postgres, admin · 6 AI DM · 7 Reincarnation flow · 8 Tournament · 9 AWS.
