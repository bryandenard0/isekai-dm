# Source of the rules data

- Repository: https://github.com/5e-bits/5e-database
- Commit: a6212beb4b278917c2cff41c2b04c4ef4f3e0d6f (2026-10-02)
- Path: src/2024/en/*.json (SRD 5.2.1, 2024 rules)
- Copied: 2026-12-11

The rules content is from the System Reference Document 5.2.1 by Wizards of the Coast LLC, licensed CC-BY-4.0 (see README.md). The data files are distributed by 5e-database under the following license:

```
MIT License

Copyright (c) [2018-2020] [Adrian Padua, Christopher Ward]

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Corrections applied on load

The vendored data still carries a few 2014 values. `src/isekai_dm/srd/errata.py` corrects them when the data is
loaded, checked against the Core Traits tables of SRD 5.2.1, and `tests/test_errata.py` pins the result:

- Fighter skill options gain Persuasion; Wizard skill options gain Nature; Rogue skill options lose Performance.
- Rogue and Monk martial-weapon training is computed from the rule, not listed: Rogue = Martial weapons with the
  Finesse or Light property (this removes Longsword); Monk = Martial weapons with the Light property.
- Hide Armor is Medium armor, not Light.
- Potions of Healing and Potion of Heroism get back the text the conversion scrambled (checked against the official
  SRD 5.2.1 PDF).
- Fifteen prices from the Weapons, Adventuring Gear and Tools tables: Alchemist's Fire, Basket, Bedroll, Blanket,
  Caltrops, Chest, Component Pouch, Dart, Hand Crossbow, Javelin, Longbow, Parchment, Poisoner's Kit, Spear and
  Traveler's Clothes.
